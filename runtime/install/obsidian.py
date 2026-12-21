"""Obsidian settings the brain needs, merged into <brain>/.obsidian/ by deploy.

Only these keys are set; every other Obsidian setting of the user stays. Nothing is written
when the brain has no .obsidian/ folder (Obsidian not used there).
"""

import json
from pathlib import Path

from core import fsUtil

FOLDER = ".obsidian"
SETTINGS = {
    "daily-notes.json": {"folder": "plans", "format": "[plan-]YYYY-MM-DD", "template": "templates/plans"},  # "today": plans/plan-<today>.md
    "templates.json": {"folder": "templates"},
    "app.json": {"useMarkdownLinks": False, "newLinkFormat": "shortest"},  # [[wikilinks]]
    "graph.json": {"search": "-path:memory -path:templates -path:private -path:trash"},  # hub files out of the graph
}
KEEP_USER = {"search"}  # set only while the user has no value of their own


def load(f: Path) -> dict | None:
    """Current settings, {} if missing, None if the file is not a JSON object (left alone)."""
    if not f.is_file():
        return {}
    try:
        data = json.loads(fsUtil.readText(f) or "{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def pending(brain: Path) -> dict[str, dict]:
    """Files whose brain keys are missing or different: name -> merged content."""
    folder = brain / FOLDER
    if not folder.is_dir():
        return {}
    out = {}
    for name, keys in SETTINGS.items():
        have = load(folder / name)
        if have is None:
            continue
        keys = {k: v for k, v in keys.items() if not (k in KEEP_USER and have.get(k))}
        if any(have.get(k) != v for k, v in keys.items()):
            out[name] = {**have, **keys}
    return out


def apply(brain: Path) -> list[str]:
    """Write the merged files; returns their names."""
    done = []
    for name, data in pending(brain).items():
        fsUtil.atomicWrite(brain / FOLDER / name, json.dumps(data, indent=2) + "\n", root=brain)
        done.append(name)
    return done
