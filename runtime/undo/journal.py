"""Session undo: see what one agent session changed in the brain and put it back (`brain undo`).

How each client is recorded:
  - Claude (PreToolUse, before every Write/Edit/MultiEdit and shell write into the brain): the file's content before
    the session first touched it is copied once per session and file (or "did not exist"). Exact per session, also
    with parallel sessions. Shell writes count only when the command text shows the target (secretScan.writeTargets);
    a script that writes elsewhere is not seen.
  - Codex, Antigravity (no PreToolUse): at session start, if the brain is a git repository, a snapshot of the whole
    brain (a git tree object in the brain's own .git, no commit, no branch; never pushed) is taken in the background.
    Undo then compares that snapshot with now, so changes of other sessions in the same time are mixed in (shown).
Where (K6, disposable): <data>/undo/<brain key>/<YYYY-MM-DD-HHmm>-<agent>-<session8>/ with journal.json and copies/.
  - The web page (0.12.0): every write of a day is one session `web-<YYYYMMDD>` (WRITER, set by web/serve.py).
Kept: the newest KEEP sessions and none older than KEEP_DAYS.
Undo never deletes: a file the session created goes to trash/, a file it changed has its current text copied to
trash/ first and then gets the old text back. A file another session changed after this one (seen in its journal) is
skipped unless --force. System folders (.brain, .git, .claude, .codex, .agents, .obsidian) and trash/ are never touched.
"""

import json
import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from core import fsUtil, lock, paths

KEEP = 30
KEEP_DAYS = 14
MAX_COPY = 5_000_000  # a bigger file is not copied (noted as "too big")
SYSTEM = frozenset({".brain", ".git", ".claude", ".codex", ".agents", ".obsidian", "trash"})
WRITER = ""  # a process that writes for the user, not an agent (the web server: "web")


def brainKey(brain: Path) -> str:
    from search.index import brainKey as key  # noqa: PLC0415  (one definition)
    return key(brain)


def root(brain: Path) -> Path:
    return paths.DATA_DIR / "undo" / brainKey(brain)


def relIn(brain: Path, path: str, cwd=None) -> str | None:
    """rel of path inside the brain (not a system folder), or None."""
    try:
        p = Path(path)
        if not p.is_absolute():
            if not isinstance(cwd, str) or not cwd:
                return None
            p = Path(cwd) / p
        p = Path(os.path.abspath(p))
        rel = p.relative_to(brain)
    except (ValueError, OSError):
        try:
            rel = Path(os.path.realpath(p)).relative_to(os.path.realpath(brain))
        except (ValueError, OSError, UnboundLocalError):
            return None
    parts = rel.parts
    if not parts or parts[0] in SYSTEM:
        return None
    return rel.as_posix()


def sessionDir(brain: Path, agent: str, session8: str) -> Path:
    """This session's folder (found by its name end, else a new one stamped now)."""
    base = root(brain)
    end = f"-{agent}-{session8}"
    if base.is_dir():
        for d in sorted(base.iterdir(), reverse=True):
            if d.name.endswith(end):
                return d
    return base / f"{datetime.now():%Y-%m-%d-%H%M}{end}"


