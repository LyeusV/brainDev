"""Keep memory/lastSession.md short without losing anything (run at session start).

Cards past the newest KEEP move to daily/<card date>.md under `## Sessions` (oldest first).
The daily note is written before the card file, so a crash can only duplicate, never lose.
"""

import re
from datetime import datetime
from pathlib import Path

KEEP = 5
CARD = re.compile(r"^## (\d{4}-\d{2}-\d{2})?(.*)$")


def split(text: str) -> tuple[str, list[str]]:
    """(text before the first card, cards newest first); a card starts with '## '."""
    parts = re.split(r"(?m)^(?=## )", text)
    head = parts[0] if parts and not parts[0].startswith("## ") else ""
    return head, [p for p in parts if p.startswith("## ")]


def archive(brain: Path, now: datetime | None = None) -> int:
    file = brain / "memory" / "lastSession.md"
    if not file.is_file():
        return 0
    head, cards = split(file.read_text(encoding="utf-8"))
    old = cards[KEEP:]
    if not old:
        return 0
    today = f"{(now or datetime.now()):%Y-%m-%d}"
    for card in reversed(old):  # oldest first
        first, _, rest = card.partition("\n")
        day, title = CARD.match(first).groups()
        daily = brain / "daily" / f"{day or today}.md"
        entry = f"### {title.strip()}\n{rest.rstrip()}\n" if day else f"### {first[3:].strip()}\n{rest.rstrip()}\n"
        text = daily.read_text(encoding="utf-8") if daily.is_file() else f"# {day or today}\n"
        if "\n## Sessions" not in text:
            text = text.rstrip() + "\n\n## Sessions\n"
        start = text.index("\n## Sessions") + 1
        nxt = text.find("\n## ", start + 3)
        end = len(text) if nxt == -1 else nxt + 1
        section = text[start:end].rstrip() + "\n" + entry
        text = text[:start] + section + ("\n" + text[end:] if end < len(text) else "")
        daily.parent.mkdir(parents=True, exist_ok=True)
        daily.write_text(text, encoding="utf-8")
    file.write_text(head + "".join(cards[:KEEP]).rstrip() + "\n", encoding="utf-8")
    return len(old)
