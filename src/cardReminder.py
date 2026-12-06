"""Stop hook: remind the agent once per session to write a session card.

  python .brain/cardReminder.py   (reads hook JSON from stdin)

Blocks the stop (asks the agent to continue) only if:
- this session changed files or had at least MIN_PROMPTS user prompts,
- memory/lastSession.md was not modified during this session,
- it has not reminded in this session yet.
Reminder flags: %LOCALAPPDATA%/brain/reminded/<sessionId> (older than 7 days are deleted).
"""

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

BRAIN = Path(__file__).resolve().parent.parent
CARD_FILE = BRAIN / "memory" / "lastSession.md"
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
MIN_PROMPTS = 8
FLAG_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "brain" / "reminded"
FLAG_MAX_AGE = 7 * 86400
REASON = ("brain: this session did meaningful work but memory/lastSession.md has no card for it. "
          "Add a short card on top (keep the last 5) and update memory/threads.md if needed. "
          "If nothing is worth saving, just stop.")


def readSession(transcript: Path) -> tuple[float | None, int, bool]:
    """Return (start time as epoch, user prompt count, any file edits)."""
    start, prompts, edited = None, 0, False
    with transcript.open(encoding="utf-8") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if start is None and entry.get("timestamp"):
                start = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
            content = (entry.get("message") or {}).get("content")
            if entry.get("type") == "user" and isinstance(content, str) and not entry.get("isMeta"):
                if not content.startswith("<"):  # skip command and system wrappers
                    prompts += 1
            elif entry.get("type") == "assistant" and isinstance(content, list):
                edited = edited or any(c.get("type") == "tool_use" and c.get("name") in EDIT_TOOLS
                                       for c in content if isinstance(c, dict))
    return start, prompts, edited


def shouldRemind(data: dict, flagDir: Path = FLAG_DIR) -> bool:
    if data.get("stop_hook_active"):
        return False
    sessionId = data.get("session_id") or ""
    transcript = Path(data.get("transcript_path") or "")
    if not sessionId or not transcript.is_file():
        return False
    if (flagDir / sessionId).exists():
        return False
    start, prompts, edited = readSession(transcript)
    if start is None or not (edited or prompts >= MIN_PROMPTS):
        return False
    if CARD_FILE.is_file() and CARD_FILE.stat().st_mtime >= start:
        return False
    return True


def markReminded(sessionId: str, flagDir: Path = FLAG_DIR) -> None:
    flagDir.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for old in flagDir.iterdir():
        if now - old.stat().st_mtime > FLAG_MAX_AGE:
            old.unlink(missing_ok=True)
    (flagDir / sessionId).touch()


def main() -> None:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return
    if shouldRemind(data):
        markReminded(data["session_id"])
        print(json.dumps({"decision": "block", "reason": REASON}))


if __name__ == "__main__":
    main()
