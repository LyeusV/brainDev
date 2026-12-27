"""What the page sends a second time is done once. A phone can lose the answer of a write that did arrive; the page then
sends it again with the same id, maybe days later, and the server answers with what the first one made. Kept: the last KEEP
ids (<data>/web/<brain key>/sentIds.jsonl, a line for each; lost without harm, K6)."""

import json
import re
import threading

from core import fsUtil
from web import control

FILE = "sentIds.jsonl"
OLD = "sentIds.json"  # up to 0.31: one object, the last 500
KEEP = 20_000  # a device may be away for weeks while the others go on writing
WRITING = threading.RLock()  # captures run outside the server's one lock
KNOWN: dict = {}  # folder -> (size of the file when it was read, {id: made})
ID = re.compile(r"^[0-9A-Za-z.-]{8,64}$")


def read(store) -> dict:
    folder = control.stateDir(store.brain)
    with WRITING:
        try:
            size = (folder / FILE).stat().st_size
        except OSError:
            size = -1
        if folder in KNOWN and KNOWN[folder][0] == size:
            return KNOWN[folder][1]
        found = older(folder)
        try:
            lines = (folder / FILE).read_text(encoding="utf-8").splitlines() if size > 0 else []
        except (OSError, ValueError):
            lines = []
        for line in lines:
            try:
                sent, made = json.loads(line)
                found.pop(sent, None)  # the newest at the end
                found[sent] = made
            except (ValueError, TypeError):  # an empty line, or one cut short by a power cut
                continue
        KNOWN[folder] = (size, found)
        return found


def older(folder) -> dict:
    try:
        data = json.loads((folder / OLD).read_text(encoding="utf-8"))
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
            data = read(store)
            data.pop(sent, None)
            data[sent] = made
            folder.mkdir(parents=True, exist_ok=True)
            if len(data) > KEEP * 1.2 or (folder / OLD).exists():
                data = dict(list(data.items())[-KEEP:])
                fsUtil.atomicWrite(folder / FILE, "".join(json.dumps(x) + "\n" for x in data.items()))
                (folder / OLD).unlink(missing_ok=True)
            else:
                with open(folder / FILE, "a", encoding="utf-8", newline="\n") as f:
                    f.write("\n" + json.dumps([sent, made]) + "\n")  # on a line of its own, also after one cut short
            KNOWN[folder] = ((folder / FILE).stat().st_size, data)
    except OSError:
        KNOWN.pop(folder, None)  # the write itself is done; only a second sending would not be noticed
