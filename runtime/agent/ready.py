"""Ready messages: what the user writes to agents again and again, sent with one touch. In the brain's settings.json ("readyMessages"), so every
device has the same ones."""

from core import settings
from safety import textClean
from web.panels.base import PanelError

KEY, MOST, LONG = "readyMessages", 30, 4000


def all_(brain) -> list[str]:
    found = settings.read(brain).get(KEY)
    return [x[:LONG] for x in found if isinstance(x, str) and x.strip()][:MOST] if isinstance(found, list) else []


def change(st, body: dict) -> dict:
    """{add} or {remove}: the text itself."""
    add, remove, now = body.get("add"), body.get("remove"), all_(st.brain)
    if isinstance(add, str) and add.strip():
        text = textClean.clean(add).strip()
        if len(text) > LONG:
            raise PanelError(400, "tooLong")
        if text not in now and len(now) >= MOST:
            raise PanelError(400, "tooMany")
        new = [*now, text] if text not in now else now
    elif isinstance(remove, str):
        new = [x for x in now if x != remove]
    else:
        raise PanelError(400, "badInput")
    if new != now:
        try:
            settings.put(st.brain, KEY, new or None)
        except settings.SettingsError:
            raise PanelError(409, "badSettings") from None
    return {"ready": new}
