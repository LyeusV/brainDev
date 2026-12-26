"""Offline: what a device keeps to read without a connection, when the user switched that on there (web/src/lib/offline.ts):
the plans of the last days and of the days to come, the open tasks, the newest notes with their texts. One answer, the
same shapes as the screens' own. have: the digest of what the device has; when nothing changed only that is said."""

import hashlib
import json

from web.panels import notes, plans, tasks
from web.store import NotAllowed

NAME = "offline"
NOTES = 200
MAX_TEXT = 3_000_000  # characters of all texts; what is over it is listed without its text


def data(store, query: dict) -> dict:
    tree = notes.tree(store)
    newest = sorted(tree["notes"], key=lambda n: (-n["modified"], n["path"]))[:NOTES]
    texts, room = {}, MAX_TEXT
    for n in newest:
        try:
            found = notes.note(store, n["path"])
        except (OSError, NotAllowed, notes.PanelError):  # deleted or held by another program just now, or too big for a note
            continue
        if len(found["text"]) <= room:
            room -= len(found["text"])
            texts[n["path"]] = found
    days = {**plans.data(store, {}), "older": []}
    days["openCount"] = sum(d["open"] for d in days["days"])
    board = tasks.data(store, {})
    board["tasks"] = [t for t in board["tasks"] if t["status"] != "done"]
    kept = {"plans": days, "tasks": board, "notes": {"folders": tree["folders"], "notes": newest}, "texts": texts}
    digest = hashlib.sha256(json.dumps(kept, sort_keys=True).encode("utf-8", "surrogatepass")).hexdigest()[:32]
    return {"digest": digest, "same": True} if query.get("have") == digest else {"digest": digest, **kept}


ACTIONS = {}
