"""Items of the plan that come again, in one note, plans/repeats.md; each is written into its day's plan once, when that day is there
(bring). Also what a plan item says about its notice (`remind:`). A repeat, as the page and agents write it:

  - monthly, 2027-01-31: Pay the rent ^ra1b2c3
    - remind: 7 days before
    - not on: 2027-02-28, 2027-04-30
    - checked: 2027-01-31
    a line of notes goes along

weekly, monthly or yearly, its first day, the text; ^...: its name (none: made up from the line). A day the month does not have is its last one.
checked: brain has dealt with the days up to this one, so an item can be ticked, changed or deleted in its plan and does not come back."""

import hashlib
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from core import fsUtil, lock, names
from tasks import planItems

REL = "plans/repeats.md"
LOCK = "plans"
EVERY = ("weekly", "monthly", "yearly")
START = ("# Repeats\n\nPlan items that come again; brain writes each into its day's plan when the day comes. A line: "
         "`- monthly, 2027-01-31: Pay the rent` (weekly, monthly or yearly), under it `  - remind: 7 days before` for a notice.\n\n")
HEAD = re.compile(r"^[-*]\s+(weekly|monthly|yearly),\s*(\d{4}-\d{2}-\d{2}):\s+(.*?)(?:\s+\^([A-Za-z0-9-]{3,20}))?\s*$")
UNDER = re.compile(r"^\s+[-*]\s+(remind|not on|checked):\s*(.*?)\s*$")
REMIND = re.compile(r"^\s*(?:[-*]\s+)?remind:\s*(\d{1,3})(?:\s+days?(?:\s+before)?)?\s*$", re.M)
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
KEY = re.compile(r"[A-Za-z0-9-]{3,20}")
MAX = 300
TRASHED = re.compile(r"^plans/repeats\.item\.md$")


def real(text: str) -> date | None:
    try:
        return date.fromisoformat(text) if DAY.fullmatch(text) else None
    except ValueError:
        return None


@dataclass
class Repeat:
    key: str
    every: str
    day: str
    text: str
    remind: int | None = None
    skip: set[str] = field(default_factory=set)
    checked: str = ""
    notes: list[str] = field(default_factory=list)  # as they stand there
    start: int = 0  # its lines in the note
    end: int = 0

    def lines(self) -> list[str]:
        return [f"- {self.every}, {self.day}: {self.text} ^{self.key}", *([f"  - {remindLine(self.remind)}"] if self.remind is not None else []),
                *([f"  - not on: {', '.join(sorted(self.skip))}"] if self.skip else []), *([f"  - checked: {self.checked}"] if self.checked else []), *self.notes]

    def data(self) -> dict:
        return {"key": self.key, "every": self.every, "day": self.day, "text": self.text, "remind": self.remind, "skip": sorted(self.skip),
                "checked": self.checked, "notes": "\n".join(planItems.shifted(self.notes))}


def remindLine(days: int) -> str:
    return f"remind: {days} day{'' if days == 1 else 's'} before"


def remindOf(notes: str) -> int | None:
    """What the lines under a plan item say: so many days before it; 0: on that day."""
    m = REMIND.search(notes)
    return min(int(m[1]), 366) if m else None


def parse(text: str) -> list[Repeat]:
    out, now, keys = [], None, set()
    code = planItems.fenced(text)
    for n, line in enumerate(text.split("\n")):
        if m := HEAD.match(line) if n not in code else None:
            now = None
            if not real(m[2]) or not m[3]:
                continue
            key = made = m[4] or "x" + hashlib.sha256(f"{m[1]} {m[2]} {m[3]}".encode()).hexdigest()[:7]
            while key in keys:  # two versions of one that sync kept
                key = f"{made[:16]}-{len(keys)}"
            keys.add(key)
            now = Repeat(key, m[1], m[2], m[3], start=n, end=n + 1)
            out.append(now)
        elif now and line.strip() and line[:1].isspace():
            now.end = n + 1
            u = UNDER.match(line)
            days = [d for d in DAY.findall(u[2]) if real(d)] if u else []
            if u and u[1] == "remind" and (found := remindOf(line)) is not None:
                now.remind = found
            elif u and u[1] == "not on":
                now.skip |= set(days)
            elif u and u[1] == "checked":
                now.checked = max([now.checked, *days])
            else:
                now.notes.append(line)
        elif line.strip():
            now = None
    return out


def monthDay(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, monthrange(year, month)[1]))


