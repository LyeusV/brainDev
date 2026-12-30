"""Files: a browser of the whole brain (what the web may show: web/store.py). A folder lists its folders and files;
a text file (TEXT) is shown and can be saved with a version check, like a note; a picture or PDF (SHOWN), a video or sound
(MEDIA) opens as it is (raw); other files are only listed. With ?broken: the broken links of the whole brain (the doctor's check; it reads
every note, so the page asks for it apart). Move to trash = brain trash (K17).
"""

import hashlib
import json
import posixpath
import re
from urllib.parse import quote

from core import fsUtil, names
from doctor import doctor
from web import once
from web.panels.base import PanelError
from web.panels.notes import digest, swapped
from web.store import HIDDEN, NotAllowed

NAME = "files"
LOCK = "notes"
TEXT = {".md", ".txt", ".json", ".csv", ".yml", ".yaml", ".log", ".ini", ".toml"}
MAX_TEXT = 1_000_000  # bytes of a text file shown or saved
SHOWN = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
         ".bmp": "image/bmp", ".avif": "image/avif", ".pdf": "application/pdf"}  # never svg or html: they can run scripts
MEDIA = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm", ".3gp": "video/3gpp",
         ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav", ".ogg": "audio/ogg",
         ".opus": "audio/ogg", ".flac": "audio/flac"}  # the same lists: web/src/lib/kept.ts, mdTasks.ts; capture/capture.py
MAX_SHOWN = 50 * 1024 * 1024  # a picture or PDF is loaded whole; a video or sound as it plays
NAMED = re.compile(r"^(?:image|video|audio)-\d{4}-\d\d-\d\d-\d{6}-[0-9a-z]{4,8}\.[0-9a-z]{3,4}$")  # a name the page may give (lib/pictures.ts)


def brokenLinks(store) -> list[str]:
    d = doctor.Doctor(store.brain, False, store.today())
    d.current = "brokenLinks"
    doctor.checkBrokenLinks(d)
    return [i["message"] for i in d.items]


def shown(path, size: int) -> str:
    """"image", "pdf", "video", "audio" or "" (cannot be shown)."""
    if kind := MEDIA.get(path.suffix.lower()):
        return kind.partition("/")[0]
    kind = SHOWN.get(path.suffix.lower(), "") if size <= MAX_SHOWN else ""
    return "pdf" if kind.endswith("/pdf") else "image" if kind else ""


def embedded(store, name: str, note: str):
    """The file a note's ![[name]], [[name.pdf]] or ![](name) means, as in Obsidian: next to the note, from the brain's root, else the
    file of that name (or path end) anywhere; None when there is none."""
    name = name.replace("\\", "/").strip()
    for rel in (posixpath.normpath(posixpath.join(posixpath.dirname(note), name)), posixpath.normpath(name.lstrip("/"))):
        try:
            if rel != "." and (path := store.anyPath(rel)).is_file():
                return path
        except NotAllowed:
            pass
    end = "/" + posixpath.normpath(name.lstrip("/")).lower()
    for top in ("attachments", "private/attachments", ""):  # where pasted pictures are; the whole brain only when it is not there
        found = [p for p in fsUtil.walkFiles(store.brain / top, store.hidden) if ("/" + (rel := store.rel(p))).lower().endswith(end)
                 and not any(part.startswith(".") for part in rel.split("/")[:-1])]
        if found:
            return store.anyPath(store.rel(min(found, key=lambda p: (len(p.parts), str(p)))))
    return None


def attach(store, body: dict) -> dict:
    """A picture, video or sound put into a note (the request's raw body): into attachments/, for a private note private/attachments/
    (agents never read it there). Answer: its name for ![[name]]. as: the name the page gave it already (pasted without a
    connection: the note's text names it)."""
    data, name, wanted = body.get("bytes"), body.get("name"), body.get("as") or ""
    if not isinstance(data, bytes) or not data or not isinstance(name, str) or len(name) > 255 or not isinstance(wanted, str):
        raise PanelError(400, "badInput")
    suffix = posixpath.splitext(name)[1].lower()
    kind = (SHOWN.get(suffix) or MEDIA.get(suffix, "")).partition("/")[0]
    if kind not in ("image", "video", "audio"):
        raise PanelError(400, "notImage")
    if made := once.before(store, body.get("id")):  # sent again, its answer was lost
        return {"name": posixpath.basename(made), "path": made}
    from core import lock  # noqa: PLC0415
    folder = store.brain / ("private/attachments" if body.get("private") == "1" else "attachments")
    with lock.held(store.brain, LOCK):
        folder.mkdir(parents=True, exist_ok=True)
        stem, n, there = f"{kind}-{store.now():%Y-%m-%d-%H%M%S}", 1, names.used(store.brain)
        if NAMED.match(wanted) and wanted.endswith(suffix):
            stem = wanted[:-len(suffix)]
        while (free := stem + (f"-{n}" if n > 1 else "")) + suffix in there:  # ![[name]] must mean one file
            n += 1
        path = folder / (free + suffix)
        store.journal([store.rel(path)])
        fsUtil.atomicWrite(path, data, root=store.brain)
    once.done(store, body.get("id"), store.rel(path))
    return {"name": path.name, "path": store.rel(path)}


def raw(store, query: dict) -> tuple:
    """A picture, PDF, video or sound: its path, content type and headers (the name it is saved with)."""
    try:
        path = embedded(store, query["name"], query.get("from", "")) if query.get("name") else store.anyPath(query.get("path", ""))
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    if path is None or not path.is_file() or not shown(path, path.stat().st_size):
        raise PanelError(404, "notFound")
    suffix = path.suffix.lower()
    return (path, SHOWN.get(suffix) or MEDIA[suffix],
            {"Content-Disposition": f"inline; filename*=UTF-8''{quote(path.name, safe='')}"})


