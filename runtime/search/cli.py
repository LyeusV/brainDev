"""`brain search <words>`: ranked search of the brain's notes (search/index.py) for the user and agents.

private/ is left out unless --private (agents never read private/). Output: one line per hit (path, score), the
snippet under it (marked when it came from outside, as in recall); --json for scripts. Phrases in double quotes stay together; with no note holding every word,
notes with any of them are shown.
"""

import json
import sys
from pathlib import Path

from safety.textClean import neutralize
from search import index


def run(brain: Path, query: str, limit: int, private: bool, asJson: bool, folder: str | None = None) -> int:
    if not index.available():
        print("error: this Python's SQLite has no FTS5; search needs it", file=sys.stderr)
        return 1
    tops = []
    for name in (folder or "").split(","):
        if name := name.strip().replace("\\", "/").strip("/"):
            if (found := asSpelled(brain, name)) is None:
                print(f"error: no folder {name} in the brain", file=sys.stderr)
                return 1
            tops.append(found)
    from context import recall  # noqa: PLC0415
    hits = [{**h, "snippet": neutralize(h["snippet"]), "outside": recall.fromOutside(brain, h["path"])}
            for h in index.search(brain, query, limit, private=private, tops=tops)]
    if asJson:
        print(json.dumps({"q": query, "results": hits}, ensure_ascii=False))
        return 0
    if not hits:
        print("no notes found")
        return 0
    for h in hits:
        print(f"{h['path']}  ({h['score']})" + (f"  {recall.OUTSIDE}" if h["outside"] else ""))
        if h["snippet"]:
            print("  " + h["snippet"][:240])
    return 0


def asSpelled(brain: Path, folder: str) -> str | None:
    """The folder's path in its own letters (Projects/Shop -> projects/shop), or None when there is none."""
    at = Path(brain)
    for part in folder.split("/"):
        names = [d.name for d in at.iterdir() if d.is_dir()]
        name = part if part in names else next((n for n in names if n.casefold() == part.casefold()), None)
        if name is None:
            return None
        at /= name
    return at.relative_to(brain).as_posix()


def reindex(brain: Path) -> int:
    if not index.available():
        return 1
    result = index.using(brain, lambda ix: ix.counts)
    print(f"index: {result['notes']} notes ({result['added']} added, {result['changed']} changed, "
          f"{result['removed']} removed)")
    return 0


def recallCommand(action: str) -> int:
    from context import recall
    if action in ("on", "off"):
        recall.setEnabled(action == "on")
    state = "on" if recall.enabled() else "off"
    print(f"recall: {state} (each message may get up to {recall.MAX_NOTES} fitting notes; this machine)")
    if not index.available():
        print("note: this Python's SQLite has no FTS5, so recall finds nothing")
    return 0
