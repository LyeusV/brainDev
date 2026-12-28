"""Where agents may work when the phone asks: this brain, its linked projects, and what the user added on this computer."""

import os
from pathlib import Path

from agent import journal
from clients import link


def added(brain: Path) -> list[str]:
    return [x for x in journal.load(journal.home(brain) / "folders.json", []) if isinstance(x, str)]


def all(brain: Path) -> list[dict]:
    """[{path, name}], the brain first; only those that are there."""
    out, seen = [], set()
    linked = list(link.linksOf(brain))
    for path in (str(Path(brain)), *sorted(linked, key=str.lower), *added(brain)):
        key = os.path.normcase(os.path.realpath(path))
        if key not in seen and os.path.isdir(path):
            seen.add(key)
            out.append({"path": path, "name": Path(path).name})
    return out


def allowed(brain: Path, path) -> bool:
    return isinstance(path, str) and any(f["path"] == path for f in all(brain))


def change(brain: Path, action: str, path: str) -> int:
    where = os.path.abspath(os.path.expanduser(path))
    now = added(brain)
    if action == "add":
        if not os.path.isdir(where):
            print(f"error: no such folder: {where}")
            return 1
        if where not in now:
            now.append(where)
    else:
        if where not in now:
            print(f"error: not in the list: {where} (the brain and linked projects are always there)")
            return 1
        now.remove(where)
    journal.save(journal.home(brain) / "folders.json", now)
    print("\n".join(f["path"] for f in all(brain)))
    return 0
