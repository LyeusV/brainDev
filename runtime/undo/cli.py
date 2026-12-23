"""`brain undo`: list sessions, preview one session's changes, undo them (undo/journal.py)."""

import difflib
import sqlite3
from datetime import datetime
from pathlib import Path

from core import fsUtil
from undo import journal
from undo.store import Store

SHOWN = 60  # files listed (an agent pays for every line)
LINES = 5000  # a longer text is not compared (difflib would take minutes)
WORDS = {"restore": "put back  ", "trash": "to trash/ ", "recreate": "bring back", "move": "move back ", "skip": "leave     "}
SANDBOX = ("Nothing was changed. In a sandbox (Codex) it can never be written: run this command outside the sandbox, or let the user "
           "run it in a terminal")
HINT = {"restore": "changed", "trash": "new", "recreate": "it was deleted", "move": "", "skip": ""}


def texts(brain: Path, st: Store, it: dict) -> tuple[list[str], list[str]] | None:
    """The file's lines before the session and now; None: no text, or too long to compare."""
    try:
        path = Path(fsUtil.longPath(brain / it["rel"]))
        now = path.read_bytes() if path.is_file() else b""
    except OSError:
        now = b""
    both = st.content(it["old"]) or b"", now
    if any(b"\0" in data or data.count(b"\n") > LINES for data in both):
        return None
    return tuple(fsUtil.decode(data).splitlines() for data in both)


def counted(old: list[str], now: list[str]) -> str:
    """+added -removed lines of the session."""
    lines = [x[0] for x in difflib.unified_diff(old, now, lineterm="", n=0) if not x.startswith(("+++", "---"))]
    return f"+{lines.count('+')} -{lines.count('-')} lines"


def told(line: str, items: list[dict]) -> str:
    """line without the names of files in private/ (an agent may read it)."""
    for rel in sorted({r for i in items for r in (i["rel"], i.get("to")) if r and fsUtil.isPrivate(r)}, key=len, reverse=True):
        line = line.replace(rel, fsUtil.inWords(rel))
    return line


def describe(brain: Path, st: Store, it: dict, diff: bool) -> list[str]:
    both = texts(brain, st, it) if it["action"] in ("restore", "recreate") else None
    if it["action"] == "move":
        line = f"  {WORDS['move']}  {it['rel']} -> {it['to']}"
    else:
        line = f"  {WORDS[it['action']]}  {it['rel']}"
    notes = [HINT[it["action"]] + (f" {counted(*both)}" if both and it["action"] == "restore" else ""), it["why"]]
    if line_ := ", ".join(n for n in notes if n):
        line += f"  ({line_})"
    if it.get("conflict") and it["action"] != "skip":
        line += f"\n                not without --force: {it['conflict']}"
    out = [line]
    if diff and both and not it.get("hidden"):
        old, now = both
        out += ["     " + x for x in list(difflib.unified_diff(now, old, "now", "after undo", lineterm="", n=1))[:60]]
    return out


def show(brain: Path, s: dict, items: list[dict], diff: bool) -> list[dict]:
    """Print the preview; returns the items undo would touch."""
    secret = sum(1 for i in items if i.get("secret"))
    same = [i for i in items if i["action"] == "skip" and i["now"] == i["old"] and not i.get("secret")]
    rest = [i for i in items if i not in same and not i.get("secret")]
    print(f"session {s['id']}" + (f" (the undo of {s['about']})" if s["about"] else "") + ": undo would")
    with Store(brain, wait=10) as st:
        for it in rest[:SHOWN]:
            print(told("\n".join(describe(brain, st, it, diff)), items))
    if len(rest) > SHOWN:
        print(f"  ... and {len(rest) - SHOWN} more files")
    if same:
        print(f"  {len(same)} files are as they were before the session")
    if secret:
        print(f"  {secret} files in private/ changed in that time too: not kept, not shown, not touched")
    if not all(i["exact"] for i in rest):
        print("note: what you changed by hand " + ("between its answers" if s["agent"] == "antigravity" else "while it worked")
              + " is in this list too")
    return [i for i in rest if i["action"] != "skip"]


def run(brain: Path, ident: str | None, doIt: bool, force: bool, listAll: bool, diff: bool) -> int:
    try:
        return undo(Path(brain).resolve(), ident, doIt, force, listAll, diff)
    except sqlite3.OperationalError as e:
        print(f"error: the undo record is in use or cannot be written ({e}); try again in a moment. {SANDBOX}")
        return 1
    except PermissionError as e:
        print(f"error: the undo record cannot be written ({e.filename}). {SANDBOX}")
        return 1


def undo(brain: Path, ident: str | None, doIt: bool, force: bool, listAll: bool, diff: bool) -> int:
    if listAll:
        found = [s for s in journal.sessions(brain) if s["files"]]
        if not found:
            print("no changes recorded yet (recording starts with the next message to an agent)")
        for s in found[:15]:
            about = f", the undo of {s['about']}" if s["about"] else ""
            print(f"{s['id']}  {len(s['files'])} files, last {datetime.fromtimestamp(s['last'][1]):%Y-%m-%d %H:%M}{about}")
        return 0
    s = journal.find(brain, ident)
    if not s:
        print("no such session (brain undo --list)" if ident else "no session changed anything yet")
        return 1
    items = journal.plan(brain, s)
    todo = show(brain, s, items, diff)
    if not todo:
        print("nothing to undo")
        return 0
    free = [i for i in todo if force or not i.get("conflict")]
    if not doIt:
        extra = f"; {len(todo) - len(free)} more with --force" if len(free) < len(todo) else ""
        print(f"preview only: {len(free)} files{extra}. To undo: brain undo {s['id']} --apply")
        return 0
    lines = [told(x, items) for x in journal.apply(brain, s, todo, force)]
    more = set([x for x in lines[:-1] if not x.startswith(("failed ", "skipped "))][SHOWN:])
    print("\n".join(x for x in lines if x not in more))
    if more:
        print(f"... and {len(more)} more files undone")
    return 1 if any(line.startswith("failed ") for line in lines) else 0
