"""The Panel screen: the notes of panels/ (text.py) as they are, with the ticks of this month, the last and the next. The page reads them
itself (web/src/features/panel/text.ts), so it shows and changes them without a connection too. Ticks: panels/done/<name>-YYYY-MM.md,
a line for each (`- 2026-12-27 07:30 Get up (done 07:41)`: when it was ticked, by the clock of the device; with its date when that was another
day; lines from before 0.39.0 have none). Deleting a panel moves it to the trash (K17); its ticks stay."""

import os
import re
from datetime import timedelta

from capture.capture import camelName
from core import fsUtil, lock, names, settings
from panel import text as panelText
from panel import window
from web.panels import notes
from web.panels.base import PanelError, day, oneLine
from web.store import NotAllowed

NAME = "panel"
FOLDER, DONE = "panels", "panels/done"
LOCK = "panels"
READS = "panelReads"  # settings.json: {window: the notes the user lets it read}
TICK = re.compile(r"^- (\d{4}-\d{2}-\d{2}) (.+?)\s*$")
AT = re.compile(r"(?:(\d{4}-\d{2}-\d{2}) )?(?:[01]\d|2[0-3]):[0-5]\d")
WHEN = re.compile(rf" \(done ({AT.pattern})\)$")
TYPES = ("day", "week", "table", "calendar", "reminders")
MAX_LINE = 2000


def nameOf(rel: str) -> str:
    return rel.rsplit("/", 1)[-1][:-3]


def months(store) -> list[str]:
    first = store.today().replace(day=1)
    return [f"{x:%Y-%m}" for x in (first - timedelta(days=1), first, first + timedelta(days=31))]


def mark(line: str) -> tuple[str, str, str] | None:
    """(day, key, when it was ticked or "") of a line of panels/done/."""
    m = TICK.match(line)
    at = WHEN.search(m[2]) if m else None
    return (m[1], m[2][:at.start()] if at else m[2], at[1] if at else "") if m else None


def ticks(store, name: str, now: dict) -> tuple[dict[str, list[str]], dict[str, dict[str, str]]]:
    """({day: keys}, {day: {key: when}}) of a panel (now: parsed) for these months; of reminders also for the months they are for."""
    done, at = {}, {}
    more = {r["date"][:7] for s in now["sections"] for r in s["rows"] if r.get("date")} if now["type"] == "reminders" else ()
    for month in dict.fromkeys([*months(store), *sorted(more, reverse=True)[:36]]):
        path = store.brain / DONE / f"{name}-{month}.md"
        if path.is_file():
            for line in fsUtil.readNote(path).splitlines():
                if m := mark(line):
                    if m[1] not in done.setdefault(m[0], []):
                        done[m[0]].append(m[1])
                    if m[2]:
                        at.setdefault(m[0], {})[m[1]] = m[2]
    return done, at


def all_(store):
    """(rel, text) of each panel."""
    for path in sorted((store.brain / FOLDER).glob("*.md")):
        rel = f"{FOLDER}/{path.name}"
        if names.copyOf(rel):
            continue
        try:
            yield rel, store.read(rel)
        except (NotAllowed, OSError, ValueError):
            continue


def data(store, query: dict) -> dict:
    allowed, out = settings.read(store.brain).get(READS), []
    for rel, text in all_(store):
        now = panelText.parse(text)
        done, at = ticks(store, nameOf(rel), now)
        one = {"path": rel, "name": nameOf(rel), "text": text, "hash": notes.digest(text), "done": done, "at": at}
        if now["type"] == "window":
            page, csp = window.build(text)
            wants, may = window.reads(text), allowed.get(one["name"]) if isinstance(allowed, dict) else None
            one["window"] = {"page": page, "csp": csp, "reads": wants, "allowed": not wants or may == wants, "notes": seen(store, wants) if may == wants else {}}
        out.append(one)
    return {"panels": out, "today": f"{store.today():%Y-%m-%d}"}


