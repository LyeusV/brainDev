"""Git sync of the brain with one remote (a private GitHub repo): optional, off until `brain sync init` / `on`.

How it stays safe with two machines (PC and server) writing at the same time (brainDev README, sync section):
1. pull before write: SessionStart pulls before the agent writes anything (sync/hooks.py).
2. push is compare-and-swap: the remote takes a push only if it did not move; else fetch, merge, retry.
3. a merge never blocks and never loses data, and git never touches the notes while it is worked out (sync/tree.py):
   plans/ and diary/ merge item by item (sync/merge.py); any other conflict keeps this machine's version in place and
   saves the other side's version next to it as `<name>.conflict-<machine>-YYYY-MM-DD<ext>` (brain doctor lists it).
   A note one side trashed and the other changed stays; one side moved and the other changed goes to the new place with
   the change.
4. notes that are gone without the trash are kept, many at once stop the sync (sync/guard.py).
5. one sync at a time per clone: file lock in .git/brain/.
Local work is one pending commit, amended after each answer and pushed as one commit (small history). A commit whose push got
no answer is not amended until the remote was asked again (TRIED, askAgain): it may have it, and the next turn would take it for
another machine's work.

Modes (decision 2026-12-21): a turn = commit local work, pull, push; sending and taking happen in the same turn.
  live      a turn every minute (sync/service.py, a background service)   (default)
  interval  a turn every intervalMinutes (default 15)
  manual    only `brain sync now`
In every mode but manual: session start pulls, session end pushes.
Status: each machine keeps a ref refs/brain/status/<machine> (outside main history): its last good turn and its last
Drive backup, so every machine can warn when another one (a server) has stopped syncing.

Per-clone files in .git/brain/ (never synced, never lost with the disposable data folder):
  config.json  enabled, mode, intervalMinutes, machine, drive, service (the background service is installed);
               config.backup.json is its last good copy, used when a power cut broke the file
  state.json   last good turn / fetch / push, last error, last Drive backup, the service's pid and heartbeat
  applying.json  files of the last merge that are not in place yet (sync/tree.py)
  sync.lock, locks/  the locks
"""

import contextlib
import json
import os
import re
import socket
import threading
import time
from datetime import datetime
from pathlib import Path

from core import fsUtil, lock, paths
from sync import git, guard, oldRebase, tree
from sync.git import GitError
from undo import journal

REMOTE, BRANCH = "origin", "main"
MODES = ("live", "interval", "manual")
DEFAULT_MODE = "live"
DEFAULT_INTERVAL = 15      # minutes between turns in interval mode
LIVE_SECONDS = 60          # live: a turn every minute
STALE = 4 * 3600           # seconds: an older last good turn (this or another machine) is a warning (or 2 intervals)
STATUS_EVERY = 3600        # seconds: the status ref is refreshed at least this often (else only on a change)
DRIVE_STALE = 28 * 3600    # seconds: an older last Drive backup is a warning (daily at 04:00, retried hourly)
STATUS_REF = "refs/brain/status/"
STATUS_BRANCH = "brainStatus-"  # fallback when a remote refuses refs outside heads/tags
SEEN = "refs/brainSeen/"
TRIED = "refs/brainTried/main"  # the commit a push was tried with, until the remote's answer is known
CONFIG_BACKUP = "config.backup.json"
FAILS = 3                  # failed turns in a row: a warning, without waiting for STALE
MAX_FILE = 95 * 1024 * 1024  # GitHub refuses a push with a file over 100 MB, and then every later one
IGNORE_LINES = [".claude/settings.json", ".claude/settings.local.json", ".codex/hooks.json", ".agents/hooks.json",
                ".obsidian/workspace*.json", "__pycache__/", ".bt*.tmp", ".brain/brain.exe"]  # machine-local or temporary files
WAITS = 600                # seconds: a file that cannot be put in place for longer is a warning


class SyncError(Exception):
    """A sync step failed; the brain is unchanged or consistent (nothing half-merged is left)."""

    def __init__(self, message: str):
        super().__init__(fsUtil.hidePrivate(message))


class ConfigUnreadable(SyncError):
    """config.json exists but cannot be read right now (another process replaces it); try again."""


# ---------- config and state ----------

def home(brain: Path) -> Path:
    return Path(brain) / ".git" / "brain"


def machineName() -> str:
    """Host name as a camelCase-ish token for refs and file names (letters and digits only)."""
    parts = re.findall(r"[A-Za-z0-9]+", socket.gethostname()) or ["machine"]
    return parts[0].lower() + "".join(p.capitalize() for p in parts[1:])


