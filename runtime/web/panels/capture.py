"""Capture from the page (phone): a link or text into inbox/ for the agent (capture.py, the same cards as the
hotkey), with the files sent along (they come first, piece by piece: web/parts.py), or a private note into private/inbox/
(never read by agents unless the user asks). upload: a file in one request, as pages up to 0.49 sent it; one may still wait on a phone."""

import filecmp
import json
import posixpath
import re
import threading
from pathlib import PurePath

from core import fsUtil
from web import once, parts
from web.panels.base import PanelError, firstLine, head
from web.panels.notes import fresh

NAME = "capture"
LOCK = "capture"
MAX_TEXT = 100_000
SLOW = {"add", "part"}  # may fetch a page's title: other requests do not wait for it (web/app.py)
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
    return {"inbox": newest(store, "inbox"), "privateInbox": newest(store, "private/inbox"), "maxFile": maxFile()}


def maxFile() -> int:
    from sync import sync  # noqa: PLC0415
    return sync.MAX_FILE  # a bigger one would never leave this computer


def part(store, body: dict) -> dict:
    return parts.put(store, body, maxFile())


def add(store, body: dict) -> dict:
    """body.id: the page's own id of this capture; sent again (its answer was lost), nothing new is made."""
    with ADDING:
        made = once.before(store, body.get("id"))
        if made is None:
            files = parts.ready(store, body.get("files") or [])
            made = together(store, body, files) if files else save(store, body)
            once.done(store, body.get("id"), made)
        if body.get("files"):  # also of one that was there already
            parts.drop(store, [body.get("id"), *(f["id"] for f in parts.ready(store, body["files"]))])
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


def together(store, body: dict, files: list[dict]) -> str:
    """The files into the folder of the card, then the card that names them. Ended in between (power, an update), the same capture is
    sent again: plan says the names given before and which notes were there, so what was done already is found."""
    value, note, target, plan = body.get("text") or "", body.get("note") or "", body.get("target", "inbox"), parts.place(store, body.get("id"), "plan")
    if not isinstance(value, str) or not isinstance(note, str) or target not in ("inbox", "private"):
        raise PanelError(400, "badInput")
    if len(value) > MAX_TEXT or len(note) > 500:
        raise PanelError(400, "tooLong")
    if any(parts.have(store, f["id"]) != f["size"] for f in files):
        raise PanelError(409, "partsMissing")
    from capture import capture  # noqa: PLC0415
    folder = store.brain / ("inbox" if target == "inbox" else "private/inbox")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        old = json.loads(plan.read_text(encoding="utf-8"))
        given, notes = old["given"], set(old["notes"])
    except (OSError, ValueError, KeyError, TypeError):
        old, given, notes = None, {}, {p.name for p in folder.glob("*.md")}
    copies = []
    for f in files:
        part, path = parts.place(store, f["id"]), folder / PurePath(given.get(f["id"]) or ".").name
        if path == folder or not path.is_file() or (size := path.stat().st_size) and not (size == f["size"] and filecmp.cmp(part, path, shallow=False)):
            path = capture.claimName(store.brain, folder, f["name"])  # new, or the name is another file's by now
            given[f["id"]] = path.name
            fsUtil.atomicWrite(plan, json.dumps({"given": given, "notes": sorted(notes)}))
        if not path.stat().st_size:
            fsUtil.copyFile(part, path, root=store.brain)
        copies.append((path, f["name"]))
    if old and (made := madeBefore(store, folder, value, notes, copies)):
        return made
    note = " ".join(note.split())
    if target == "inbox":
        return store.rel(capture.captureSent(store.brain, value, note, copies))
    from safety import textClean  # noqa: PLC0415
    shown = "\n".join(f"{'!' * (c.suffix.lower() in capture.PICTURES)}[[{c.name}]]" for c, _ in copies)
    text = "\n\n".join(filter(None, [textClean.clean(value).strip(), shown, f"date: {store.now():%Y-%m-%d %H:%M}"]))
    return fresh(store, "private/inbox", text + "\n" + (f"why: {textClean.clean(note)}\n" if note else ""))


def madeBefore(store, folder, value: str, notes: set[str], copies: list) -> str:
    """The card that was written right before the server ended: a new note there, or the known link's, that names all the files."""
    from capture import capture  # noqa: PLC0415
    known = capture.findCard(store.brain, value.strip()) if folder.name == "inbox" and capture.kindOf(value.strip(), False) == "link" else None
    for path in [*(p for p in sorted(folder.glob("*.md")) if p.name not in notes and p not in [c for c, _ in copies]), *([known] if known else [])]:
        text = fsUtil.readNote(path)
        if all(f"[[{c.name}]]" in text or f"file: {c.name}\n" in text for c, _ in copies):
            return store.rel(path)
    return ""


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


ACTIONS = {"add": add, "part": part, "upload": upload}
