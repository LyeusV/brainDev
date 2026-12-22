"""Capture from the page (phone): a link or text into inbox/ for the agent (capture.py, the same cards as the
hotkey), or a private note into private/inbox/ (never read by agents unless the user asks)."""

from core import names
from web.panels.base import PanelError, titleOf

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
    return [{"path": rel, "title": titleOf(path)} for _, rel, path in sorted(found, reverse=True)[:SHOW]]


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
    now = store.now()
    rel = store.rel(names.fresh(store.brain / "private" / "inbox", "private"))
    head = f"# {value.strip().splitlines()[0][:80]}\n\ndate: {now:%Y-%m-%d %H:%M}\n" + (f"why: {note.strip()}\n" if note.strip() else "")
    store.write(rel, head + "\n" + value.strip() + "\n", LOCK)
    return {"saved": rel, **data(store, {})}


ACTIONS = {"add": add}