def loadJson(path: Path) -> dict | None:
    """The file's object; {} when missing or broken; None when it exists but cannot be read now (Windows: another
    process is replacing it): a caller that writes it back must not write over it then."""
    for attempt in range(5):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except ValueError:
            return {}
        except OSError:
            time.sleep(0.05 * (attempt + 1))
    return None


def readJson(path: Path) -> dict:
    return loadJson(path) or {}


def writeJson(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")  # the web page writes from several threads
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=1) + "\n")
        f.flush()
        os.fsync(f.fileno())  # else a power cut can leave the new name with an empty file
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: a reader has it open for a moment
            time.sleep(0.1 * (attempt + 1))
    tmp.unlink(missing_ok=True)


def config(brain: Path) -> dict:
    """This clone's sync settings. Raises ConfigUnreadable when config.json exists but cannot be read right now:
    defaults would read as "sync off" and a writer would save them over the real settings."""
    path = home(brain) / "config.json"
    data = loadJson(path)
    if data is None:
        raise ConfigUnreadable("config.json cannot be read right now")
    if not data and (path.exists() or (home(brain) / CONFIG_BACKUP).exists()):  # empty or broken: never "sync is off"
        data = loadJson(home(brain) / CONFIG_BACKUP)
        if not data:
            raise ConfigUnreadable(f"the sync settings are broken ({path}); brain sync on writes them again")
        writeJson(path, data)
    elif data and not (home(brain) / CONFIG_BACKUP).exists():
        writeJson(home(brain) / CONFIG_BACKUP, data)
    cfg = {"enabled": False, "mode": DEFAULT_MODE, "intervalMinutes": DEFAULT_INTERVAL, "machine": machineName(),
           "drive": "", "service": None}  # service: True installed, False removed, None not decided yet
    cfg.update(data)
    if cfg["mode"] not in MODES:
        cfg["mode"] = DEFAULT_MODE
    minutes = cfg.get("intervalMinutes")
    if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes < 1:
        cfg["intervalMinutes"] = DEFAULT_INTERVAL
    return cfg


def turnSeconds(cfg: dict) -> int:
    """Seconds between turns: live 60, interval intervalMinutes * 60 (manual has no turns)."""
    return LIVE_SECONDS if cfg["mode"] == "live" else cfg["intervalMinutes"] * 60


def saveConfig(brain: Path, cfg: dict) -> None:
    writeJson(home(brain) / "config.json", cfg)
    writeJson(home(brain) / CONFIG_BACKUP, cfg)


def state(brain: Path) -> dict:
    st = readJson(home(brain) / "state.json")
    if isinstance(error := st.get("lastError"), dict):  # one that a version before 0.26.12 wrote down names private files
        error["message"] = fsUtil.hidePrivate(str(error.get("message", "?")))
    return st


def updateState(brain: Path, **values) -> dict:
    """values: what is new; one that is a function gets what is there now (a list that grows). One process at a time: two that wrote
    at once lost the news of one, such as a conflict."""
    path = home(brain) / "state.json"
    with contextlib.ExitStack() as stack:
        with contextlib.suppress(lock.Busy, OSError):  # better written without the lock than not at all
            stack.enter_context(lock.heldPath(path.with_name("state.lock")))
        st = loadJson(path)
        now = {k: v((st or {}).get(k)) if callable(v) else v for k, v in values.items()}
        if st is None:  # unreadable right now: writing {} + values would lose the rest (last Drive backup, ...)
            return now
        st.update(now)
        writeJson(path, st)
    return st


def addLost(brain: Path, paths: list[str]) -> None:
    updateState(brain, lost=lambda old: [*(old or [])[-20:], *paths])


def enabled(brain: Path) -> bool:
    return (Path(brain) / ".git").is_dir() and bool(config(brain).get("enabled")) and not paths.rollingBack(brain)


def held(brain: Path, wait: float):
    return lock.heldPath(home(brain) / "sync.lock", wait)


def recordError(brain: Path, error: Exception) -> None:
    updateState(brain, lastError={"time": f"{datetime.now():%Y-%m-%d %H:%M}", "message": fsUtil.hidePrivate(str(error))[:300]})


# ---------- git helpers ----------

def remoteRef() -> str:
    return f"refs/remotes/{REMOTE}/{BRANCH}"


def heads(brain: Path) -> tuple[str | None, str | None, str | None, str | None]:
    """(our commit, its tree, the remote's as last fetched, its tree); None where there is none. One git call: a turn runs
    every minute."""
    asked = "".join(f"{name}^{{{kind}}}\n" for name in ("HEAD", remoteRef()) for kind in ("commit", "tree"))
    out = git.text(brain, "cat-file", "--batch-check=%(objectname)", data=asked.encode()).splitlines()
    found = [line if re.fullmatch(r"[0-9a-f]{40,64}", line) else None for line in out]
    return (*found, *[None] * (4 - len(found)))[:4]


