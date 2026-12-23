"""Overview: version, brain name, today's plan, newest session cards, inbox count; with ?health the doctor's summary
(it reads every note: the page asks for it apart and does not wait; health=now: the user pressed Refresh, and the doctor
also looks at things outside the brain)."""

from core import paths
from doctor import doctor
from install import update
from web.panels import plans, review, sessions

NAME = "overview"
SHOW = 5
CARDS = 3


def version(store) -> str:
    v = update.installed(store.brain).get("version", "")
    if not v and (paths.ROOT / "VERSION").is_file():  # run from brainDev
        v = (paths.ROOT / "VERSION").read_text(encoding="utf-8").strip()
    return v


def health(store) -> dict:
    items = sorted(doctor.collect(store.brain), key=lambda i: doctor.ORDER.index(i["level"]))
    counts = {lv: sum(1 for i in items if i["level"] == lv) for lv in doctor.ORDER}
    need = [i for i in items if i["level"] in doctor.NEED]
    remind = [i for i in items if i["level"] == "remind"]
    return {"needYou": len(need), "counts": counts, "items": need[:SHOW] + remind, "more": max(0, len(need) - SHOW)}


def data(store, query: dict) -> dict:
    if query.get("health"):
        return store.checked("health", lambda: health(store), query["health"] == "now")
    return {"version": version(store), "brain": store.brain.name, "today": plans.data(store, {})["days"][0],
            "cards": sessions.live(store)[:CARDS], "inbox": len(review.inbox(store))}


ACTIONS = {}
