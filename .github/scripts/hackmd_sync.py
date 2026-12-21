#!/usr/bin/env python3
"""Bidirectional HackMD/GitHub sync with a shared hash baseline."""

import hashlib
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

NOTE_ID = "wgP8vu3vTl6Bs9nAriAmNQ"
TARGET = pathlib.Path("hackmd/notes/wgP8vu3vTl6Bs9nAriAmNQ.md")
STATE = pathlib.Path(".github/hackmd-sync-state.json")
CONFLICT_DIR = pathlib.Path("hackmd/conflicts")
API_URL = f"https://api.hackmd.io/v1/notes/{NOTE_ID}"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def api_request(method: str, payload=None):
    token = os.environ.get("HACKMD_API_TOKEN")
    if not token:
        raise RuntimeError("HACKMD_API_TOKEN secret is missing.")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        API_URL,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            raw = response.read()
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"HackMD API returned HTTP {error.code}.") from error


def read_hackmd() -> str:
    payload = api_request("GET")
    content = payload.get("content")
    if not isinstance(content, str):
        raise RuntimeError(
            "HackMD API response did not contain a text 'content' field; "
            "nothing was changed."
        )
    return content


def write_hackmd(content: str) -> None:
    api_request("PATCH", {"content": content})


def save_state(baseline: str, conflict=False) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(
        json.dumps(
            {"baseline_sha256": baseline, "conflict": conflict},
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )


def save_conflicts(hackmd_content: str, github_content: str) -> None:
    CONFLICT_DIR.mkdir(parents=True, exist_ok=True)
    (CONFLICT_DIR / "wgP8vu3vTl6Bs9nAriAmNQ-hackmd.md").write_text(
        hackmd_content, encoding="utf-8"
    )
    (CONFLICT_DIR / "wgP8vu3vTl6Bs9nAriAmNQ-github.md").write_text(
        github_content, encoding="utf-8"
    )
    save_state("", conflict=True)


def main() -> int:
    hackmd_content = read_hackmd()
    hackmd_hash = digest(hackmd_content)
    TARGET.parent.mkdir(parents=True, exist_ok=True)

    github_exists = TARGET.exists()
    github_content = TARGET.read_text(encoding="utf-8") if github_exists else None
    github_hash = digest(github_content) if github_exists else None

    if not STATE.exists():
        if not github_exists:
            TARGET.write_text(hackmd_content, encoding="utf-8")
            save_state(hackmd_hash)
            print("Initialized: copied the approved HackMD note to GitHub.")
            return 0
        if github_hash == hackmd_hash:
            save_state(hackmd_hash)
            print("Initialized: both sides already match.")
            return 0
        save_conflicts(hackmd_content, github_content)
        print("CONFLICT: both files existed before sync and did not match.")
        print("Both versions were preserved under hackmd/conflicts/.")
        return 0

    state = json.loads(STATE.read_text(encoding="utf-8"))
    if state.get("conflict"):
        print("Sync paused: resolve the saved conflict before resuming.")
        return 0

    baseline = state.get("baseline_sha256")
    if not isinstance(baseline, str) or not baseline:
        raise RuntimeError("Sync baseline is invalid; refusing to overwrite either side.")

    if not github_exists:
        raise RuntimeError("GitHub target file is missing; refusing to recreate it automatically.")

    hackmd_changed = hackmd_hash != baseline
    github_changed = github_hash != baseline

    if hackmd_changed and github_changed:
        if hackmd_hash == github_hash:
            save_state(hackmd_hash)
            print("Both sides independently reached the same content; baseline refreshed.")
            return 0
        save_conflicts(hackmd_content, github_content)
        print("CONFLICT: both sides changed since the last common version.")
        print("Both versions were preserved under hackmd/conflicts/. Automatic sync is paused.")
        return 0

    if hackmd_changed:
        TARGET.write_text(hackmd_content, encoding="utf-8")
        save_state(hackmd_hash)
        print("Synced HackMD -> GitHub.")
        return 0

    if github_changed:
        write_hackmd(github_content)
        save_state(github_hash)
        print("Synced GitHub -> HackMD.")
        return 0

    print("No changes. Nothing to commit.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print(f"SYNC ERROR: {type(error).__name__}: {error}")
        sys.exit(1)