def readJournal(folder: Path) -> dict:
    try:
        data = json.loads(fsUtil.readText(folder / "journal.json"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def saveJournal(folder: Path, data: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(folder / "journal.json", json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def note(brain: Path, agent: str, session8: str, rels: list[str], new: bool = False) -> None:
    """Before a write: keep each file's first-seen state for this session. Locked: an agent edits several files at once,
    each edit is its own process, and all write the same journal. new: files just made (names.claim), still empty."""
    if rels:
        with lock.held(brain, "undo", wait=10):
            noteLocked(brain, agent, session8, rels, new)


def noteLocked(brain: Path, agent: str, session8: str, rels: list[str], new: bool = False) -> None:
    folder = sessionDir(brain, agent, session8)
    data = readJournal(folder) or {"agent": agent, "session": session8, "started": time.time(), "files": {}}
    files = data.setdefault("files", {})
    changed = False
    for rel in rels:
        entry = files.get(rel)
        if entry:
            entry["last"] = time.time()
            changed = True
            continue
        src = brain / rel
        entry = {"first": time.time(), "last": time.time()}
        if new:
            entry["state"] = "new"
        elif fsUtil.isPrivate(rel) and src.exists():
            entry["state"] = "private"  # no copy of private/ outside the brain: an agent could read it there
        elif src.is_file():
            size = src.stat().st_size
            if size > MAX_COPY:
                entry["state"] = "tooBig"
            else:
                copy = folder / "copies" / f"{len(files):04d}"
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, copy)
                entry.update(state="changed", copy=copy.name)
        elif src.exists():
            entry["state"] = "folder"
        else:
            entry["state"] = "new"
        files[rel] = entry
        changed = True
    if changed:
        data["last"] = time.time()
        saveJournal(folder, data)
        prune(brain)


def fromEnvironment(brain: Path, rels: list[str], new: bool = False) -> None:
    """brain's own write commands run by an agent through its shell (brain task ...): the shell hides the target
    from PreToolUse, so the command records it. Claude only: CLAUDE_CODE_SESSION_ID in the environment.
    The web server sets WRITER = "web": its writes are one session per day (`brain undo <YYYYMMDD>`)."""
    if WRITER:
        note(brain, WRITER, f"{datetime.now():%Y%m%d}", rels, new)
        return
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    clean = "".join(c for c in sid if c.isascii() and (c.isalnum() or c in "-_"))
    if clean:
        note(brain, "claude", clean[:8], rels, new)


def prune(brain: Path) -> None:
    base = root(brain)
    try:
        dirs = sorted((d for d in base.iterdir() if d.is_dir()), key=lambda d: d.name, reverse=True)
    except OSError:
        return
    cutoff = time.time() - KEEP_DAYS * 86400
    for i, d in enumerate(dirs):
        if i >= KEEP or d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)


def preToolUse(data: dict, brain: Path) -> None:
    """Claude PreToolUse: record the files this call may write."""
    from memory import cardReminder  # noqa: PLC0415
    from safety import secretScan  # noqa: PLC0415
    tool = data.get("tool_name")
    toolInput = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    cwd = data.get("cwd")
    rels: list[str] = []
    if tool in secretScan.EDIT_TOOLS and isinstance(toolInput.get("file_path"), str):
        rel = relIn(brain, toolInput["file_path"], cwd)
        rels = [rel] if rel else []
    elif tool in secretScan.SHELL_TOOLS and isinstance(toolInput.get("command"), str):
        for target in secretScan.writeTargets(toolInput["command"]):
            rel = relIn(brain, secretScan.unquote(target), cwd)
            if rel:
                rels.append(rel)
    if rels:
        note(brain, "claude", cardReminder.session8("claude", data), rels)


# ---- snapshot (Codex, Antigravity) ----

def git(brain: Path, *args: str, env=None, binary: bool = False):
    return subprocess.run(["git", "-C", str(brain), *args], capture_output=True, env=env, timeout=60,
                          text=not binary, **({} if binary else {"encoding": "utf-8", "errors": "replace"}))


def snapshot(brain: Path, agent: str, session8: str) -> str | None:
    """The whole brain as a git tree (temporary index; no commit, the user's index untouched)."""
    if not (brain / ".git").exists():
        return None
    folder = sessionDir(brain, agent, session8)
    if readJournal(folder).get("tree"):
        return readJournal(folder)["tree"]
    folder.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "GIT_INDEX_FILE": str(folder / "index.tmp")}
    try:
        if git(brain, "add", "-A", "--", ".", ":(exclude).brain", env=env).returncode != 0:
            return None
        r = git(brain, "write-tree", env=env)
    finally:
        (folder / "index.tmp").unlink(missing_ok=True)
    tree = r.stdout.strip() if r.returncode == 0 else None
    if tree:
        saveJournal(folder, {"agent": agent, "session": session8, "started": time.time(), "tree": tree, "files": {}})
        prune(brain)
    return tree


def treeChanges(brain: Path, tree: str) -> dict:
    """rel -> {"state": "changed"|"new", "blob": id} for files that differ from the snapshot now."""
    env = {**os.environ, "GIT_INDEX_FILE": str(root(brain) / "now.tmp")}
    root(brain).mkdir(parents=True, exist_ok=True)
    try:
        git(brain, "add", "-A", "--", ".", ":(exclude).brain", env=env)
        now = git(brain, "write-tree", env=env).stdout.strip()
    finally:
        (root(brain) / "now.tmp").unlink(missing_ok=True)
    out = {}
    diff = git(brain, "diff-tree", "-r", "-z", "--no-renames", tree, now).stdout.split("\0")  # -z: names as they are
    for meta, rel in zip(diff[::2], diff[1::2]):
        fields = meta.split()
        if len(fields) < 5 or not rel or relIn(brain, str(brain / rel)) is None or fsUtil.isPrivate(rel):
            continue  # private/: the user's own, never an agent's work to show or undo
        status, oldBlob = fields[4], fields[2]
        out[rel] = {"state": "new"} if status == "A" else {"state": "changed" if status == "M" else "deleted",
                                                            "blob": oldBlob}
    return out


# ---- reading and undoing ----

def sessions(brain: Path) -> list[dict]:
    base = root(brain)
    out = []
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir(), reverse=True):
        j = readJournal(d) if d.is_dir() else {}
        if j:
            out.append({"id": d.name, "folder": d, **j})
    return out


