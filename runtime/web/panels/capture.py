"""Capture from the page (phone): a link or text into inbox/ for the agent (capture.py, the same cards as the
hotkey), or a private note into private/inbox/ (never read by agents unless the user asks)."""

import re
from datetime import datetime

from web.panels.base import PanelError

NAME = "capture"
LOCK = "capture"
MAX_TEXT = 100_000


def slug(text: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", text)[:6] or ["note"]
    return words[0].lower() + "".join(w.capitalize() for w in words[1:])


def data(store, query: dict) -> dict:
    inbox = sorted((rel for rel, _ in store.notes("inbox")), reverse=True)
    private = sorted((rel for rel, _ in store.notes("private/inbox")), reverse=True)
    return {"inbox": inbox[:20], "privateInbox": private[:20]}


def add(store, body: dict) -> dict:
    value, note, target = body.get("text"), body.get("note", ""), body.get("target", "inbox")
    if not isinstance(value, str) or not value.strip() or not isinstance(note, str) or target not in ("inbox", "private"):
        raise PanelError(400, "badInput")
    if len(value) > MAX_TEXT or len(note) > 500:
        raise PanelError(400, "tooLong")
    if target == "inbox":
        from capture import capture  # noqa: PLC0415
        try:
            out = capture.capture(store.brain, value.strip(), " ".join(note.split()))
        except SystemExit as e:
            raise PanelError(400, "captureFailed") from e
        store.written()
        return {"saved": out.split(": ", 1)[-1], **data(store, {})}
    now = store.now()
    rel = f"private/inbox/{now:%Y-%m-%d-%H%M}-{slug(value)}.md"
    head = f"# {value.strip().splitlines()[0][:80]}\n\ndate: {now:%Y-%m-%d %H:%M}\n" + (f"why: {note.strip()}\n" if note.strip() else "")
    store.write(rel, head + "\n" + value.strip() + "\n", LOCK)
    return {"saved": rel, **data(store, {})}


ACTIONS = {"add": add}
