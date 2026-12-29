"""The Routines screen: the notes of routines/ (routines.py says what stands in them). A note is written here; what runs is only what an
approved device has signed for its computer (panel.py order), so nothing here starts anything."""

import re

from agent import routines
from core import fsUtil
from trash import trash
from web.panels.base import PanelError, frontmatter

NAME, LOCK, DIR = "routines", "routines", "routines"
MOST = 200


def parse(key: str, text: str) -> dict:
    """What stands in a note; `bad`: something in it is not to be used so."""
    head, body = frontmatter(text), re.sub(r"\A---\n.*?\n---[ \t]*\n", "", text, flags=re.S)
    title = re.search(r"(?m)^#\s+(.+)$", body)
    words = lambda k: [x.strip() for x in head.get(k, "").strip("[]").split(",") if x.strip()]  # noqa: E731
    days = [x.lower()[:3] for x in words("days") if x.lower() not in ("daily", "every day")]
    r = {"key": key, "name": title[1].strip()[:80] if title else key, "text": (body[:title.start()] + body[title.end():] if title else body).strip(), "time": head.get("time", "").zfill(5),
         "agent": head.get("agent", "") or "claude", "model": head.get("model", ""), "effort": head.get("effort", ""), "folder": head.get("folder", ""),
         "writes": head.get("writes", "").lower() in ("yes", "true"), "days": [routines.DAYS.index(d) for d in days if d in routines.DAYS], "may": words("may"), "commands": words("commands")}
    try:
        if any(d not in routines.DAYS for d in days):
            raise ValueError
        return {**routines.clean(r), "computer": head.get("computer", ""), "bad": False}
    except ValueError:
        return {**r, "computer": head.get("computer", ""), "bad": True}


def write(r: dict, computer: str) -> str:
    rows = {"type": "routine", "days": ", ".join(routines.DAYS[d] for d in r["days"]) or "daily", "time": r["time"], "agent": r["agent"], "model": r["model"], "effort": r["effort"],
            "folder": r["folder"], "computer": computer, "writes": "yes" if r["writes"] else "no", "may": ", ".join(r["may"]), "commands": ", ".join(r["commands"])}
    return "---\n" + "".join(f"{k}: {v}".rstrip() + "\n" for k, v in rows.items()) + f"---\n\n# {r['name']}\n\n{r['text']}\n"


def data(store, query: dict) -> dict:
    out = []
    for rel, path in list(store.notes(DIR))[:MOST]:
        if rel.count("/") != 1 or not routines.KEY.fullmatch(path.stem):
            continue
        try:
            text = store.read(rel)
        except (OSError, fsUtil.WriteRefused):
            continue
        if frontmatter(text).get("type") == "routine":
            out.append({**parse(path.stem, text), "path": rel})
    return {"routines": sorted(out, key=lambda r: (r["time"], r["name"].lower()))}


def save(store, body: dict) -> dict:
    """{routine, computer, new?, was?}. was: the routine as the page showed it. The note says something else by now (an agent, another
    device): that text goes to the trash, not away."""
    try:
        r = routines.clean(body.get("routine"))
    except ValueError:
        raise PanelError(400, "badInput") from None
    computer = body.get("computer")
    if not isinstance(computer, str) or len(computer) > 100 or "\n" in computer or "\n" in r["folder"]:
        raise PanelError(400, "badInput")
    rel = f"{DIR}/{r['key']}.md"

    def change(old: str) -> str:
        there = parse(r["key"], old) if old else {}
        if body.get("new") is True and there and there["text"] != r["text"]:
            raise PanelError(409, "exists")
        if there and isinstance(was := body.get("was"), dict) and any(there.get(k) not in (v, r.get(k)) for k, v in was.items()):
            trash.keepText(store.brain, rel, old)
        return write(r, computer)
    store.update(rel, change, LOCK)
    return data(store, {})


def delete(store, body: dict) -> dict:
    key = body.get("key")
    if not isinstance(key, str) or not routines.KEY.fullmatch(key):
        raise PanelError(400, "badInput")
    rel = f"{DIR}/{key}.md"
    if not store.path(rel).is_file():
        raise PanelError(404, "notFound")
    trashed = store.trash(rel, LOCK)
    return {**data(store, {}), "trashed": trashed.removeprefix("trash/")}  # its name on the Trash screen: the page offers Undo


ACTIONS = {"save": save, "delete": delete}