def count(brain: Path, start: str | None, end: str | None) -> int:
    """Commits of end that start does not have."""
    if not end or start == end:
        return 0
    return int(git.text(brain, "rev-list", "--count", f"{start}..{end}" if start else end) or 0)


def ahead(brain: Path) -> int:
    """Local commits the remote does not have."""
    head, _, remote, _ = heads(brain)
    return count(brain, remote, head)


def behind(brain: Path) -> int:
    head, _, remote, _ = heads(brain)
    return count(brain, head, remote)


def commitTree(brain: Path, cfg: dict, new: str, parent: str | None) -> str:
    said = f"{cfg['machine']} {datetime.now():%Y-%m-%d %H:%M}"
    if parent and guard.record(brain):
        said += guard.note(brain, tree.ls(brain, parent), tree.ls(brain, new))
    return git.text(brain, "commit-tree", new, *(["-p", parent] if parent else []), "-F", "-", author=cfg["machine"], data=said.encode())


def commitLocal(brain: Path, cfg: dict, deleted: str = "") -> bool:
    """Every change as this machine's one pending commit on top of the last common one. True if anything changed.
    deleted: what to do with many notes that are gone: "" stop, "restore", "deleted" (let them go)."""
    if own := tree.ownWork(brain):
        raise SyncError(f"a git merge or rebase of yours is not finished in the brain ({own}); finish or abort it, then sync goes on")
    waiting = []
    if there := tree.readWaiting(brain):
        with journal.others(brain, "sync", there.get("paths", {})) as touched:
            waiting = tree.finish(brain, touched)
    waiting += tree.keepBytes(brain, cfg["machine"])
    look = tree.stage(brain, MAX_FILE)
    if state(brain).get("repos") is None or look.repos != state(brain)["repos"]:
        look.changed |= tree.dropRepos(brain)
    noteLook(brain, look, waiting)
    head, old, remote, _ = heads(brain)
    new = git.text(brain, "write-tree") if look.changed or not head else old
    parent, ours = pending(brain, head, remote)
    if head and new == old and ours < 2:
        return False
    if head and new != old:
        new = keepLost(brain, tree.ls(brain, head), new, deleted)
    if parent and new == git.text(brain, "rev-parse", parent + "^{tree}"):
        commit = parent
    else:
        commit = commitTree(brain, cfg, new, parent)
    git.run(brain, "update-ref", "-m", "brain sync", "HEAD", commit)
    return commit != head


def pending(brain: Path, head: str | None, remote: str | None) -> tuple[str | None, int]:
    """(the commit our work goes on top of, how many commits after it: those are made one). It is the last common one, or the newest
    that the remote may have although it did not say so."""
    if not head or head == remote:
        return head, 0
    commits = git.text(brain, "rev-list", "--topo-order", f"{remote}..{head}" if remote else head).split()
    tried = git.text(brain, "rev-parse", "-q", "--verify", TRIED, check=False)
    if tried in commits:
        return tried, commits.index(tried)
    if remote:
        return git.text(brain, "merge-base", head, remote, check=False), len(commits)
    return (None, len(commits)) if neverSent(brain) else (head, 0)


def neverSent(brain: Path) -> bool:
    """The history began with `brain sync init` here and no push went through yet: brain's commits are made anew, so that a file the
    remote refused can leave them. Any other history (the user's own, a clone's, one whose remote is gone) is kept."""
    st = state(brain)
    return bool(st.get("firstPush") and not st.get("lastPush")) \
        and set(git.text(brain, "log", "--format=%ae", "HEAD").splitlines()) == {git.EMAIL}


def keepLost(brain: Path, before: tree.Tree, new: str, deleted: str) -> str:
    """The loss brake for this machine's own changes (sync/guard.py). Returns the tree to commit."""
    after = tree.ls(brain, new)
    gone, empty = guard.lost(brain, before, after, set(guard.record(brain))), guard.emptied(brain, before, after)
    if len(gone) + len(empty) > guard.FEW and not deleted:
        git.run(brain, "read-tree", "--reset", "HEAD")
        raise guard.stop(gone + empty, "on this machine")
    if deleted == "restore":
        with journal.others(brain, "sync", gone + empty):
            guard.putBack(brain, before, gone + empty)
        tree.put(brain, gone + empty)
    elif gone or empty:
        kept = guard.keepCopies(brain, before, gone + empty)
        tree.put(brain, kept)
        addLost(brain, kept)
    else:
        return new
    return git.text(brain, "write-tree")


