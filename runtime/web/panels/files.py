"""Files: notes per top folder (private/ only counted) and broken links (the doctor's check)."""

from doctor import doctor
from web.store import HIDDEN

NAME = "files"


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


def data(store, query: dict) -> dict:
    return {"folders": folders(store), "brokenLinks": brokenLinks(store)}


ACTIONS = {}
