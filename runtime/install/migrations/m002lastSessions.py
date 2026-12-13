"""Migration 1 -> 2: memory/lastSession.md (all cards in one file) -> lastSessions/, one file per card
(docs/brainFormat.md, memory/cards.py; decision 2026-12-13: parallel sessions never write the same file).

- Each card `## YYYY-MM-DD HH:mm · topic · <session8>` -> lastSessions/YYYY-MM-DD-HHmm-unknown-<session8|unknown>.md
  (the agent of an old card is not known; `-2`, `-3` ... when a name is taken). The text stays as it was.
- Other `## ` sections and own lines above the first card -> diary/<today>.md `## Notes` (nothing is lost).
- memory/lastSession.md -> trash/ (the full original stays there). The card archive moves due cards on the next
  session start as usual.
"""

import re
from datetime import datetime
from pathlib import Path

from core import fsUtil
from install.migrate import Change
from memory import cards

FROM, TO = 1, 2
TITLE = "memory/lastSession.md -> lastSessions/ (one file per session card)"
HELP = re.compile(r"^(# |Newest (card )?first)")  # title and help lines of the old templates


def read(f: Path) -> str:
    return fsUtil.readText(f).replace("\r\n", "\n")


def plan(brain: Path, now: datetime | None = None) -> list[Change]:
    out = []
    folder = brain / cards.DIR
    if not folder.is_dir():
        out.append(Change("write", f"{cards.DIR}/.gitkeep", "", why="new folder"))
    legacy = brain / cards.LEGACY
    if not legacy.is_file():
        return out
    head, parts = cards.split(read(legacy))
    taken = {f.name for f in folder.glob("*.md")} if folder.is_dir() else set()
    rest = [line for line in head.split("\n") if line.strip() and not HELP.match(line)]
    for part in parts:
        info = cards.parse(part.partition("\n")[0])
        if info is None:
            rest.append(part.rstrip("\n"))
            continue
        base = f"{info['date']}-{info['time'].replace(':', '')}-{cards.UNKNOWN_NAME}-{cards.nameSession(info['session'] or '')}"
        name, n = f"{base}.md", 2
        while name in taken:
            name, n = f"{base}-{n}.md", n + 1
        taken.add(name)
        out.append(Change("write", f"{cards.DIR}/{name}", part.rstrip("\n") + "\n", why="card from memory/lastSession.md"))
    if rest:
        day = f"{(now or datetime.now()):%Y-%m-%d}"
        diary = brain / "diary" / f"{day}.md"
        text = read(diary) if diary.is_file() else cards.diaryStart(brain, day)
        text = cards.appendTo(text, "Notes", "From memory/lastSession.md (not a card):\n" + "\n".join(rest) + "\n")
        out.append(Change("write", f"diary/{day}.md", text, why="non-card text of memory/lastSession.md"))
    out.append(Change("trash", cards.LEGACY, why=f"{len(parts)} sections split; the original stays in trash/"))
    return out