def find(brain: Path, ident: str | None) -> dict | None:
    found = sessions(brain)
    if not ident:
        return next((s for s in found if s.get("files") or s.get("tree")), None)
    return next((s for s in found if s["id"] == ident or s["id"].endswith("-" + ident) or s.get("session") == ident),
                None)


def plan(brain: Path, s: dict) -> list[dict]:
    """What undo would do, per file: rel, action (restore | trash | recreate | skip), why."""
    items = []
    if s.get("tree"):
        for rel, e in sorted(treeChanges(brain, s["tree"]).items()):
            action = {"changed": "restore", "new": "trash", "deleted": "recreate"}[e["state"]]
            items.append({"rel": rel, "action": action, "blob": e.get("blob"), "why": ""})
        return items
    later = {}  # another session wrote the file after this one first did: undoing would take its work back too
    for other in sessions(brain):
        if other["id"] == s["id"]:
            continue
        for rel, e in (other.get("files") or {}).items():
            mine = (s.get("files") or {}).get(rel)
            if isinstance(e, dict) and isinstance(mine, dict) and e.get("last", 0) > mine.get("first", 0):
                later.setdefault(rel, other["id"])
    for rel, e in sorted((s.get("files") or {}).items()):
        state = e.get("state")
        path = brain / rel
        item = {"rel": rel, "copy": e.get("copy"), "why": ""}
        if state == "new":
            item["action"] = "trash" if path.exists() else "skip"
            item["why"] = "" if path.exists() else "already gone"
        elif state == "changed":
            same = path.is_file() and (s["folder"] / "copies" / e["copy"]).read_bytes() == path.read_bytes()
            item["action"] = "skip" if same else ("restore" if path.exists() else "recreate")
            item["why"] = "unchanged" if same else ""
        else:
            item["action"], item["why"] = "skip", {"tooBig": "too big to keep a copy", "folder": "a folder", "private": "private: no copy is kept"}.get(state, "")
        if item["action"] != "skip" and rel in later:
            item["conflict"] = later[rel]
        items.append(item)
    return items


def toTrash(brain: Path, rel: str, stamp: str, move: bool) -> str:
    from trash import trash  # noqa: PLC0415
    dst = trash.freePlace(brain, rel, stamp)  # never over an earlier undo's copy
    fsUtil.check(dst, brain)
    dst.parent.mkdir(parents=True, exist_ok=True)
    (shutil.move if move else shutil.copy2)(str(brain / rel), str(dst))
    return dst.relative_to(brain).as_posix()


def apply(brain: Path, s: dict, items: list[dict], force: bool = False) -> list[str]:
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M") + "-undo"
    report = []
    for it in items:
        rel, action = it["rel"], it["action"]
        if action == "skip":
            continue
        if it.get("conflict") and not force:
            report.append(f"skipped {rel}: session {it['conflict']} changed it later (--force to undo anyway)")
            continue
        path = brain / rel
        try:
            if action == "trash":
                report.append(f"{rel}: made by the session, moved to {toTrash(brain, rel, stamp, True)}")
                continue
            if s.get("tree"):
                old = git(brain, "cat-file", "blob", it["blob"], binary=True).stdout
            else:
                old = (s["folder"] / "copies" / it["copy"]).read_bytes()
            kept = toTrash(brain, rel, stamp, False) if path.exists() else None
            path.parent.mkdir(parents=True, exist_ok=True)
            fsUtil.atomicWrite(path, old, root=brain)
            report.append(f"restored {rel}" + (f" (the session's version: {kept})" if kept else ""))
        except (OSError, fsUtil.WriteRefused, subprocess.SubprocessError) as e:
            report.append(f"failed {rel}: {e}")
    return report
