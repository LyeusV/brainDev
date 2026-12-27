"""The user's own panel: day flow, weekly programme, tables, calendar and free windows, each a plain note in panels/ (text.py says how it is
written). The page shows them, ticks and edits them (panel.py), reminds of the rows with a time (remind.py, through notify/) and
shows a window written by an agent closed in (window.py)."""

from pathlib import Path

SCOPE = "brain"
LOCAL = True  # also on the page of `brain web`
HELP = "your own panel on the page: day flow, weekly programme, tables, calendar (notes in panels/)"
NEXT = 'Next: open "Panel" on the page, or tell your agent what you want in it (skill brain-panel).'
PANELS = {"panel": "panel.panel"}


def minute(brain: Path) -> None:
    from panel import remind  # noqa: PLC0415
    remind.look(brain)