def noteLook(brain: Path, look: tree.Look, waiting: list[str]) -> None:
    """What stays on this machine and why, for the warnings; with the time it was first seen."""
    st, now = state(brain), time.time()
    since = lambda key, found: {p: (st.get(key) or {}).get(p, now) for p in found}  # noqa: E731
    new = {"tooBig": sorted(look.big), "repos": sorted(look.repos), "locked": since("locked", look.locked), "waiting": since("waiting", waiting)}
    if any(st.get(k) != v for k, v in new.items()):
        if isinstance(st.get("tooBig"), list) and st.get("repos") is None:
            oldRebase.cleanExclude(brain, st["tooBig"])
        updateState(brain, **new)


def fetch(brain: Path, cfg: dict, timeout: float = git.NET_TIMEOUT) -> None:
    git.net(brain, "fetch", "-q", "--prune", REMOTE, f"+refs/heads/*:refs/remotes/{REMOTE}/*",
            f"+refs/brain/*:{SEEN}*", timeout=timeout, author=cfg["machine"])
    updateState(brain, lastFetch=time.time())


def remoteMachine(brain: Path) -> str:
    name = git.text(brain, "log", "-1", "--format=%an", remoteRef(), check=False)
    return "".join(re.findall(r"[A-Za-z0-9]+", name)) or "remote"


def takeRemote(brain: Path, cfg: dict, deleted: str = "") -> tuple[int, list[str]]:
    """Merge the remote's commits with our pending one, which then stands on top of them. Returns (commits taken from the
    remote, conflict copies)."""
    new = behind(brain)
    if new == 0:
        return 0, []
    commitLocal(brain, cfg, deleted)  # what was written while the network was asked
    head, _, remote, remoteTree = heads(brain)
    base = git.text(brain, "merge-base", head, remote, check=False) if head else None
    if head and not base:
        raise SyncError("the remote holds another history than this brain (was it made anew?); nothing was changed")
    was, ours, theirs = (tree.ls(brain, x) for x in (base, head, remote))
    if gone := guard.lost(brain, was, theirs) + guard.emptiedThere(brain, was, theirs):
        trashed = guard.trashedBetween(brain, base, remote)
        gone = [p for p in gone if p not in trashed]
    if len(gone) > guard.FEW and not deleted:
        raise guard.stop(gone, f"on another machine ({remoteMachine(brain)})")
    if deleted == "restore":
        theirs.update({p: was[p] for p in gone})
    elif gone := [p for p in gone if ours.get(p) == was[p]]:  # that machine made no copies (an older brain): this one does
        addLost(brain, guard.keepCopies(brain, was, gone))
    out = tree.merge(brain, was, ours, theirs, cfg["machine"], remoteMachine(brain))
    real = tree.ls(brain, remote)
    made = tree.write(brain, remote, real, out.tree)
    commit = remote if made == remoteTree else commitTree(brain, cfg, made, remote)
    comes = {p for p in {**ours, **out.tree} if ours.get(p) != out.tree.get(p)} | tree.readWaiting(brain).get("paths", {}).keys()
    with journal.others(brain, "sync", comes) as touched:  # brain undo: the other machine's changes are no session's work here
        tree.switch(brain, commit, ours, out.tree, touched)
    if f"{paths.RUNTIME_DIR}/version.txt" in comes:
        from sync import hooks  # noqa: PLC0415
        with contextlib.suppress(OSError):
            hooks.background(brain, "code")
    if out.copies:
        updateState(brain, conflicts=lambda old: sorted({*(old or []), *out.copies}))
    return new, out.copies


def pushNow(brain: Path, cfg: dict) -> bool:
    """Push the pending commit; on a rejected push (the remote moved) fetch, merge and try again. True if pushed."""
    for _ in range(4):
        commit, _, remote, _ = heads(brain)
        if count(brain, remote, commit) == 0:
            return False
        git.run(brain, "update-ref", TRIED, commit)  # before the push: the answer may never come
        out = git.net(brain, "push", "-q", REMOTE, f"{commit}:refs/heads/{BRANCH}", check=False, author=cfg["machine"])
        if out.returncode == 0:
            git.run(brain, "update-ref", "--stdin", data=f"update {remoteRef()} {commit}\ndelete {TRIED}\n".encode())
            guard.sent(brain, commit)
            updateState(brain, lastPush=time.time())
            return True
        err = out.stderr.decode("utf-8", "replace")
        if "rejected" not in err and "fetch first" not in err and "non-fast-forward" not in err:
            raise SyncError("push failed: " + (git.reason(err) or "?"))
        git.run(brain, "update-ref", "-d", TRIED)  # a clear no: the remote does not have it, and what it refused must not stay in the history
        if "GH0" in err or "hook declined" in err or "exceeds" in err:  # refused for its content: trying again is no use
            said = [x.removeprefix("remote:").strip() for x in err.splitlines() if x.startswith("remote:")]
            raise SyncError("the remote refused the push: " + " ".join(x for x in said if x)[:240])
        fetch(brain, cfg)
        takeRemote(brain, cfg)
    raise SyncError("push rejected 4 times (the other machine keeps pushing); try again")


