"""Notices of the plan: an item with `remind: 7 days before` under it, and what comes again with one (tasks/repeats.py). A plan has no
clock: they are told in the morning, from HOUR on; a server that was away then tells them until END. Once each (push.tell, op)."""

import hashlib
from datetime import date, datetime, timedelta
from pathlib import Path

from core import fsUtil, hookSafe, names
from tasks import planItems, repeats

HOUR, END = 9, 12
AHEAD = 366


def items(text: str) -> list[planItems.Branch]:
    lines = text.split("\n")
    return [(b, repeats.remindOf("\n".join(lines[b.start + 1:b.start + 1 + planItems.noteCount(lines, b)]))) for b in planItems.items(text)]


def due(brain: Path, today: date) -> list[tuple[str, str]]:
    """[(day, text)] to be told today."""
    out, left = [], set()
    for path in (Path(brain) / "plans").glob("plan-*.md"):
        when = repeats.real(names.dayOf(path.name, "plans") or "")
        if not when or not 0 <= (when - today).days <= AHEAD:
            continue
        try:
            found = items(fsUtil.decode(fsUtil.currentBytes(path) or b"").replace("\r\n", "\n"))
        except OSError:
            continue
        left |= {b.text for b, _ in found if not b.done and when == today}
        out += [(f"{when}", b.text) for b, n in found if not b.done and n is not None and when - timedelta(days=n) == today]
    for r in repeats.read(brain):
        if r.remind is not None and repeats.days(r, at := today + timedelta(days=r.remind), at) \
                and (r.remind or r.checked < f"{today}" or r.text in left):  # it is in the plan of today by now: ticked or deleted there, it is dealt with
            out.append((f"{at}", r.text))
    return sorted(set(out))


def look(brain: Path, now: datetime | None = None) -> None:
    from notify import push  # noqa: PLC0415
    now = now or datetime.now()
    if not HOUR <= now.hour < END:
        return
    try:
        for when, text in due(brain, now.date()):
            push.tell(brain, "plan", text, when, op=f"plan-{hashlib.sha1(f'{when} {text}'.encode()).hexdigest()[:16]}-{now:%Y%m%d}", to="plans")
    except OSError as e:
        hookSafe.record("notify.plans", e)
