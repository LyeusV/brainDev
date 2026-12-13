"""Keep memory/lastSession.md short without losing anything (run at session start).

Card heading: `## YYYY-MM-DD HH:mm · topic · <session8>` (parse(); older cards have no session8).
Cards past the newest KEEP move to diary/<card date>.md under `## Sessions` (oldest first).
The diary note is written before the card file, so a crash can only duplicate, never lose.
"""

import re
from datetime import datetime
from pathlib import Path

from core import fsUtil

KEEP = 5
CARD = re.compile(r"^## (\d{4}-\d{2}-\d{2})?(.*)$")
UNKNOWN_SESSION = "--------"  # session8 when the client gives no session id
# `## YYYY-MM-DD HH:mm · topic · <session8>` (format 1) or `## YYYY-MM-DD HH:mm · topic` (older cards)
HEADING = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s*(?:·\s*)?(.*?)"
                     r"(?:\s*·\s*([0-9A-Za-z_-]{8}))?\s*$")


def parse(heading: str) -> dict | None:
    """Parts of a card heading line: date, time, topic, session (None for old cards); None if it is no card heading."""
    m = HEADING.match(heading.strip())
    if not m:
        return None
    day, time, topic, session = m.groups()
    return {"date": day, "time": time, "topic": (topic or "").strip(), "session": session}


def split(text: str) -> tuple[str, list[str]]:
    """(text before the first card, cards newest first); a card starts with '## '."""
    parts = re.split(r"(?m)^(?=## )", text)
    head = parts[0] if parts and not parts[0].startswith("## ") else ""
    return head, [p for p in parts if p.startswith("## ")]


def archive(brain: Path, now: datetime | None = None) -> int:
    file = brain / "memory" / "lastSession.md"
    if not file.is_file():
        return 0
    head, cards = split(fsUtil.readText(file))
    old = cards[KEEP:]
    if not old:
        return 0
    today = f"{(now or datetime.now()):%Y-%m-%d}"
    for card in reversed(old):  # oldest first
        first, _, rest = card.partition("\n")
        day, title = CARD.match(first).groups()
        diary = brain / "diary" / f"{day or today}.md"
        entry = f"### {title.strip()}\n{rest.rstrip()}\n" if day else f"### {first[3:].strip()}\n{rest.rstrip()}\n"
        text = fsUtil.readText(diary) if diary.is_file() else f"# {day or today}\n"
        if "\n## Sessions" not in text:
            text = text.rstrip() + "\n\n## Sessions\n"
        start = text.index("\n## Sessions") + 1
        nxt = text.find("\n## ", start + 3)
        end = len(text) if nxt == -1 else nxt + 1
        section = text[start:end].rstrip() + "\n" + entry
        text = text[:start] + section + ("\n" + text[end:] if end < len(text) else "")
        fsUtil.atomicWrite(diary, text, root=brain)
    fsUtil.atomicWrite(file, head + "".join(cards[:KEEP]).rstrip() + "\n", root=brain)
    return len(old)
