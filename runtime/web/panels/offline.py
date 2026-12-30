"""Offline: what a device keeps to use without a connection, when the user switched that on there (web/src/lib/offline.ts):
everything the page can show. This answer is the list of all visible files with a hash of each (files: [path, size, modified,
hash, first line of a note]); the device asks for the contents it does not have yet: texts here (texts), pictures and PDFs
through /api/files/raw. The other screens' last answers it keeps as they are. have: the digest of the list the device has;
when nothing changed only that is said. v: the page's way to keep things (an older page gets nothing and keeps what it has)."""

import hashlib
import json

from core import fsUtil
from web.panels import files
from web.panels.base import PanelError, firstLine
from web.panels.notes import digest, pinned
from web.store import MAX_READ, NotAllowed

NAME = "offline"
VERSION = "2"
MAX_ANSWER = 3_000_000  # characters of texts in one answer; the device asks again for the rest
MAX_ASKED = 5000
MAX_KEPT = 20 * 1024 * 1024  # bytes: a bigger picture or PDF is not put on a phone


def kept(path, size: int) -> bool:
    """The page can show what is in it."""
    suffix = path.suffix.lower()
    return size <= (MAX_READ if suffix == ".md" else files.MAX_TEXT) if suffix in files.TEXT else size <= MAX_KEPT and suffix in files.SHOWN  # no video or sound: a phone would fill up


def entries(store) -> list[list]:
    def look(path) -> list | None:
        rel = store.rel(path)
        if any(part.startswith(".") for part in rel.split("/")):
            return None
        try:
            st = path.stat()
            mark, known = (st.st_mtime_ns, st.st_size), store.hashes.get(rel)
            if not known or known[0] != mark:
                hashed = files.contentHash(path.read_bytes()) if kept(path, st.st_size) else ""
                known = store.hashes[rel] = (mark, hashed, firstLine(path) if path.suffix.lower() == ".md" else "")
        except OSError:  # moved, deleted or held by another program just now: the next look has it
            return None
        return [rel, st.st_size, int(st.st_mtime), known[1], known[2]]
    return [e for e in fsUtil.sideBySide(look, list(fsUtil.walkFiles(store.brain, store.hidden))) if e]


def data(store, query: dict) -> dict:
    if query.get("v") != VERSION:
        raise PanelError(404, "notFound")
    found = {"files": entries(store), "folders": store.folders()}
    found["pinned"] = pinned(store, [f[0] for f in found["files"] if f[0].lower().endswith(".md")])
    mark = hashlib.sha256(json.dumps(found, sort_keys=True).encode("utf-8", "surrogatepass")).hexdigest()[:32]
    return {"digest": mark, "same": True} if query.get("have") == mark else {"digest": mark, **found}


def texts(store, body: dict) -> dict:
    """{texts: {path: {text, hash, content}}, left: [paths]}: the texts of body.paths; left: ask again for these. One that is
    gone or cannot be read is in neither. text: as the Notes screen shows it; exact false: its bytes are not UTF-8 (Files does
    not open it). content: the hash of the bytes that were read."""
    paths = body.get("paths")
    if not isinstance(paths, list) or len(paths) > MAX_ASKED or not all(isinstance(p, str) for p in paths):
        raise PanelError(400, "badInput")
    out, room = {}, MAX_ANSWER
    for n, rel in enumerate(paths):
        try:
            path = store.anyPath(rel)
            if path.suffix.lower() not in files.TEXT or not path.is_file() or not kept(path, path.stat().st_size):
                continue
            raw = fsUtil.currentBytes(path) or b""
        except (OSError, NotAllowed):
            continue
        if len(raw) > room and out:
            return {"texts": out, "left": paths[n:]}
        room -= len(raw)
        text = fsUtil.decode(raw).replace("\r\n", "\n")
        out[rel] = {"text": text, "hash": digest(text), "content": files.contentHash(raw)}
        try:
            raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            out[rel]["exact"] = False
    return {"texts": out, "left": []}


ACTIONS = {"texts": texts}
READS = {"texts"}
