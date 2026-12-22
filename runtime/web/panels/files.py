"""Files: a browser of the whole brain (what the web may show: web/store.py). A folder lists its folders and files;
a text file (TEXT) is shown and can be saved with a version check, like a note; a picture or PDF (SHOWN) opens as it
is (raw); other files are only listed. The
brain root also has the folder counts and the broken links (the doctor's check). Move to trash = brain trash (K17).
"""

import json
from urllib.parse import quote

from core import fsUtil
from doctor import doctor
from web.panels.base import PanelError
from web.panels.notes import digest
from web.store import HIDDEN, NotAllowed

NAME = "files"
LOCK = "notes"
TEXT = {".md", ".txt", ".json", ".csv", ".yml", ".yaml", ".log", ".ini", ".toml"}
MAX_TEXT = 1_000_000  # bytes of a text file shown or saved
SHOWN = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
         ".bmp": "image/bmp", ".avif": "image/avif", ".pdf": "application/pdf"}  # never svg or html: they can run scripts
MAX_SHOWN = 50 * 1024 * 1024


def folders(store) -> list[dict]:
    out = []
    for d in sorted(p for p in store.brain.iterdir() if p.is_dir()):
        if d.name in HIDDEN and d.name not in ("private", "trash"):
            continue
        if d.name.startswith(".") and d.name not in HIDDEN:
            continue
        notes = sum(1 for _ in d.rglob("*.md"))
        files = sum(1 for f in d.rglob("*") if f.is_file() and f.name != ".gitkeep")
        out.append({"folder": d.name, "notes": notes, "files": files, "hidden": d.name in HIDDEN})
    return out


def brokenLinks(store) -> list[str]:
    d = doctor.Doctor(store.brain, False, store.today())
    d.current = "brokenLinks"
    doctor.checkBrokenLinks(d)
    return [i["message"] for i in d.items]


def shown(path, size: int) -> str:
    """"image", "pdf" or "" (cannot be shown)."""
    kind = SHOWN.get(path.suffix.lower(), "") if size <= MAX_SHOWN else ""
    return "pdf" if kind.endswith("/pdf") else "image" if kind else ""


def raw(store, query: dict) -> tuple[bytes, str, dict]:
    """A picture or PDF: its bytes, content type and headers (the name it is saved with)."""
    try:
        path = store.anyPath(query.get("path", ""))
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    if not path.is_file() or not shown(path, path.stat().st_size):
        raise PanelError(404, "notFound")
    return (path.read_bytes(), SHOWN[path.suffix.lower()],
            {"Content-Disposition": f"inline; filename*=UTF-8''{quote(path.name, safe='')}"})


def entry(store, path) -> dict:
    st = path.stat()
    folder = path.is_dir()
    return {"name": path.name, "path": store.rel(path), "dir": folder, "size": 0 if folder else st.st_size,
            "modified": st.st_mtime, "text": not folder and path.suffix.lower() in TEXT,
            "shown": "" if folder else shown(path, st.st_size),
            "count": sum(1 for x in path.iterdir() if visible(x)) if folder else 0}


def visible(path) -> bool:
    return not path.name.startswith(".") and path.name not in HIDDEN and not fsUtil.isLink(path)


def listing(store, path) -> list[dict]:
    items = [entry(store, x) for x in path.iterdir() if visible(x) and (x.is_dir() or x.is_file())]
    return sorted(items, key=lambda e: (not e["dir"], e["name"].lower()))


def file(store, path) -> dict:
    rel, st = store.rel(path), path.stat()
    out = {"kind": "file", "path": rel, "name": path.name, "size": st.st_size, "modified": st.st_mtime,
           "private": store.isPrivate(rel), "text": None, "hash": "",
           "shown": shown(path, st.st_size)}
    if path.suffix.lower() in TEXT and st.st_size <= MAX_TEXT:
        try:  # only UTF-8 opens: saving another encoding back as UTF-8 would change its bytes
            text = path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
            out.update(text=text, hash=digest(text))
        except UnicodeDecodeError:
            out["notUtf8"] = True
    return out


def data(store, query: dict) -> dict:
    try:
        path = store.anyPath(query.get("path", ""))
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    if path.is_file():
        return file(store, path)
    if not path.is_dir():
        raise PanelError(404, "notFound")
    out = {"kind": "dir", "path": store.rel(path) if path != store.brain else "", "entries": listing(store, path),
           "tree": store.folders()}
    if path == store.brain:
        out.update(folders=folders(store), brokenLinks=brokenLinks(store))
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
            old = path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
        except UnicodeDecodeError:
            raise PanelError(400, "notUtf8")
        if digest(old) != base:
            raise PanelError(409, "changedMeanwhile")
        if old != text:  # the file keeps its CRLF and BOM
            store.journal([store.rel(path)])
            fsUtil.atomicWrite(path, text, root=store.brain, keepNewlines=True)
    return file(store, path)


def trashFile(store, body: dict) -> dict:
    rel = body.get("path")
    if not isinstance(rel, str) or not rel.strip("/"):
        raise PanelError(400, "badInput")
    from core import lock  # noqa: PLC0415
    from trash import trash  # noqa: PLC0415
    try:
        path = store.anyPath(rel)
        if not path.is_file():
            raise PanelError(404, "notFound")
        with lock.held(store.brain, LOCK):
            store.journal([store.rel(path)])
            dst = trash.moveOne(store.brain, path)
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    except trash.TrashError as e:
        raise PanelError(403, "cannotTrash" if e.code == "cannotTrash" else "notAllowed")
    return {"trashed": dst.removeprefix("trash/")}


ACTIONS = {"save": save, "trash": trashFile}
