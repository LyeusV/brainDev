"""`brain related` and `brain moc` (links/auto.py), and the pass after a session (links/auto.afterSession)."""

import sys
from pathlib import Path

from links import auto
from search import index
from search.cli import asSpelled


def related(brain: Path, notes: list[str], everything: bool, preview: bool, removeAll: bool, after: bool) -> int:
    if not index.available():
        print("error: this Python's SQLite has no FTS5; related links need it", file=sys.stderr)
        return 1
    if removeAll:
        done = auto.remove(brain, preview)
        print(f"would remove brain's link blocks from {len(done)} notes" if preview else f"removed brain's link blocks from {len(done)} notes")
        return 0
    if after:
        auto.afterSession(brain)
        return 0
    rels = None
    if notes and not everything:
        rels = []
        for n in notes:
            p = Path(n)
            p = p if p.is_absolute() else (Path.cwd() / p)
            try:
                rels.append(p.resolve().relative_to(brain.resolve()).as_posix())
            except ValueError:
                rels.append(n.replace("\\", "/").strip("/"))
    elif not everything:
        print("give notes, or --all")
        return 1
    if missing := [rel for rel in rels or [] if not (brain / rel).is_file()]:
        print(f"error: no note {', '.join(missing)}", file=sys.stderr)
        return 1
    report = auto.run(brain, rels, preview, contents=rels is None)
    print("\n".join(report) if report else "related: nothing to change")
    if preview and report:
        print("(preview: nothing written)")
    return 0


def moc(brain: Path, folder: str, preview: bool) -> int:
    if not index.available():
        print("error: this Python's SQLite has no FTS5", file=sys.stderr)
        return 1
    p = Path(folder)
    if p.is_absolute():
        try:
            folder = p.resolve().relative_to(brain.resolve()).as_posix()
        except ValueError:
            print("error: the folder is not in the brain", file=sys.stderr)
            return 1
    if folder := folder.replace("\\", "/").strip("/"):
        if (found := asSpelled(brain, folder)) is None:
            print(f"error: no folder {folder} in the brain", file=sys.stderr)
            return 1
        folder = found
    report = auto.moc(brain, folder, preview)
    print("\n".join(report) if report else "contents: already up to date")
    return 0
