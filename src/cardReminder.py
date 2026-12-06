"""Stop hook: remind the agent once per session to write a session card.

  python .brain/cardReminder.py   (reads hook JSON from stdin)

Blocks the stop (asks the agent to continue) only if:
- this session changed files or had at least MIN_PROMPTS user prompts,
- memory/lastSession.md was not modified during this session,
- the reminder is not already in this session's transcript.
Writes nothing; all state comes from the transcript.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

BRAIN = Path(__file__).resolve().parent.parent
CARD_FILE = BRAIN / "memory" / "lastSession.md"
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
MIN_PROMPTS = 8
MARK = "brain: this session did meaningful work"
REASON = (f"{MARK} but memory/lastSession.md has no card for it. "
          "Add a short card on top (keep the last 5) and update memory/threads.md if needed. "
          "If nothing is worth saving, just stop.")


def readSession(transcript: Path) -> tuple[float | None, int, bool, bool]:
    """Return (start time as epoch, user prompt count, any file edits, already reminded)."""
    start, prompts, edited, reminded = None, 0, False, False
    with transcript.open(encoding="utf-8") as f:
        for line in f:
            reminded = reminded or MARK in line
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if start is None and entry.get("timestamp"):
                start = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
            content = (entry.get("message") or {}).get("content")
            if entry.get("type") == "user" and isinstance(content, str) and not entry.get("isMeta"):
                # skip command/system wrappers and hook feedback
                if not content.startswith(("<", "Stop hook feedback")):
                    prompts += 1
            elif entry.get("type") == "assistant" and isinstance(content, list):
                edited = edited or any(c.get("type") == "tool_use" and c.get("name") in EDIT_TOOLS
                                       for c in content if isinstance(c, dict))
    return start, prompts, edited, reminded


def shouldRemind(data: dict) -> bool:
    if data.get("stop_hook_active"):
        return False
    transcript = Path(data.get("transcript_path") or "")
    if not transcript.is_file():
        return False
    start, prompts, edited, reminded = readSession(transcript)
    if reminded or start is None or not (edited or prompts >= MIN_PROMPTS):
        return False
    if CARD_FILE.is_file() and CARD_FILE.stat().st_mtime >= start:
        return False
    return True


def main() -> None:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return
    if shouldRemind(data):
        print(json.dumps({"decision": "block", "reason": REASON}))


if __name__ == "__main__":
    main()
