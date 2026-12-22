"""`brain undo`: list sessions, preview one session's changes, undo them (undo/journal.py)."""

import difflib
from pathlib import Path

from core import fsUtil
from undo import journal

SYMBOL = {"restore": "~", "trash": "-", "recreate": "+", "skip": " "}


def oldLines(brain: Path, s: dict, it: dict) -> list[str]:
    """The file's text before the session: from the snapshot (Codex, Antigravity) or the kept copy."""
    if it.get("blob"):
        return journal.git(brain, "cat-file", "blob", it["blob"]).stdout.splitlines()
    if it.get("copy"):
        return (s["folder"] / "copies" / it["copy"]).read_text(encoding="utf-8", errors="replace").splitlines()
    return []


def stat(brain: Path, s: dict, it: dict) -> str:
    """+added -removed lines between the old and the current text."""
    try:
        path = brain / it["rel"]
        now = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []
        old = oldLines(brain, s, it)
    except OSError:
        return ""
    plus = minus = 0
    for line in difflib.unified_diff(old, now, lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            plus += 1
        elif line.startswith("-") and not line.startswith("---"):
            minus += 1
    return f"+{plus} -{minus}"


def run(brain: Path, ident: str | None, doIt: bool, force: bool, listAll: bool, diff: bool) -> int:
    if listAll:
        found = journal.sessions(brain)
        if not found:
            print("no sessions recorded yet (Claude: every write; Codex/Antigravity: a snapshot when the brain is a git repo)")
        for s in found[:15]:
            what = f"snapshot {s['tree'][:8]}" if s.get("tree") else f"{len(s.get('files') or {})} files"
            print(f"{s['id']}  {what}")
        return 0
    s = journal.find(brain, ident)
    if not s:
        print("no such session (brain undo --list)" if ident else "no session recorded yet")
        return 1
    items = journal.plan(brain, s)
    todo = [i for i in items if i["action"] != "skip"]
    print(f"session {s['id']}" + (" (snapshot: changes of other sessions in that time are mixed in)" if s.get("tree") else ""))
    for it in items:
        extra = f"  [{it['why']}]" if it["why"] else ""
        if it.get("conflict"):
            extra += f"  [changed later by {it['conflict']}]"
        print(f" {SYMBOL[it['action']]} {it['rel']}  {it['action']} {stat(brain, s, it) if it['action'] != 'skip' else ''}{extra}")
        if diff and fsUtil.isPrivate(it["rel"]):
            print("     (private: its text is not shown)")
        elif diff and it["action"] in ("restore", "recreate") and (brain / it["rel"]).is_file():
            old = oldLines(brain, s, it)
            now = (brain / it["rel"]).read_text(encoding="utf-8", errors="replace").splitlines()
            for line in list(difflib.unified_diff(now, old, "now", "after undo", lineterm="", n=1))[:60]:
                print("     " + line)
    if not todo:
        print("nothing to undo")
        return 0
    if not doIt:
        print(f"preview only: {len(todo)} files. To undo: brain undo {s['id']} --apply")
        return 0
    for line in journal.apply(brain, s, todo, force):
        print(line)
    print("done; the session's versions are in trash/ (brain restore)")
    return 0
