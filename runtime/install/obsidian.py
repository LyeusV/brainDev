"""Obsidian settings the brain needs, merged into <brain>/.obsidian/ by deploy.

Only these keys are set; every other Obsidian setting of the user stays. Nothing is written
when the brain has no .obsidian/ folder (Obsidian not used there).
"""

import json
from pathlib import Path

from core import fsUtil, jsonEdit

FOLDER = ".obsidian"
SETTINGS = {
    "daily-notes.json": {"folder": "plans", "format": "[plan-]YYYY-MM-DD", "template": "templates/plans"},  # "today": plans/plan-<today>.md
    "templates.json": {"folder": "templates"},
    "app.json": {"useMarkdownLinks": False, "newLinkFormat": "shortest"},  # [[wikilinks]]
    "graph.json": {"search": "-path:memory -path:templates -path:private -path:trash"},  # hub files out of the graph
}
KEEP_USER = {"search"}  # set only while the user has no value of their own


def load(f: Path) -> tuple[dict | None, str]:
    """(settings, text) of a file; {} if missing, None if it is not a JSON object (left alone)."""
    if not f.is_file():
        return {}, ""
    try:
        text = f.read_bytes().decode("utf-8-sig")
        data = json.loads(text or "{}")
    except (ValueError, RecursionError):  # also not UTF-8
        return None, ""
    return data if isinstance(data, dict) else None, text


def pending(brain: Path) -> dict[str, bytes]:
    """Files whose brain keys are missing or different: path in the brain -> new content; the user's settings stay as
    written. Nothing when the folder is a link to settings outside the brain."""
    folder = brain / FOLDER
    if not folder.is_dir() or not fsUtil.inside(folder, brain):
        return {}
    out = {}
    for name, keys in SETTINGS.items():
        have, text = load(folder / name)
        if have is None:
            continue
        keys = {k: v for k, v in keys.items() if not (k in KEEP_USER and have.get(k))}
        if any(have.get(k) != v for k, v in keys.items()):
            out[f"{FOLDER}/{name}"] = jsonEdit.patch(text, {**have, **keys}).encode()
    return out


def apply(brain: Path) -> list[str]:
    """Write the merged files; returns their names."""
    files = pending(brain)
    for rel, content in files.items():
        fsUtil.atomicWrite(brain / rel, content, root=brain)
    return [rel.split("/")[1] for rel in files]
