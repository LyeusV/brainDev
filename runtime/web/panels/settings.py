"""Settings: the brain's title (settings.json, the same as `brain title`). Theme and language stay in the browser."""

from core import settings
from web.panels.base import PanelError

NAME = "settings"


def data(store, query: dict) -> dict:
    return {"title": settings.title(store.brain), "titleSet": settings.titleSet(store.brain),
            "defaultTitle": settings.DEFAULT_TITLE, "maxTitle": settings.MAX_TITLE}


def setTitle(store, body: dict) -> dict:
    try:
        settings.setTitle(store.brain, body.get("title", ""))
    except settings.SettingsError:
        raise PanelError(400, "badTitle") from None
    return data(store, {})


ACTIONS = {"title": setTitle}
