"""Files on their way from the page (a capture's: photos, videos), piece by piece: a cut connection goes on where it stopped, no
request is long (Cloudflare ends one at 100 MB and 100 s), and the server never holds a whole file in memory. They lie in the
data folder (<data>/web/<brain key>/parts/part-<id>) until the capture takes them (panels/capture.py); what nobody took goes after DAYS."""

import os
import shutil
import threading
import time

from core import fsUtil
from web import control, once
from web.panels.base import PanelError

PIECE = 4 * 1024 * 1024  # bytes: the most one request brings (web/src/lib/pieces.ts sends 2 MB)
DAYS = 14
FREE = 500_000_000  # bytes that stay free on the server
WRITING = threading.RLock()


def folder(store):
    return control.stateDir(store.brain) / "parts"


def place(store, ident, kind: str = "part"):
    """kind: "plan" is the server's own note on a capture under way; no request writes one."""
    if not isinstance(ident, str) or not once.ID.match(ident) or ident.strip(".") != ident:
        raise PanelError(400, "badInput")
    return folder(store) / f"{kind}-{ident}"


def have(store, ident) -> int:
    try:
        return place(store, ident).stat().st_size
    except OSError:
        return 0


def number(value) -> int:
    if isinstance(value, str) and value.isdecimal() and len(value) < 12:
        return int(value)
    raise PanelError(400, "badInput")


def put(store, body: dict, limit: int) -> dict:
    """One piece (the request's raw body): id, at: where it begins, size: of the whole file. Answer: how much is here now. A piece
    that begins elsewhere is not written: the page goes on from what the answer says."""
    data, at, size, path = body.get("bytes"), number(body.get("at")), number(body.get("size")), place(store, body.get("id"))
    if not isinstance(data, bytes) or not data or len(data) > PIECE or at + len(data) > size:
        raise PanelError(400, "badInput")
    if size > limit:
        raise PanelError(413, "fileTooBig")
    with WRITING:
        here = have(store, body["id"])
        if at != here:
            if here > size:  # not this file's
                path.unlink(missing_ok=True)
                here = 0
            return {"have": here}
        path.parent.mkdir(parents=True, exist_ok=True)
        if not at:
            sweep(store)
        if shutil.disk_usage(path.parent).free < FREE + 2 * size - at:  # here and in the brain; others may be on their way too
            raise PanelError(409, "diskFull")
        try:
            with open(path, "ab") as f:
                f.write(data)
        except OSError:
            if path.exists():  # half a piece: the next try begins where this one did
                os.truncate(path, at)
            raise
        return {"have": at + len(data)}


def ready(store, files) -> list[dict]:
    """The files of a capture ([{id, name, size}]), checked; missing: one of them has not arrived whole."""
    if not isinstance(files, list) or len(files) > 50:
        raise PanelError(400, "badInput")
    for f in files:
        if not isinstance(f, dict) or not isinstance(f.get("name"), str) or not f["name"].strip() or len(f["name"]) > 255 \
                or type(f.get("size")) is not int or f["size"] <= 0:
            raise PanelError(400, "badInput")
        place(store, f.get("id"))
    if len({f["id"] for f in files}) != len(files):
        raise PanelError(400, "badInput")
    return files


def drop(store, idents) -> None:
    for ident in idents:
        for kind in ("part", "plan"):
            try:
                place(store, ident, kind).unlink(missing_ok=True)
            except OSError:  # held by another program: sweep() has it
                pass


def sweep(store) -> None:
    for path in fsUtil.walkFiles(folder(store), set()):
        try:
            if time.time() - path.stat().st_mtime > DAYS * 86400:
                path.unlink()
        except OSError:
            pass