def seen(store, wants: list[str]) -> dict[str, str | None]:
    """The texts of the notes a window may read. Never one in private/."""
    out = {}
    for rel in wants:
        try:
            real = os.path.relpath(os.path.realpath(store.path(rel)), os.path.realpath(store.brain))  # a folder in between may lead there
            out[rel] = None if fsUtil.isPrivate(rel) or fsUtil.isPrivate(real) else store.read(rel)
        except (NotAllowed, OSError, ValueError):
            out[rel] = None
    return out


def panelPath(store, value) -> str:
    if not isinstance(value, str) or not re.fullmatch(rf"{FOLDER}/[^/\\]+\.md", value) or not store.path(value).is_file():
        raise PanelError(404, "notFound")
    return value


def line(value) -> str:
    if not isinstance(value, str) or "\n" in value or "\r" in value or len(value) > MAX_LINE:
        raise PanelError(400, "badInput")
    return value.rstrip()


def tick(store, body: dict) -> dict:
    """{name, day, key, on, at?}: done on that day, or not. at: when it was ticked ("10:04", with its date when it was another day); ticked
    already: only this changes."""
    rel, when, key = panelPath(store, f"{FOLDER}/{body.get('name')}.md"), body.get("day"), " ".join(line(body.get("key")).split())
    if not isinstance(when, str) or len(when) != 10 or day(when) is None or not key:
        raise PanelError(400, "badInput")
    at = AT.fullmatch(body["at"]) if isinstance(body.get("at"), str) else None
    if body.get("at") not in (None, "") and (not at or at[1] and day(at[1]) is None):
        raise PanelError(400, "badInput")
    name = nameOf(rel)
    this, start = f"- {when} {key}" + (f" (done {at[0].removeprefix(when + ' ')})" if at else ""), f"# {name} {when[:7]}\n\n"

    def change(text: str) -> str:
        lines = text.split("\n")
        there = [n for n, x in enumerate(lines) if (m := mark(x)) and m[:2] == (when, key)]
        if body.get("on") is not False:
            if there and at:
                lines[there[0]] = this
                return "\n".join(x for n, x in enumerate(lines) if n not in there[1:])
            return text if there else text.rstrip("\n") + ("\n\n" if text.strip().count("\n") == 0 else "\n") + this + "\n"
        return "\n".join(x for n, x in enumerate(lines) if n not in there)
    if body.get("on") is not False or (store.brain / DONE / f"{name}-{when[:7]}.md").is_file():
        store.update(f"{DONE}/{name}-{when[:7]}.md", change, LOCK, start)
    return data(store, {})


def edit(store, body: dict) -> dict:
    """{path, do, ...}: one line of the note (text.apply)."""
    rel, do = panelPath(store, body.get("path")), body.get("do")
    op = {}
    if do in ("edit", "move"):
        op = {"do": do, "line": line(body.get("line")), "from": line(body.get("from")), "at": body.get("at"), "of": body.get("of"), "text": line(body.get("text"))}
        if not op["line"].strip() or not all(isinstance(op[k], int) and op[k] >= 0 for k in ("at", "of")):
            raise PanelError(400, "badInput")
    if do in ("add", "move"):
        columns = body.get("columns") or ""
        op = {**op, "do": do, "heading": line(body.get("heading") or ""), "text": line(body.get("text")),
              "columns": "\n".join(line(x) for x in columns.split("\n")) if isinstance(columns, str) else ""}
        if not op["text"].strip() or op["heading"] and not panelText.HEAD.match(op["heading"]) or op["columns"].count("\n") > 1:
            raise PanelError(400, "badInput")
    elif do == "front" and body.get("key") == "remind":
        op = {"do": do, "key": "remind", "value": line(body.get("value"))}
        if op["value"] and not (op["value"].isdecimal() and int(op["value"]) <= 1440):
            raise PanelError(400, "badInput")
    if not op:
        raise PanelError(400, "badInput")
    was = []

    def change(text: str) -> str:
        was[:] = [text, panelText.apply(text, op)]
        return was[1]
    try:
        store.update(rel, change, LOCK, None)
    except panelText.Gone:
        raise PanelError(409, "changedMeanwhile") from None
    if do in ("edit", "move") and op["text"] and (keys := renamed(*was)):
        carry(store, nameOf(rel), *keys)
    out = data(store, {})
    return {**out, "path": rel, "hash": next((x["hash"] for x in out["panels"] if x["path"] == rel), "")}


