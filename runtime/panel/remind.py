"""Reminders: the server looks a few times a minute which rows with a time come next (`remind: <minutes before>` in the panel) and tells
the devices through notify/. Its clock is the brain's (the container has the host's). A row that is ticked already is left out; an
exam of a calendar is also told the evening before. A row is told once: its name goes along (notify/push.py, op)."""

import hashlib
from datetime import datetime, timedelta
from pathlib import Path

from core import features, hookSafe
from panel import panel
from panel import text as panelText

LATE = timedelta(minutes=5)  # the server was away for so long: still told
EVENING = 18  # o'clock


def due(text: str, now: datetime, done: dict) -> list[tuple[str, str]]:
    """(id, text) of what has to be told between now - LATE and now."""
    p = panelText.parse(text)
    if p["remind"] is None or p["type"] not in ("day", "week", "calendar"):
        return []
    before, found = timedelta(minutes=p["remind"]), []
    if p["type"] == "calendar":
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
    return [(hashlib.sha1(f"{date} {kind} {r['key']}".encode()).hexdigest()[:16], r["key"]) for at, kind, date, r in found if now - LATE < at <= now]


def look(brain: Path, now: datetime | None = None) -> None:
    from web.store import Store  # noqa: PLC0415
    store, now = Store(brain), now or datetime.now()
    for rel, text in panel.all_(store):
        name = panel.nameOf(rel)
        try:
            found = due(text, now, panel.ticks(store, name))
        except Exception as e:  # noqa: BLE001  one note must not silence the others
            hookSafe.record(f"panel.{name}", e)
            continue
        for ident, what in found:
            features.call(brain, "notify", "tell", "remind", panelText.parse(text)["title"] or name, what, op=f"panel-{name}-{ident}")