def days(r: Repeat, since: date, until: date) -> list[date]:
    """Its days from since to until, those it is not on left out (web/src/lib/repeats.ts says the same)."""
    first, out = real(r.day), []
    if r.every == "weekly":
        at = first + timedelta(days=7 * max(0, -(-(since - first).days // 7)))
        while at <= until:
            out.append(at)
            at += timedelta(days=7)
    else:
        step = 1 if r.every == "monthly" else 12
        n = max(0, ((since.year - first.year) * 12 + since.month - first.month) // step)
        while n * step + first.year * 12 + first.month - 1 < date.max.year * 12:
            months = first.year * 12 + first.month - 1 + n * step
            at = monthDay(months // 12, months % 12 + 1, first.day)
            if at > until:
                break
            if at >= max(since, first):
                out.append(at)
            n += 1
    return [d for d in out if f"{d}" not in r.skip]


# ---- the note ----
def read(brain: Path) -> list[Repeat]:
    raw = fsUtil.currentBytes(Path(brain) / REL)
    return parse(fsUtil.decode(raw).replace("\r\n", "\n")) if raw else []


def change(text: str, key: str, do) -> str:
    """text with do(repeat) -> repeat or None (it goes)."""
    lines = text.split("\n")
    r = next((r for r in parse(text) if r.key == key), None)
    if r:
        start, end, now = r.start, r.end, do(r)
        lines[start:end] = now.lines() if now else []
    return "\n".join(lines)


def add(text: str, r: Repeat) -> str:
    """At the end; the one with its name is there already: nothing."""
    text = text or START
    return text if any(x.key == r.key for x in parse(text)) else text.rstrip("\n") + ("\n" if parse(text) else "\n\n") + "\n".join(r.lines()) + "\n"


def due(r: Repeat, today: date) -> date | None:
    """The day that has to be written now: the last one up to today that was not dealt with. After weeks without a computer one late item
    stands there, not one for each week. One that nobody has seen yet begins today, whatever its first day is."""
    known = real(r.checked) or today - timedelta(days=1)
    return max(days(r, max(known + timedelta(days=1), today - timedelta(days=366)), today), default=None)


def bring(brain: Path, today: date | None = None, write=fsUtil.rewrite) -> list[str]:
    """Writes what is due into the plans, then notes it down here; the changed notes. Cut off in between: the item is there already then and
    is not written twice. Two computers at once: sync makes one item of two with the same text. write: like fsUtil.rewrite."""
    brain, today, out = Path(brain), today or date.today(), []
    if not any(due(r, today) or not r.checked for r in read(brain)):
        return out
    with lock.held(brain, LOCK):
        for r in read(brain):
            if not (at := due(r, today)):
                if not r.checked:
                    write(brain / REL, lambda old, r=r: change(old, r.key, lambda x: noted(x, f"{today - timedelta(days=1)}")), brain, START)
                    out.append(REL)
                continue
            rel = names.dayRel("plans", f"{at}")

            def put(old: str, r=r) -> str:
                return old if any(b.text == r.text for b in planItems.items(old)) else planItems.addItem(old, r.text, under=planItems.shifted(r.notes, "  "))
            write(brain / rel, put, brain, planStart(brain, f"{at}"))
            write(brain / REL, lambda old, r=r, at=at: change(old, r.key, lambda x: noted(x, f"{at}")), brain, START)
            out += [rel, REL]
    return out


def noted(r: Repeat, day: str) -> Repeat:
    r.checked, r.skip = max(r.checked, day), {d for d in r.skip if d > day}  # past ones tell nothing any more
    return r


def planStart(brain: Path, day: str) -> str:
    from web.store import Store  # noqa: PLC0415
    return Store(brain).fromTemplate("plans", day)


def combine(byItem, *texts: str) -> str:
    """Three versions of the note (what both sides had, ours, theirs) made one, each repeat by its name: so a text changed on the phone and
    a day brought on the computer both hold; deleted here and changed by the user there: it stays. byItem: puts the rest together
    (sync/merge.py)."""
    sides, bare = [{r.key: r for r in parse(x)} for x in texts], []
    said = lambda r: (r.every, r.day, r.text, r.remind, r.notes)  # noqa: E731  what brain notes down itself (checked, skip) is no change
    stays = {k for k, was in sides[0].items() for left in [[s[k] for s in sides[1:] if k in s]] if len(left) == 1 and said(left[0]) != said(was)}
    for n, text in enumerate(texts):
        for r in reversed(parse(text)):
            lines = text.split("\n")
            text = "\n".join([*lines[:r.start], *([f"- ^{r.key}"] if n or r.key not in stays else []), *lines[r.end:]])
        bare.append(text)

    def one(m) -> str:
        was, ours, theirs = (s.get(m[1]) for s in sides)
        if not ours or not theirs:
            return "\n".join((ours or theirs).lines()) if ours or theirs else m[0]
        now = {k: getattr(theirs if was and getattr(ours, k) == getattr(was, k) else ours, k) for k in ("every", "day", "text", "remind", "notes")}
        old = was.skip if was else set()
        return "\n".join(Repeat(ours.key, **now, checked=max(ours.checked, theirs.checked), skip=(ours.skip | theirs.skip) - (old - ours.skip) - (old - theirs.skip)).lines())
    return re.sub(r"^- \^([A-Za-z0-9-]+)$", one, byItem(*bare), flags=re.M)


def putBack(brain: Path, raw: str) -> str:
    """A deleted one again, out of the trash."""
    found = parse(raw.replace("\r\n", "\n"))
    if found:
        fsUtil.rewrite(Path(brain) / REL, lambda old: add(old, found[0]), brain, START)
    return REL
