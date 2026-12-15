"""Usage: `brain doctor --tokenReport` as data (estimate per feature + real use from Claude session logs)."""

from doctor import tokenReport

NAME = "usage"
MAX_DAYS = 365


def data(store, query: dict) -> dict:
    try:
        days = min(MAX_DAYS, max(1, int(query.get("days") or tokenReport.DAYS)))
    except ValueError:
        days = tokenReport.DAYS
    report = tokenReport.static(store.brain, store.now())
    report["real"] = tokenReport.real(store.brain, days, store.today())
    report["real"].pop("logDir", None)  # a local path; the page needs only the numbers
    report["charsPerToken"] = tokenReport.CHARS_PER_TOKEN
    return report


ACTIONS = {}
