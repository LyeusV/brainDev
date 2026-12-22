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
    return {k.strip().lower(): v.strip() for k, v in pairs}


def head(path, size: int = 4096) -> str:
    """The first size bytes of a note as text ('' when unreadable): enough for its title and frontmatter."""
    try:
        with open(path, "rb") as f:
            return f.read(size).decode("utf-8-sig", errors="ignore")
    except OSError:
        return ""


def titleOf(path) -> str:
    """The note's title (core/names.py title()); the file is opened only when its name is an id."""
    return names.title(path.stem, head(path) if names.ID_NAME.match(path.name) else "")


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
