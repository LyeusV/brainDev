"""Shared bits of the panels: the error a panel raises for the page, and small note readers."""

import re
from datetime import date

from core import names

DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_TEXT = 20000  # characters of one note sent to the page


class PanelError(Exception):
    """A request the panel refuses; code is a key of the page's texts (i18n.json errors)."""

    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


def frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    pairs = (line.split(":", 1) for line in text[3:end].splitlines() if ":" in line) if end != -1 else []
    return {k.strip().lower(): re.sub(r"^([\"'])(.*)\1$", r"\2", v.strip()) for k, v in pairs}


def head(path, size: int = 4096) -> str:
    """The first size bytes of a note as text ('' when unreadable): enough for its title and frontmatter."""
    try:
        with open(path, "rb") as f:
            return f.read(size).decode("utf-8-sig", errors="ignore").replace("\r\n", "\n")
    except OSError:
        return ""


MARKS = re.compile(r"^(?:#{1,6}\s+|>\s*|[-*+]\s+\[[ xX]\]\s+|[-*+]\s+|\d+[.)]\s+)")  # line starts not shown
# [[a|b]] -> b, [[a]] -> a, [t](url) -> t, `x` -> x, ** and ~~ dropped: a list shows plain text
INLINE = re.compile(r"\[\[([^\]|#]*)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]|\[([^\]]*)\]\([^)]*\)|`([^`]*)`|\*\*|~~")
NO_TEXT = re.compile(r"^(?:```.*|~~~.*|<!--.*-->|[-*_ ]{3,}|#+|[-*+](?:\s+\[[ xX]\])?)$")  # a line that says nothing
LINE = 140  # characters of the first line shown


def squash(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def plain(line: str) -> str:
    """A line without its Markdown: `- [ ] [[a|b]]` -> b, [t](u) -> t, `x` -> x, no ** or ~~."""
    line = INLINE.sub(lambda m: m.group(2) or m.group(1) or m.group(3) or m.group(4) or "", MARKS.sub("", line))
    return " ".join(line.split())


def firstLine(path) -> str:
    """What a list shows under a note's name: its first line with text, alone. Not the frontmatter, not a heading that
    only repeats the name, and in plans and diaries no heading (`## Plan` is in all of them)."""
    text = head(path)
    if text.startswith("---"):  # frontmatter longer than head(): nothing of the text was read
        end = text.find("\n---", 3)
        text = text[end + 4:] if end != -1 else ""
    dayNote = names.dayOf(path.name)
    for line in text.splitlines():
        line = line.strip()
        if not line or NO_TEXT.match(line) or (line.startswith("#") and re.match(r"#+\s", line)
                                               and (dayNote or squash(line) == squash(path.stem))):
            continue
        if shown := plain(line):
            return shown[:LINE]
    return ""


def day(value) -> date | None:
    if not isinstance(value, str) or not DAY.match(value.strip()):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def cut(text: str, limit: int = MAX_TEXT) -> tuple[str, bool]:
    return (text, False) if len(text) <= limit else (text[:limit], True)


def oneLine(value, limit: int = 500) -> str:
    """A single line of user text, or PanelError."""
    if not isinstance(value, str):
        raise PanelError(400, "badInput")
    value = " ".join(value.split())
    if not value:
        raise PanelError(400, "emptyText")
    if len(value) > limit:
        raise PanelError(400, "tooLong")
    return value
