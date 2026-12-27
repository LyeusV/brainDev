"""Capture from the page (phone): a link or text into inbox/ for the agent (capture.py, the same cards as the
hotkey), a file (upload), or a private note into private/inbox/ (never read by agents unless the user asks)."""

import posixpath
import re
import threading

from web import once
from web.panels.base import PanelError, firstLine, head
from web.panels.notes import fresh

NAME = "capture"
LOCK = "capture"
MAX_TEXT = 100_000
SLOW = {"add"}  # may fetch a page's title: other requests do not wait for it (web/app.py)
ADDING = threading.Lock()  # one capture at a time: the same one sent twice waits for the first
SHOW = 20  # newest notes listed
MAX_SMALL = 1024 * 1024  # bytes: a list on a phone must not load whole photos; the card shows them
NAMED = re.compile(r"^file: (.+)$|!\[\[([^\]|\n]+)", re.M)


def picture(path) -> str:
    """The name of the picture next to a card (a photo sent from the phone), "" without one or when it is too big for a list."""
    from capture.capture import PICTURES  # noqa: PLC0415
    found = NAMED.search(head(path))
    name = (found.group(1) or found.group(2)).strip().strip('"') if found else ""
    try:
        return name if name and "/" not in name and "\\" not in name and posixpath.splitext(name)[1].lower() in PICTURES \
            and (path.parent / name).stat().st_size <= MAX_SMALL else ""
    except OSError:
        return ""


def newest(store, folder: str) -> list[dict]:
    found = []
    for rel, path in store.notes(folder):
        try:
            found.append((path.stat().st_mtime, rel, path))
        except OSError:
            pass
    return [{"path": rel, "first": firstLine(path), "picture": picture(path)} for _, rel, path in sorted(found, reverse=True)[:SHOW]]


def data(store, query: dict) -> dict:
    return {"inbox": newest(store, "inbox"), "privateInbox": newest(store, "private/inbox")}


def add(store, body: dict) -> dict:
    """body.id: the page's own id of this capture; sent again (its answer was lost), nothing new is made."""
    with ADDING:
        made = once.before(store, body.get("id"))
        if made is None:
            made = save(store, body)
            once.done(store, body.get("id"), made)
    return {"saved": made, **data(store, {})}


def save(store, body: dict) -> str:
    value, note, target = body.get("text"), body.get("note", ""), body.get("target", "inbox")
    if not isinstance(value, str) or not value.strip() or not isinstance(note, str) or target not in ("inbox", "private"):
        raise PanelError(400, "badInput")
    if len(value) > MAX_TEXT or len(note) > 500:
        raise PanelError(400, "tooLong")
    if target == "inbox":
        from capture import capture  # noqa: PLC0415
        try:
            out = capture.capture(store.brain, value.strip(), " ".join(note.split()), files=False)
        except SystemExit as e:
            raise PanelError(400, "captureFailed") from e
        return out.split(": ", 1)[-1]
    from safety import textClean  # noqa: PLC0415
    value, note = textClean.clean(value), textClean.clean(note)  # half an emoji must not fail the write
    text = f"date: {store.now():%Y-%m-%d %H:%M}\n" + (f"why: {note.strip()}\n" if note.strip() else "")
    return fresh(store, "private/inbox", f"{value.strip()}\n\n{text}")


def upload(store, body: dict) -> dict:
    """A file (the request's raw body, web/app.py) into inbox/ with a card, or into private/inbox/ with a small note
    naming it."""
    raw, name, note, target = body.get("bytes"), body.get("name"), body.get("note") or "", body.get("target", "inbox")
    if not isinstance(raw, bytes) or not raw or not isinstance(name, str) or not name.strip() or target not in ("inbox", "private"):
        raise PanelError(400, "badInput")
    if len(note) > 500 or len(name) > 255:
        raise PanelError(400, "tooLong")
    if made := once.before(store, body.get("id")):  # sent again, its answer was lost
        return {"saved": made, **data(store, {})}
    from capture import capture  # noqa: PLC0415
    note = " ".join(note.split())
    if target == "inbox":
        made = store.rel(capture.captureUpload(store.brain, name, raw, note))
        once.done(store, body.get("id"), made)
        return {"saved": made, **data(store, {})}
    folder = store.brain / "private" / "inbox"
    folder.mkdir(parents=True, exist_ok=True)
    copy = capture.saveBytes(store.brain, folder, name, raw)
    shown = f"![[{copy.name}]]" if copy.suffix.lower() in capture.PICTURES else copy.name
    text = f"{shown}\n\ndate: {store.now():%Y-%m-%d %H:%M}\n" + (f"why: {note}\n" if note else "")
    fresh(store, "private/inbox", text)
    once.done(store, body.get("id"), store.rel(copy))
    return {"saved": store.rel(copy), **data(store, {})}


ACTIONS = {"add": add, "upload": upload}
