"""The brain's own settings: <brain>/settings.json, a JSON object. It is the user's file: synced with the brain, never
written by deploy. Keys: "features" (core/features.py), "notify" (notify/) and "title", the brain's name on the web page, the
lock page, the app manifest and the capture window (`brain title`). No title: DEFAULT_TITLE, and session start asks the agent to ask the user once."""

import json
import re
from pathlib import Path

from core import fsUtil

FILE = "settings.json"
DEFAULT_TITLE = "Brain"
MAX_TITLE = 60


class SettingsError(Exception):
    pass


def read(brain: Path) -> dict:
    try:
        data = json.loads(fsUtil.readText(Path(brain) / FILE))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def cleanTitle(text) -> str:
    """One line, spaces collapsed, at most MAX_TITLE characters; '' when nothing is left."""
    if not isinstance(text, str):
        raise SettingsError("title must be text")
    text = re.sub(r"\s+", " ", "".join(c for c in text if c.isprintable() or c.isspace())).strip()
    if len(text) > MAX_TITLE:
        raise SettingsError(f"title is longer than {MAX_TITLE} characters")
    return text


def titleSet(brain: Path) -> bool:
    value = read(brain).get("title")
    return isinstance(value, str) and bool(value.strip())


def title(brain: Path) -> str:
    value = read(brain).get("title")
    try:
        return cleanTitle(value) or DEFAULT_TITLE
    except SettingsError:
        return DEFAULT_TITLE if not isinstance(value, str) else value.strip()[:MAX_TITLE] or DEFAULT_TITLE


def setTitle(brain: Path, text: str) -> str:
    """Write the title (other keys stay); '' sets DEFAULT_TITLE, so the question is not asked again."""
    value = cleanTitle(text) or DEFAULT_TITLE
    put(brain, "title", value)
    return value


def put(brain: Path, key: str, value) -> None:
    """Write one key, the others stay; None takes it out."""
    path = Path(brain) / FILE
    data = read(brain)
    if path.is_file() and not data and fsUtil.readText(path).strip() not in ("", "{}"):
        raise SettingsError(f"{FILE} is not a JSON object; fix or move it first")
    data = {**data, key: value}
    if value is None:
        del data[key]
    fsUtil.atomicWrite(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n", root=Path(brain))
