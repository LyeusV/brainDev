"""Capture from the page (phone): a link or text into inbox/ for the agent (capture.py, the same cards as the
hotkey), a file (upload), or a private note into private/inbox/ (never read by agents unless the user asks)."""

from web.panels.base import PanelError, firstLine
from web.panels.notes import fresh

NAME = "capture"
LOCK = "capture"
MAX_TEXT = 100_000
SHOW = 20  # newest notes listed


def newest(store, folder: str) -> list[dict]:
    found = []
    for rel, path in store.notes(folder):
        try:
            found.append((path.stat().st_mtime, rel, path))
        except OSError:
            pass
    return [{"path": rel, "first": firstLine(path)} for _, rel, path in sorted(found, reverse=True)[:SHOW]]


def data(store, query: dict) -> dict:
    return {"inbox": newest(store, "inbox"), "privateInbox": newest(store, "private/inbox")}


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
        return {"saved": out.split(": ", 1)[-1], **data(store, {})}
    text = f"date: {store.now():%Y-%m-%d %H:%M}\n" + (f"why: {note.strip()}\n" if note.strip() else "")
    rel = fresh(store, "private/inbox", f"{value.strip()}\n\n{text}")
    return {"saved": rel, **data(store, {})}


def upload(store, body: dict) -> dict:
    """A file (the request's raw body, web/app.py) into inbox/ with a card, or into private/inbox/ with a small note
    naming it."""
    raw, name, note, target = body.get("bytes"), body.get("name"), body.get("note") or "", body.get("target", "inbox")
    if not isinstance(raw, bytes) or not raw or not isinstance(name, str) or not name.strip() or target not in ("inbox", "private"):
        raise PanelError(400, "badInput")
    if len(note) > 500 or len(name) > 255:
        raise PanelError(400, "tooLong")
    from capture import capture  # noqa: PLC0415
    note = " ".join(note.split())
    if target == "inbox":
        return {"saved": store.rel(capture.captureUpload(store.brain, name, raw, note)), **data(store, {})}
    folder = store.brain / "private" / "inbox"
    folder.mkdir(parents=True, exist_ok=True)
    copy = capture.saveBytes(store.brain, folder, name, raw)
    text = f"{copy.name}\n\ndate: {store.now():%Y-%m-%d %H:%M}\n" + (f"why: {note}\n" if note else "")
    fresh(store, "private/inbox", text)
    return {"saved": store.rel(copy), **data(store, {})}


ACTIONS = {"add": add, "upload": upload}
