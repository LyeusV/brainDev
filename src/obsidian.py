"""Obsidian settings the brain needs, merged into <brain>/.obsidian/ by deploy.

Only these keys are set; every other Obsidian setting of the user stays. Nothing is written
when the brain has no .obsidian/ folder (Obsidian not used there).
"""

import json
from pathlib import Path

FOLDER = ".obsidian"
SETTINGS = {
    "daily-notes.json": {"folder": "daily", "format": "YYYY-MM-DD", "template": "templates/daily"},
    "templates.json": {"folder": "templates"},
    "app.json": {"useMarkdownLinks": False, "newLinkFormat": "shortest"},  # [[wikilinks]]
}


def load(f: Path) -> dict | None:
    """Current settings, {} if missing, None if the file is not a JSON object (left alone)."""
    if not f.is_file():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8") or "{}")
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
        if have is not None and any(have.get(k) != v for k, v in keys.items()):
            out[name] = {**have, **keys}
    return out


def apply(brain: Path) -> list[str]:
    """Write the merged files; returns their names."""
    done = []
    for name, data in pending(brain).items():
        (brain / FOLDER / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        done.append(name)
    return done
