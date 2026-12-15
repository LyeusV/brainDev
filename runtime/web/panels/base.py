"""Shared bits of the panels: the error a panel raises for the page, and small note readers."""

import re
from datetime import date

DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HEADING = re.compile(r"^#\s+(.+?)\s*$", re.M)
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


def title(text: str, fallback: str) -> str:
    fm = frontmatter(text)
    if fm.get("title"):
        return fm["title"].strip("\"'")
    m = HEADING.search(text)
    return m.group(1) if m else fallback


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
