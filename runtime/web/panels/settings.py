"""Settings: the brain's title (settings.json, the same as `brain title`) and what goes on and off (core/parts.py). Theme and language stay in
the browser."""

from core import features, parts, settings
from web.panels.base import PanelError

NAME = "settings"


def data(store, query: dict) -> dict:
    return {"title": settings.title(store.brain), "titleSet": settings.titleSet(store.brain),
            "defaultTitle": settings.DEFAULT_TITLE, "maxTitle": settings.MAX_TITLE, "parts": parts.list_(store.brain, not store.server)}


def setTitle(store, body: dict) -> dict:
    try:
        settings.setTitle(store.brain, body.get("title", ""))
    except settings.SettingsError:
        raise PanelError(400, "badTitle") from None
    return data(store, {})


def switch(store, body: dict) -> dict:
    """Only what belongs to the whole brain. Which computer takes work is chosen on that computer, never from here."""
    name, want = body.get("name"), body.get("on")
    if name not in features.NAMES or not isinstance(want, bool) or not features.there(name) or parts.scope(name) != "brain":
        raise PanelError(400, "badInput")
    try:
        features.switch(store.brain, name, want)
    except settings.SettingsError:
        raise PanelError(409, "badSettings") from None
    return data(store, {})


ACTIONS = {"title": setTitle, "part": switch}
