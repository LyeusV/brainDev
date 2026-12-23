"""Claude PreToolUse: keep the file's old state for `brain undo` (undo/journal.py). Never blocks, never fails the call."""

import json
import sys

from core import paths


def main() -> None:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError, RecursionError):
        return
    if isinstance(data, dict):
        from undo import journal  # noqa: PLC0415
        journal.preToolUse(data, paths.ROOT)