def renamed(before: str, now: str) -> tuple[str, str] | None:
    """(key before, key now) of the one row a change gave other words: its ticks go with it. A reminder for another time is a new one."""
    def rows(text: str) -> dict:
        p = panelText.parse(text)
        return {r["key"]: (p["type"], r.get("date"), r.get("time")) for s in p["sections"] for r in s["rows"]}
    a, b = rows(before), rows(now)
    gone, made = [k for k in a if k not in b], [k for k in b if k not in a]
    if len(gone) != 1 or len(made) != 1 or a[gone[0]][0] == "reminders" and a[gone[0]] != b[made[0]]:
        return None
    return gone[0], made[0]


def carry(store, name: str, old: str, new: str) -> None:
    def change(text: str) -> str:
        return "\n".join(f"- {m[0]} {new}" + (f" (done {m[2]})" if m[2] else "") if (m := mark(x)) and m[1] == old else x for x in text.split("\n"))
    for path in sorted((store.brain / DONE).glob(f"{name}-*.md")):
        if re.fullmatch(re.escape(name) + r"-\d{4}-\d{2}\.md", path.name) and f" {old}" in fsUtil.readNote(path):
            store.update(f"{DONE}/{path.name}", change, LOCK, None)


def create(store, body: dict) -> dict:
    kind, title = body.get("type"), oneLine(body.get("title"), 80)
    if kind not in TYPES:
        raise PanelError(400, "badInput")
    base = camelName(title, "panel")
    with lock.held(store.brain, LOCK):
        there = {p.name.lower() for p in (store.brain / FOLDER).glob("*")}
        name = next(n for n in (base, *(f"{base}{i}" for i in range(2, 1000))) if f"{n}.md".lower() not in there)
        path = store.path(f"{FOLDER}/{name}.md")
        store.journal([store.rel(path)])
        fsUtil.atomicWrite(path, f"---\ntype: {kind}\n---\n# {title}\n", store.brain)
    return {**data(store, {}), "made": {"path": store.rel(path), "hash": ""}}


def trash(store, body: dict) -> dict:
    rel = panelPath(store, body.get("path"))
    gone = notes.trashNote(store, {"path": rel, "hash": body.get("hash")})["trashed"]
    let(store, nameOf(rel), [])  # a new one of the same name asks again
    return {**data(store, {}), "trashed": gone}


def allow(store, body: dict) -> dict:
    """The user lets a window read exactly the notes it names now ([]: none any more)."""
    rel, reads = panelPath(store, body.get("path")), body.get("reads")
    if not isinstance(reads, list) or reads and reads != window.reads(store.read(rel)):
        raise PanelError(409, "changedMeanwhile")
    let(store, nameOf(rel), reads)
    return data(store, {})


def let(store, name: str, reads: list[str]) -> None:
    was = settings.read(store.brain).get(READS)
    now = {k: v for k, v in (was if isinstance(was, dict) else {}).items() if k != name and (store.brain / FOLDER / f"{k}.md").is_file()}
    settings.put(store.brain, READS, {**now, **({name: reads} if reads else {})} or None)


def page(store, query: dict) -> tuple[bytes, str, dict]:
    """The frame of a window (web/app.py serves it with these headers)."""
    text = store.read(panelPath(store, query.get("path")))
    if panelText.parse(text)["type"] != "window":
        raise PanelError(404, "notFound")
    html, csp = window.build(text)
    return html.encode("utf-8"), "text/html; charset=utf-8", {**window.HEADERS, "Content-Security-Policy": csp}


ACTIONS = {"tick": tick, "edit": edit, "create": create, "trash": trash, "allow": allow}
PAGES = {"window": page}
