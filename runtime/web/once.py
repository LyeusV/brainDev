"""What the page sends a second time is done once. A phone can lose the answer of a write that did arrive; the page then
sends it again with the same id, and the server answers with what the first one made. Kept: the last KEEP ids
(<data>/web/<brain key>/sentIds.json; lost without harm, K6)."""

import json
import re
import threading

from core import fsUtil
from web import control

FILE = "sentIds.json"
KEEP = 500
WRITING = threading.Lock()  # captures run outside the server's one lock
ID = re.compile(r"^[0-9A-Za-z-]{8,64}$")


def read(store) -> dict:
    try:
        data = json.loads((control.stateDir(store.brain) / FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def before(store, sent) -> str | None:
    """What the first request with this id made (a path, or "" when there is nothing to name), or None."""
    return read(store).get(sent) if isinstance(sent, str) else None


def done(store, sent, made: str = "") -> None:
    if not isinstance(sent, str) or not ID.match(sent):
        return
    folder = control.stateDir(store.brain)
    try:
        with WRITING:
            data = {**read(store), sent: made}
            folder.mkdir(parents=True, exist_ok=True)
            fsUtil.atomicWrite(folder / FILE, json.dumps(dict(list(data.items())[-KEEP:])) + "\n")
    except OSError:
        pass  # the write itself is done; only a second sending would not be noticed