# ---------- status (other machines can see when this one stopped syncing) ----------

def lastGood(st: dict) -> float:
    """Time of this machine's last good turn: commit, pull and push (a session start pull alone does not count,
    so a stopped service still shows). 0: none yet."""
    return float(st.get("lastSync") or st.get("enabledAt") or 0)


def staleAfter(mode: str, minutes) -> float:
    """Seconds without a good turn before a warning: 4 h, or two turns of a long interval."""
    if mode == "interval" and isinstance(minutes, int) and not isinstance(minutes, bool):
        return max(STALE, 2 * 60 * minutes)
    return STALE


def pushRef(brain: Path, sha: str, ref: str) -> bool:
    out = git.net(brain, "push", "-q", REMOTE, f"{sha}:{ref}", check=False, timeout=60)
    return out.returncode == 0


def publishStatus(brain: Path, cfg: dict) -> None:
    """Write this machine's status ref (outside main history: one ref overwritten each time)."""
    st = state(brain)
    info = {"machine": cfg["machine"], "mode": cfg["mode"], "intervalMinutes": cfg["intervalMinutes"],
            "lastSync": round(lastGood(st))}
    last = st.get("lastDrive") or {}
    if cfg.get("drive") and last:  # the other machines show (and warn about) this machine's Drive backup
        info["drive"] = {"time": last.get("time"), "stamp": last.get("stamp"), "ok": bool(last.get("ok"))}
        if last.get("why"):  # one word (drive.REASONS), never rclone's text: it may name notes
            info["drive"].update(why=last["why"], remote=cfg["drive"].split(":")[0] + ":")
    sha = git.text(brain, "commit-tree", git.EMPTY_TREE, "-m", json.dumps(info), author=cfg["machine"])
    branch = f"refs/heads/{STATUS_BRANCH}{cfg['machine']}"
    ok = pushRef(brain, "+" + sha, branch if st.get("statusBranch") else f"{STATUS_REF}{cfg['machine']}")
    if not ok and not st.get("statusBranch"):
        ok = pushRef(brain, "+" + sha, branch)
        if ok:
            updateState(brain, statusBranch=True)
    if not ok:
        raise SyncError("status push failed")
    updateState(brain, lastStatus=time.time(), statusDrive=last.get("stamp"), statusMode=cfg["mode"])


def statusDue(cfg: dict, st: dict, now: float) -> bool:
    last = st.get("lastDrive") or {}
    return (now - float(st.get("lastStatus") or 0) >= STATUS_EVERY or st.get("statusMode") != cfg["mode"]
            or (bool(cfg.get("drive")) and last.get("stamp") != st.get("statusDrive")))


