"""`brain status`: the day at a glance in the terminal, only numbers, nothing is changed. Each part comes from the place that
knows it (doctor, web/panels/plans.py, tasks, context, sync); a part that fails says so and the others still show."""

from datetime import date, datetime
from pathlib import Path


def version(brain: Path) -> str:
    from install import update  # noqa: PLC0415
    have, new = update.installed(brain).get("version", "?"), update.loadState().get("newest") or ""
    return f"{have}" + (f" (new version {new}: brain update)" if update.parse(new) > update.parse(have) else "") + f"  {brain}"


def health(brain: Path) -> str:
    from doctor import doctor  # noqa: PLC0415
    text = doctor.headline(doctor.collect(brain))
    return text + ("" if text == "All fine" else " (brain doctor)")


def plan(brain: Path) -> str:
    from web.panels import plans  # noqa: PLC0415
    from web.store import Store  # noqa: PLC0415
    found = plans.data(Store(brain), {})
    days = found["days"]
    late = sum(d["open"] for d in days if not d["today"] and not d["later"]) + sum(len(d["items"]) for d in found["older"])
    held = [d["day"] for d in days if d.get("busy")]
    return f"{days[0]['open']} open of {len(days[0]['items'])} today" + (f", {late} late" if late else "") \
        + (f"; could not be read (open in another program?): {', '.join(held)}" if held else "")


def openTasks(brain: Path) -> str:
    from tasks import tasks  # noqa: PLC0415
    found = [t for t in tasks.all(brain) if t["status"] in tasks.OPEN]
    due = [tasks.due(t) for t in found]
    return f"{len(found)} open" + "".join(f", {due.count(k)} {name}" for k, name in (("today", "due today"), ("late", "late")) if k in due)


def inbox(brain: Path) -> str:
    from context import build  # noqa: PLC0415
    return build.inboxLine(brain, date.today()).removeprefix("inbox: ").removesuffix(" (process only when asked)") or "empty"


def syncing(brain: Path) -> str:
    from sync import sync  # noqa: PLC0415
    s = sync.status(brain)
    problems = [w["text"].removeprefix("brain sync: ") for w in s["warnings"]]
    if s["conflicts"]:
        problems.append(f"{len(s['conflicts'])} conflict copies")
    if not s["enabled"]:
        return "; ".join(["off", *problems])
    last = f"{datetime.fromtimestamp(s['lastSync']):%Y-%m-%d %H:%M}" if s["lastSync"] else "never"
    return "; ".join([f"on ({s['mode']}), last good {last}", *problems])


PARTS = (("version", version), ("health", health), ("plan", plan), ("tasks", openTasks), ("inbox", inbox), ("sync", syncing))


def lines(brain: Path) -> list[str]:
    out = []
    for name, part in PARTS:
        try:
            text = part(brain)
        except Exception as e:  # one broken part never hides the others
            text = f"could not be read ({type(e).__name__})"
        out.append(f"{name:8} {text}")
    return out
