"""Overview: version, brain name, doctor summary, today's plan, newest session cards, inbox count."""

from core import paths
from doctor import doctor
from install import update
from web.panels import review, sessions, tasks

NAME = "overview"
SHOW = 5
CARDS = 3


def version(store) -> str:
    v = update.installed(store.brain).get("version", "")
    if not v and (paths.ROOT / "VERSION").is_file():  # run from brainDev
        v = (paths.ROOT / "VERSION").read_text(encoding="utf-8").strip()
    return v


def data(store, query: dict) -> dict:
    items = sorted(doctor.collect(store.brain), key=lambda i: doctor.ORDER.index(i["level"]))
    counts = {lv: sum(1 for i in items if i["level"] == lv) for lv in doctor.ORDER}
    need = [i for i in items if i["level"] in doctor.NEED]
    remind = [i for i in items if i["level"] == "remind"]
    plan = tasks.data(store, {})["days"][0]
    return {"version": version(store), "brain": store.brain.name,
            "doctor": {"needYou": len(need), "counts": counts, "items": need[:SHOW] + remind,
                       "more": max(0, len(need) - SHOW)},
            "today": plan, "cards": sessions.live(store)[:CARDS], "inbox": len(review.inbox(store))}


ACTIONS = {}
