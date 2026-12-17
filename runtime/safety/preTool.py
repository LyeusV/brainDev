"""Claude PreToolUse: keep the file's old state for `brain undo` (undo/journal.py; never blocks, never fails the
call), then the secret check (safety/secretScan.py: exit 2 blocks the write)."""

import json
import os
import sys

from safety import secretScan


def main() -> None:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError, RecursionError):
        return
    if not isinstance(data, dict):
        return
    try:
        reason = secretScan.hook(data)
    except Exception:  # a broken check must not block the agent
        reason = None
    if reason:
        sys.stderr.write(reason + "\n")
        sys.exit(2)
    if os.environ.get("BRAIN_SKIP", "") not in ("", "0"):
        return  # nested internal runs: the secret check only
    try:  # only a write that goes ahead is journaled
        from undo import journal  # noqa: PLC0415
        journal.preToolUse(data, secretScan.BRAIN)
    except Exception:
        pass
