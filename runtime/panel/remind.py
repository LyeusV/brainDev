"""Reminders: the server looks a few times a minute which rows with a time come next (`remind: <minutes before>` in the panel) and tells
the devices through notify/. Its clock is the brain's (the container has the host's). A row that is ticked already is left out; an
exam of a calendar is also told the evening before; a panel of reminders tells on time without being asked to. A row is told once: its
name goes along (notify/push.py, op); one whose words or time change right after that is the same one (again)."""

import hashlib
from datetime import datetime, timedelta
from pathlib import Path

from core import features, hookSafe
from panel import panel
from panel import text as panelText

LATE = timedelta(minutes=5)  # the server was away for so long: still told
EVENING = 18  # o'clock
MORNING = "09:00"  # a reminder of a day without a time
SEEN: dict[tuple, dict] = {}  # (brain, panel): {keys: its rows at the last look, told: {key: (id, when), of the last hour}}


def due(p: dict, now: datetime, done: dict) -> list[dict]:
    """[{id, key, at}] of what has to be told between now - LATE and now. p: the parsed panel."""
    minutes = 0 if p["remind"] is None and p["type"] == "reminders" else p["remind"]
    if minutes is None or p["type"] not in ("day", "week", "calendar", "reminders"):
        return []
    before, found = timedelta(minutes=minutes), []
    if p["type"] == "reminders":
        for r in (r for s in p["sections"] for r in s["rows"] if r.get("date") and r["key"] not in done.get(r["date"], [])):
            try:
                found.append((datetime.strptime(f"{r['date']} {r['time'] or MORNING}", "%Y-%m-%d %H:%M") - (before if r["time"] else timedelta()), "", r["date"], r))
            except (ValueError, OverflowError):
                continue
    elif p["type"] == "calendar":
        for r in (r for s in p["sections"] for r in s["rows"] if r.get("date")):
            try:
                at = datetime.strptime(f"{r['date']} {r['time'] or '00:00'}", "%Y-%m-%d %H:%M")
                evening = datetime(at.year, at.month, at.day, EVENING) - timedelta(days=1)
                early = at - before
            except (ValueError, OverflowError):
                continue
            found.append((evening, "evening", r["date"], r))
            if r["time"]:
                found.append((early, "", r["date"], r))
    else:
        for n in (0, 1):  # tomorrow too: 10 minutes before 00:05 is today
            date = f"{now + timedelta(days=n):%Y-%m-%d}"
            for r in panelText.rowsOn(p["sections"], (now + timedelta(days=n)).weekday()):
                if r["time"] and r["key"] not in done.get(date, []):
                    found.append((datetime.strptime(f"{date} {r['time']}", "%Y-%m-%d %H:%M") - before, "", date, r))
    return [{"id": hashlib.sha1(f"{date} {kind} {r['key']}".encode()).hexdigest()[:16], "key": r["key"], "at": at} for at, kind, date, r in found if now - LATE < at <= now]


def told(brain: Path, name: str, p: dict, now: datetime) -> dict:
    """{key: (id, when)} of the rows told a moment ago. A row in whose place one with its time or its words came since the last look is that one now: it was changed."""
    keys = {r["key"] for s in p["sections"] for r in s["rows"]}
    was = SEEN.get((str(brain), name), {"keys": keys, "told": {}})
    kept = {k: x for k, x in was["told"].items() if abs(now - x[1]) < timedelta(hours=1)}
    gone, new = was["keys"] - keys, keys - was["keys"]
    if len(gone) == len(new) == 1 and (key := gone.pop()) in kept:
        a, b = (panelText.row("", k) for k in (key, *new))
        if a["text"] == b["text"] or (a["date"], a["time"]) == (b["date"], b["time"]):  # else it is another one
            kept[new.pop()] = kept.pop(key)
    SEEN[str(brain), name] = {"keys": keys, "told": kept}
    return kept


def look(brain: Path, now: datetime | None = None) -> None:
    from web.store import Store  # noqa: PLC0415
    store, now = Store(brain), now or datetime.now()
    for rel, text in panel.all_(store):
        name = panel.nameOf(rel)
        try:
            p = panelText.parse(text)
            found = due(p, now, panel.ticks(store, name, p)[0])
        except Exception as e:  # noqa: BLE001  one note must not silence the others
            hookSafe.record(f"panel.{name}", e)
            continue
        before = told(brain, name, p, now)
        for one in found:
            ident, at = before.get(one["key"], ("", now))
            if not ident or ident == one["id"] or abs(at - one["at"]) >= LATE:  # changed to a later time: told again then
                features.call(brain, "notify", "tell", "remind", p["title"] or name, one["key"], op=f"panel-{name}-{one['id']}")
                before[one["key"]] = one["id"], one["at"]
