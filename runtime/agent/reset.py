"""An agent whose limit was used up in the middle of the work goes on by itself when it begins anew: one switch for the brain, off at first
(settings.json "goOnAtReset"). The connector puts a message into the line that waits for that time (connector.py goesOn)."""

import re

from core import settings
from web.panels.base import PanelError

KEY = "goOnAtReset"
SAY = "Your limit was used up in the middle of the work and has begun anew. Go on where you stopped."
AFTER, FARTHEST = 60, 9 * 86400  # seconds after the reset; no limit begins anew later than that


def isOn(brain) -> bool:
    return settings.read(brain).get(KEY) is True


def change(st, body: dict) -> dict:
    """{on}"""
    if not isinstance(body.get("on"), bool):
        raise PanelError(400, "badInput")
    try:
        settings.put(st.brain, KEY, True if body["on"] else None)
    except settings.SettingsError:
        raise PanelError(409, "badSettings") from None
    return {"goOn": isOn(st.brain)}


def seconds(text: str) -> int:
    """"Resets in 2h51m52s": that long; 0: it does not say."""
    m = re.search(r"(?i)resets? in\s+((?:\d+\s*[dhms]\s*)+)", text)
    return sum(int(n) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[u.lower()] for n, u in re.findall(r"(\d+)\s*([dhms])", m[1], re.I)) if m else 0