def place(store, query: dict) -> str:
    """Where the Files screen looks for a file raw could not give: it is there but too big to show, else the name as asked."""
    try:
        if query.get("name") and (path := embedded(store, query["name"], query.get("from", ""))):
            return store.rel(path)
    except NotAllowed:
        pass
    return (query.get("name") or query.get("path") or "").strip("/")


def entry(store, path) -> dict:
    st = path.stat()
    folder = path.is_dir()
    return {"name": path.name, "path": store.rel(path), "dir": folder, "size": 0 if folder else st.st_size,
            "modified": st.st_mtime, "text": not folder and path.suffix.lower() in TEXT,
            "shown": "" if folder else shown(path, st.st_size),
            "count": sum(1 for x in path.iterdir() if visible(x)) if folder else 0}


def visible(path) -> bool:
    return not path.name.startswith(".") and path.name not in HIDDEN and not fsUtil.isLink(path)


def contentHash(data: bytes) -> str:
    """Of the bytes as they are (a device's copy: panels/offline.py); a note's version is notes.digest."""
    return hashlib.sha256(data).hexdigest()[:32]


def listing(store, path) -> list[dict]:
    items = []
    for x in path.iterdir():
        try:
            if visible(x) and (x.is_dir() or x.is_file()):
                items.append(entry(store, x))
        except OSError:  # moved or deleted just now, or a folder this user may not read
            pass
    return sorted(items, key=lambda e: (not e["dir"], e["name"].lower()))


def file(store, path) -> dict:
    rel, st = store.rel(path), path.stat()
    out = {"kind": "file", "path": rel, "name": path.name, "size": st.st_size, "modified": st.st_mtime,
           "private": store.isPrivate(rel), "text": None, "hash": "",
           "shown": shown(path, st.st_size)}
    if path.suffix.lower() in TEXT and st.st_size <= MAX_TEXT:
        try:  # only UTF-8 opens: saving another encoding back as UTF-8 would change its bytes
            text = (fsUtil.currentBytes(path) or b"").decode("utf-8-sig").replace("\r\n", "\n")
            out.update(text=text, hash=digest(text))
        except UnicodeDecodeError:
            out["notUtf8"] = True
    return out


def data(store, query: dict) -> dict:
    if query.get("broken"):
        return {"brokenLinks": store.checked("broken", lambda: brokenLinks(store))}
    try:  # name: the file a note's [[name]] means
        path = embedded(store, query["name"], query.get("from", "")) if query.get("name") else store.anyPath(query.get("path", ""))
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    if path is None:
        raise PanelError(404, "notFound")
    if path.is_file():
        return file(store, path)
    if not path.is_dir():
        raise PanelError(404, "notFound")
    out = {"kind": "dir", "path": store.rel(path) if path != store.brain else "", "entries": listing(store, path),
           "tree": store.folders()}
    return out


def save(store, body: dict) -> dict:
    """Save a text file if it is still the version the page opened (409 changedMeanwhile otherwise). JSON must parse."""
    rel, text, base = body.get("path"), body.get("text"), body.get("hash")
    if not isinstance(rel, str) or not isinstance(text, str) or not isinstance(base, str):
        raise PanelError(400, "badInput")
    if len(text.encode("utf-8")) > MAX_TEXT:
        raise PanelError(400, "tooLong")
    try:
        path = store.anyPath(rel)
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    if not path.is_file() or path.suffix.lower() not in TEXT:
        raise PanelError(404, "notFound")
    text = text.replace("\r\n", "\n")
    if path.suffix.lower() == ".json":
        try:
            json.loads(text)
        except ValueError:
            raise PanelError(400, "badJson")
    from core import lock  # noqa: PLC0415
    with lock.held(store.brain, LOCK):
        try:
            path.read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise PanelError(400, "notUtf8")
        fsUtil.rewrite(path, lambda old: swapped(store, store.rel(path), old, text, base, body.get("keepOther") is True),
                       store.brain, before=lambda: store.journal([store.rel(path)]))
    return file(store, path)


def changedSince(path, body: dict) -> None:
    """Sent later (web/src/lib/queue.ts): a file that changed after the user chose to delete it stays; the page asks.
    hash: the version of a text; content: contentHash (what a device's copy knows of a picture)."""
    if body.get("hash") and path.suffix.lower() in TEXT and path.stat().st_size <= MAX_TEXT:
        changed = digest(fsUtil.readNote(path)) != body["hash"]
    else:
        changed = bool(body.get("content")) and (path.stat().st_size > MAX_SHOWN or contentHash(path.read_bytes()) != body["content"])
    if changed:
        raise PanelError(409, "changedMeanwhile")


def trashFile(store, body: dict) -> dict:
    rel = body.get("path")
    if not isinstance(rel, str) or not rel.strip("/"):
        raise PanelError(400, "badInput")
    from core import lock  # noqa: PLC0415
    from trash import trash  # noqa: PLC0415
    from web.panels.trash import refusal  # noqa: PLC0415
    try:
        path = store.anyPath(rel)
        if not path.is_file():
            raise PanelError(404, "notFound")
        with lock.held(store.brain, LOCK):
            changedSince(path, body)
            store.journal([store.rel(path)])
            dst = trash.moveOne(store.brain, path)
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    except trash.TrashError as e:
        raise refusal(e) from None
    return {"trashed": dst.removeprefix("trash/")}


ACTIONS = {"save": save, "trash": trashFile, "attach": attach}