def machines(brain: Path, cfg: dict, now: float | None = None) -> list[dict]:
    """Other machines' status as last fetched: machine, mode, last good turn, hours ago, stale, Drive backup."""
    now = now or time.time()
    out = git.text(brain, "for-each-ref", "--format=%(contents:subject)",
                   f"{SEEN}status/", f"refs/remotes/{REMOTE}/{STATUS_BRANCH}*", check=False)
    found = {}
    for line in out.splitlines():
        try:
            info = json.loads(line)
        except ValueError:
            continue
        if not isinstance(info, dict) or not isinstance(info.get("machine"), str) or info["machine"] == cfg["machine"]:
            continue
        try:
            last = float(info.get("lastSync") or 0)
        except (TypeError, ValueError):
            last = 0.0
        mode = info.get("mode") if info.get("mode") in MODES else "?"
        entry = {"machine": info["machine"], "mode": mode, "lastSync": last,
                 "lastSyncTime": f"{datetime.fromtimestamp(last):%Y-%m-%d %H:%M}" if last else "",
                 "hoursAgo": int(max(0.0, now - last) // 3600) if last else None,
                 "stale": mode != "manual" and now - last > staleAfter(mode, info.get("intervalMinutes"))}
        drive = info.get("drive")
        if isinstance(drive, dict) and isinstance(drive.get("time"), str):
            entry["drive"] = {"time": drive["time"][:16], "ok": bool(drive.get("ok")),
                              "stamp": float(drive["stamp"]) if isinstance(drive.get("stamp"), (int, float)) else 0.0,
                              "why": drive.get("why"), "remote": drive.get("remote")}
        if entry["machine"] not in found or last > found[entry["machine"]]["lastSync"]:
            found[entry["machine"]] = entry
    return sorted(found.values(), key=lambda e: e["machine"])


MADE = {"node_modules", "vendor", "dist", "build", "target", "venv", "site-packages"}  # folders that programs fill


def leftOut(brain: Path) -> list[str]:
    """Notes that a .gitignore in a folder of the brain (not the brain's own) keeps from sync."""
    if not enabled(brain):
        return []
    try:
        found = git.run(brain, "ls-files", "-z", "--others", "--ignored", "--exclude-per-directory=.gitignore", "--", "*.md").stdout
        said = git.run(brain, "check-ignore", "-z", "-v", "--stdin", data=found, check=False).stdout if found else b""
    except git.GitError:
        return []
    parts = git.names(said)  # the file with the rule, its line, the rule, the note
    return [rel for source, rel in zip(parts[::4], parts[3::4])
            if source.endswith("/.gitignore") and not any(x in MADE or x.startswith(".") for x in rel.split("/")[:-1])]


def warnings(brain: Path, now: float | None = None, others: list[dict] | None = None,
             serviceCheck: bool = True) -> list[dict]:
    """What is wrong with sync, for session start, the web page and brain doctor: [{kind, machine, text, ...}].
    kind: service (should run here and does not), self (this machine's last good turn is old), other (another
    machine's), drive (backup failed, or old on a machine that syncs by itself)."""
    now = now or time.time()
    if not (Path(brain) / ".git").is_dir():
        return []
    try:
        cfg, st = config(brain), state(brain)
    except ConfigUnreadable as e:
        return [{"kind": "config", "machine": machineName(), "text": f"brain sync: {e}"}]
    if not enabled(brain):
        return []
    found = []
    if int(st.get("failures") or 0) >= FAILS and cfg["mode"] != "manual":
        why = (st.get("lastError") or {}).get("message", "?")
        found.append({"kind": "failing", "machine": cfg["machine"], "times": st["failures"], "error": why,
                      "text": f"brain sync: the last {st['failures']} turns failed: {why} (brain sync status)"})
    for rel in [r for r in st.get("tooBig") or [] if (Path(brain) / r).is_file()]:
        found.append({"kind": "big", "machine": cfg["machine"], "path": rel,
                      "text": f"brain sync: {fsUtil.inWords(rel)} is over 95 MB, GitHub takes no such file; it stays only on this machine"})
    for rel in [r for r in st.get("repos") or [] if (Path(brain) / r).is_dir()]:
        found.append({"kind": "repo", "machine": cfg["machine"], "path": rel,
                      "text": f"brain sync: {fsUtil.inWords(rel)} is a git repository of its own; its files stay only on this machine"})
    for key, what in (("locked", "cannot be read, so it is not synced"), ("waiting", "has a newer version that cannot be put in place")):
        for rel in [p for p, since in (st.get(key) or {}).items() if now - since > WAITS]:
            found.append({"kind": key, "machine": cfg["machine"], "path": rel,
                          "text": f"brain sync: {fsUtil.inWords(rel)} {what}: is it open in a program? Close it, the next turn goes on"})
    if lost := [p for p in st.get("lost") or [] if (Path(brain) / p).is_file()]:
        found.append({"kind": "lost", "machine": cfg["machine"], "paths": lost,
                      "text": f"brain sync: {len(lost)} notes were deleted or emptied without the trash; copies: "
                              f"{', '.join(dict.fromkeys(map(fsUtil.inWords, lost[:3])))}{' ...' if len(lost) > 3 else ''} (brain restore puts one back, "
                              "emptying the trash ends this message)"})
    from sync import service  # noqa: PLC0415
    if serviceCheck and service.allowed() and service.wanted(brain) and not service.running(brain):
        found.append({"kind": "service", "machine": cfg["machine"],
                      "text": "brain sync: the sync service is not running here, nothing syncs between sessions "
                              "(brain sync service on)"})
    justStarted = not serviceCheck and not lastGood(st)  # the service was started a moment ago: its first turn comes
    if cfg["mode"] != "manual" and not justStarted and now - lastGood(st) > staleAfter(cfg["mode"], cfg["intervalMinutes"]):
        hours = int((now - lastGood(st)) // 3600) if lastGood(st) else None
        found.append({"kind": "self", "machine": cfg["machine"], "hours": hours,
                      "text": "brain sync: no good sync on this machine "
                      + (f"for {hours} h" if hours is not None else "yet") + " (brain sync status)"})
    if others is None:
        try:
            others = machines(brain, cfg, now)
        except GitError:
            others = []
    for o in others:
        if o["stale"]:
            ago = f"{o['hoursAgo']} h ago" if o["hoursAgo"] is not None else "never"
            found.append({"kind": "other", "machine": o["machine"], "hours": o["hoursAgo"],
                          "text": f"brain sync: {o['machine']} last synced "
                          f"{ago} (turned off, or its sync has stopped: brain sync status there)"})
    from sync import drive  # noqa: PLC0415
    drives = [(cfg["machine"], cfg["mode"], {**(st.get("lastDrive") or {}), "remote": cfg["drive"]})] if cfg.get("drive") else []
    drives += [(o["machine"], o["mode"], o["drive"]) for o in others if o.get("drive")]
    for machine, mode, last in drives:
        if not last.get("time"):
            last = {}
        if last and not last.get("ok", True):
            there = machine != cfg["machine"]
            why = drive.explain(last.get("why"), last.get("remote"), there)
            found.append({"kind": "drive", "machine": machine, "failed": True, "time": last.get("time"),
                          "why": last["why"] if why else "", "remote": drive.nameOf(last.get("remote")),
                          "text": f"brain sync: Drive backup on {machine} failed {last.get('time')}: "
                          + (why or f"see `brain sync drive status`{' there' if there else ''}")})
        elif mode != "manual" and (not last or now - float(last.get("stamp") or 0) > DRIVE_STALE):
            when = last.get("time") if last else "never"
            found.append({"kind": "drive", "machine": machine, "failed": False, "time": last.get("time") if last else None,
                          "text": f"brain sync: Drive backup on {machine} is old (last {when})"})
    return found


# ---------- setup ----------

def mergeLines(path: Path, lines: list[str]) -> None:
    """Add missing lines to a text file the user may own; their lines stay."""
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    have = {l.strip() for l in old.splitlines()}
    add = [l for l in lines if l not in have]
    if add:
        sep = "" if not old or old.endswith("\n") else "\n"
        path.write_bytes((old + sep + "\n".join(add) + "\n").encode("utf-8"))


def prepare(brain: Path) -> None:
    mergeLines(brain / ".gitignore", IGNORE_LINES)
    if os.name == "nt":  # the user's own git commands in the brain too
        git.run(brain, "config", "core.longpaths", "true")


def init(brain: Path, remote: str) -> str:
    """First machine: make the brain a git repo, connect it to an empty remote, push."""
    brain = Path(brain)
    cfg = config(brain)
    if not (brain / ".git" / "HEAD").is_file():
        git.run(brain, "init", "-q", "-b", BRANCH)
    prepare(brain)
    if git.ok(brain, "remote", "get-url", REMOTE):
        git.run(brain, "remote", "set-url", REMOTE, remote)
    else:
        git.run(brain, "remote", "add", REMOTE, remote)
    git.run(brain, "config", "core.autocrlf", "false")
    fetch(brain, cfg)
    head, _, there, _ = heads(brain)
    if there and (not head or not git.ok(brain, "merge-base", there, head)):
        raise SyncError(f"{remote} already holds another brain. Use an empty repo, or on this machine clone it "
                        "(git clone <remote> <folder>, then brain setup and brain sync on there)")
    cfg["enabled"] = True
    saveConfig(brain, cfg)
    updateState(brain, enabledAt=time.time(), **({} if head else {"firstPush": True}))
    command = brain / ".brain" / "brain"
    if command.is_file():  # the Linux/macOS command must stay runnable (Windows keeps no mode: the index does)
        command.chmod(command.stat().st_mode | 0o111)
        git.run(brain, "add", "--", ".brain/brain")
        git.run(brain, "update-index", "--chmod=+x", "--", ".brain/brain")
    commitLocal(brain, cfg)
    pushNow(brain, cfg)
    git.run(brain, "branch", "-q", f"--set-upstream-to={REMOTE}/{BRANCH}", check=False)
    return cfg["machine"]


def turnOn(brain: Path) -> str:
    """A cloned brain (or after `off`): enable sync here."""
    if not (Path(brain) / ".git").is_dir() or not git.ok(brain, "remote", "get-url", REMOTE):
        raise SyncError("this brain is not a git clone yet: brain sync init <remote> (first machine) or git clone")
    prepare(Path(brain))
    try:
        cfg = config(brain)
    except ConfigUnreadable:  # broken and no good copy: start from the defaults
        for name in ("config.json", CONFIG_BACKUP):
            (home(brain) / name).unlink(missing_ok=True)
        cfg = config(brain)
    cfg["enabled"] = True
    saveConfig(brain, cfg)
    updateState(brain, enabledAt=time.time())
    return cfg["machine"]


def turnOff(brain: Path) -> None:
    cfg = config(brain)
    cfg["enabled"] = False
    saveConfig(brain, cfg)


# ---------- the operations ----------

def turnLocked(brain: Path, cfg: dict, deleted: str = "") -> tuple[int, bool, list[str]]:
    """One turn, the lock already held: commit local work, pull, push; refresh the status ref when due.
    Returns (change sets pulled, pushed, conflict copies)."""
    recoverLeftovers(brain)
    askAgain(brain, cfg)
    commitLocal(brain, cfg, deleted)
    fetch(brain, cfg)
    new, copies = takeRemote(brain, cfg, deleted)
    pushed = pushNow(brain, cfg)
    now = time.time()
    updateState(brain, lastSync=now, lastError=None, failures=0)
    if statusDue(cfg, state(brain), now):
        try:
            publishStatus(brain, cfg)
        except (GitError, SyncError) as e:  # the sync itself went fine
            recordError(brain, e)
    return new, pushed, copies


def askAgain(brain: Path, cfg: dict) -> None:
    """After a push without an answer: did the remote take it? Then our work goes on top of it, else that commit is made anew (one
    that never gets through, a big file on a slow line, must be able to leave the history)."""
    if git.text(brain, "rev-parse", "-q", "--verify", TRIED, check=False):
        with contextlib.suppress(GitError):  # no line: still not known
            fetch(brain, cfg)
            git.run(brain, "update-ref", "-d", TRIED)


def recoverLeftovers(brain: Path) -> None:
    """With the sync lock held: what a git step killed midway (machine off, systemctl stop) leaves behind."""
    g = Path(brain) / ".git"
    locks = [*g.glob("*.lock"), *(g / "brain").glob("*.index.lock"), *(g / "refs").rglob("*.lock")]  # git's own; never brain's *.lock
    for f, age in [*((f, 600) for f in locks), *((f, 3600) for f in (g / "objects" / "pack").glob("tmp_*"))]:
        try:
            if time.time() - f.stat().st_mtime > age:
                f.unlink()
        except OSError:
            pass
    oldRebase.recover(brain, remoteRef() if state(brain).get("repos") is None else "")


def syncNow(brain: Path, deleted: str = "") -> dict:
    """brain sync now: one turn; waits for a running sync. deleted: see commitLocal."""
    cfg = config(brain)
    with held(brain, 60):
        new, pushed, copies = turnLocked(brain, cfg, deleted)
    return {"pulled": new, "pushed": pushed, "conflicts": copies}


def pull(brain: Path, timeout: float, ask: bool = True) -> tuple[int, list[str]]:
    cfg = config(brain)
    recoverLeftovers(brain)
    commitLocal(brain, cfg)
    if ask:
        fetch(brain, cfg, timeout)
    return takeRemote(brain, cfg)


def tick(brain: Path) -> str:
    """One turn of the background service (or of `brain sync tick` from cron), then the Drive backup when due.
    Skips when a sync is running. Returns off, busy, ok, pushed or error: <message>."""
    cfg = config(brain)
    if not enabled(brain) or cfg["mode"] == "manual":
        return "off"
    try:
        with held(brain, 0):
            _, pushed, _ = turnLocked(brain, cfg)
        result = "pushed" if pushed else "ok"
    except lock.Busy:
        return "busy"
    except (GitError, SyncError, OSError) as e:
        recordError(brain, e)
        updateState(brain, failures=int(state(brain).get("failures") or 0) + 1)
        result = f"error: {fsUtil.hidePrivate(str(e))}"
    from sync import drive  # noqa: PLC0415
    drive.daily(brain)  # also after a failed turn: then the second backup matters most
    return result


def status(brain: Path) -> dict:
    try:
        cfg, st = config(brain), state(brain)
    except ConfigUnreadable:
        return {"enabled": False, "mode": DEFAULT_MODE, "drive": "", "conflicts": [], "warnings": warnings(brain)}
    out = {"enabled": enabled(brain), "mode": cfg["mode"], "intervalMinutes": cfg["intervalMinutes"],
           "turnSeconds": turnSeconds(cfg), "machine": cfg["machine"], "drive": cfg.get("drive") or "",
           "lastSync": lastGood(st) or None, "lastFetch": st.get("lastFetch"), "lastPush": st.get("lastPush"),
           "lastError": st.get("lastError"), "lastDrive": st.get("lastDrive"),
           "conflicts": [c for c in st.get("conflicts", []) if (Path(brain) / c).exists()]}
    others: list[dict] = []
    if (Path(brain) / ".git").is_dir():
        try:
            others = machines(brain, cfg)
            out.update(pending=ahead(brain), behind=behind(brain), others=others,
                       remote=git.text(brain, "remote", "get-url", REMOTE, check=False))
        except GitError as e:
            out["gitError"] = str(e)
    out["warnings"] = warnings(brain, others=others)
    return out
