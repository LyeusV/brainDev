"""Git sync of the brain with one remote (a private GitHub repo): optional, off until `brain sync init` / `on`.

How it stays safe with two machines (PC and server) writing at the same time (brainDev README, sync section):
1. pull before write: SessionStart pulls before the agent writes anything (sync/hooks.py).
2. push is compare-and-swap: the remote takes a push only if it did not move; else fetch, rebase, retry.
3. a merge never blocks and never loses data: append-only folders merge line by line (.gitattributes
   merge=union); any other conflict keeps this machine's version in place and saves the other side's
   version next to it as `<name>.conflict-<machine>-YYYY-MM-DD<ext>` (brain doctor lists it).
4. one git operation at a time per clone: file lock in .git/brain/.
Local work is one pending commit, amended after each answer and pushed as one commit (small history).

Modes (decision 2026-12-21): a turn = commit local work, pull, push; sending and taking happen in the same turn.
  live      a turn every minute (sync/service.py, a background service)   (default)
  interval  a turn every intervalMinutes (default 15)
  manual    only `brain sync now`
In every mode but manual: session start pulls, session end pushes.
Status: each machine keeps a ref refs/brain/status/<machine> (outside main history): its last good turn and its last
Drive backup, so every machine can warn when another one (a server) has stopped syncing.

Per-clone files in .git/brain/ (never synced, never lost with the disposable data folder):
  config.json  enabled, mode, intervalMinutes, machine, drive, service (the background service is installed)
  state.json   last good turn / fetch / push, last error, last Drive backup, the service's pid and heartbeat
  sync.lock    the lock
"""

import json
import os
import re
import socket
import time
from datetime import datetime
from pathlib import Path

from core import lock
from sync import git
from sync.git import GitError

REMOTE, BRANCH = "origin", "main"
MODES = ("live", "interval", "manual")
DEFAULT_MODE = "live"
DEFAULT_INTERVAL = 15      # minutes between turns in interval mode
LIVE_SECONDS = 60          # live: a turn every minute
STALE = 4 * 3600           # seconds: an older last good turn (this or another machine) is a warning (or 2 intervals)
STATUS_EVERY = 3600        # seconds: the status ref is refreshed at least this often (else only on a change)
DRIVE_STALE = 28 * 3600    # seconds: an older last Drive backup is a warning (daily at 04:00, retried hourly)
LOCK_STALE = 900
STATUS_REF = "refs/brain/status/"
STATUS_BRANCH = "brainStatus-"  # fallback when a remote refuses refs outside heads/tags
OLD_PRESENCE = ("refs/brain/presence/", "refs/heads/brainPresence-")  # before 0.14.0; removed once per machine
SEEN = "refs/brainSeen/"
REBASE_MARK = "rebasing"  # .git/brain/: a sync rebase is running (or was killed midway)
UNION_LINES = ["diary/** merge=union", "plans/** merge=union"]  # append-only notes: both sides' lines are kept
IGNORE_LINES = [".claude/settings.json", ".claude/settings.local.json", ".codex/hooks.json", ".agents/hooks.json",
                ".obsidian/workspace*.json", "__pycache__/", ".bt*.tmp"]  # machine-local or temporary files
CONFLICT = re.compile(r"\.conflict-[A-Za-z0-9]+-\d{4}-\d{2}-\d{2}(?:-\d+)?(?=\.[^.]+$|$)")


class SyncError(Exception):
    """A sync step failed; the brain is unchanged or consistent (nothing half-merged is left)."""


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
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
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
    data = loadJson(home(brain) / "config.json")
    if data is None:
        raise ConfigUnreadable("config.json cannot be read right now")
    cfg = {"enabled": False, "mode": DEFAULT_MODE, "intervalMinutes": DEFAULT_INTERVAL, "machine": machineName(),
           "drive": "", "service": None}  # service: True installed, False removed, None not decided (before 0.14.0)
    cfg.update(data)
    if cfg["mode"] == "auto":  # before 0.14.0: pull every tick, push when idle; now the same turn every N minutes
        cfg["mode"] = "interval"
    if cfg["mode"] not in MODES:
        cfg["mode"] = DEFAULT_MODE
    cfg.pop("idleMinutes", None)
    minutes = cfg.get("intervalMinutes")
    if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes < 1:
        cfg["intervalMinutes"] = DEFAULT_INTERVAL
    return cfg


def turnSeconds(cfg: dict) -> int:
    """Seconds between turns: live 60, interval intervalMinutes * 60 (manual has no turns)."""
    return LIVE_SECONDS if cfg["mode"] == "live" else cfg["intervalMinutes"] * 60


def saveConfig(brain: Path, cfg: dict) -> None:
    writeJson(home(brain) / "config.json", cfg)


def state(brain: Path) -> dict:
    return readJson(home(brain) / "state.json")


def updateState(brain: Path, **values) -> dict:
    st = loadJson(home(brain) / "state.json")
    if st is None:  # unreadable right now: writing {} + values would lose the rest (last Drive backup, ...)
        return dict(values)
    st.update(values)
    writeJson(home(brain) / "state.json", st)
    return st


def enabled(brain: Path) -> bool:
    return (Path(brain) / ".git").is_dir() and bool(config(brain).get("enabled"))


def held(brain: Path, wait: float):
    return lock.heldPath(home(brain) / "sync.lock", wait, LOCK_STALE)


def recordError(brain: Path, error: Exception) -> None:
    updateState(brain, lastError={"time": f"{datetime.now():%Y-%m-%d %H:%M}", "message": str(error)[:300]})


# ---------- git helpers ----------

def hasHead(brain: Path) -> bool:
    return git.ok(brain, "rev-parse", "--verify", "-q", "HEAD")


def remoteRef() -> str:
    return f"refs/remotes/{REMOTE}/{BRANCH}"


def hasRemoteBranch(brain: Path) -> bool:
    return git.ok(brain, "rev-parse", "--verify", "-q", remoteRef())


def ahead(brain: Path) -> int:
    """Local commits the remote does not have."""
    if not hasHead(brain):
        return 0
    spec = f"{remoteRef()}..HEAD" if hasRemoteBranch(brain) else "HEAD"
    return int(git.text(brain, "rev-list", "--count", spec) or 0)


def behind(brain: Path) -> int:
    if not hasRemoteBranch(brain):
        return 0
    spec = f"HEAD..{remoteRef()}" if hasHead(brain) else remoteRef()
    return int(git.text(brain, "rev-list", "--count", spec) or 0)


def message(cfg: dict) -> str:
    return f"{cfg['machine']} {datetime.now():%Y-%m-%d %H:%M}"


def commitLocal(brain: Path, cfg: dict) -> bool:
    """Commit every change as this machine's one pending commit (amends the pending one). True if anything changed."""
    git.run(brain, "add", "-A", author=cfg["machine"])
    if git.ok(brain, "diff", "--cached", "--quiet"):
        return False
    if ahead(brain) > 0:
        squash(brain, cfg, force=True)
    else:
        git.run(brain, "commit", "-q", "--no-verify", "-m", message(cfg), author=cfg["machine"])
    return True


def squash(brain: Path, cfg: dict, force: bool = False) -> None:
    """Make all pending local commits (and staged changes) one commit on top of the last common commit."""
    if not hasHead(brain):
        return
    if not hasRemoteBranch(brain):
        if force:
            git.run(brain, "commit", "-q", "--no-verify", "--amend", "-m", message(cfg), author=cfg["machine"])
        return
    if ahead(brain) <= 1 and not force:
        return
    base = git.text(brain, "merge-base", "HEAD", remoteRef())
    git.run(brain, "reset", "-q", "--soft", base)
    if not git.ok(brain, "diff", "--cached", "--quiet"):
        git.run(brain, "commit", "-q", "--no-verify", "-m", message(cfg), author=cfg["machine"])


def fetch(brain: Path, cfg: dict, timeout: float = git.NET_TIMEOUT) -> None:
    git.run(brain, "fetch", "-q", "--prune", REMOTE, f"+refs/heads/*:refs/remotes/{REMOTE}/*",
            f"+refs/brain/*:{SEEN}*", timeout=timeout, author=cfg["machine"])
    updateState(brain, lastFetch=time.time())


def conflictName(rel: str, machine: str, taken) -> str:
    path = Path(rel)
    stem, ext = (path.stem, path.suffix) if path.suffix else (path.name, "")
    base = f"{stem}.conflict-{machine}-{datetime.now():%Y-%m-%d}"
    name, n = f"{base}{ext}", 2
    while taken(str(path.with_name(name).as_posix())):
        name, n = f"{base}-{n}{ext}", n + 1
    return path.with_name(name).as_posix()


def stageBlob(brain: Path, stage: int, rel: str) -> bytes | None:
    out = git.run(brain, "show", f":{stage}:{rel}", check=False)
    return out.stdout if out.returncode == 0 else None


def resolveConflicts(brain: Path, cfg: dict) -> list[str]:
    """During a rebase of our pending commit onto the remote: stage 2 is the remote, stage 3 is ours.
    Ours stays in place; the remote's version goes next to it as a conflict copy. A delete never wins over an edit."""
    copies = []
    names = git.text(brain, "diff", "--name-only", "--diff-filter=U", "-z").split("\0")
    other = git.text(brain, "log", "-1", "--format=%an", remoteRef(), check=False) or "remote"
    other = "".join(re.findall(r"[A-Za-z0-9]+", other)) or "remote"
    for rel in [n for n in names if n]:
        remote, ours = stageBlob(brain, 2, rel), stageBlob(brain, 3, rel)
        target = brain / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        keep = ours if ours is not None else remote
        if keep is not None:
            target.write_bytes(keep)
            git.run(brain, "add", "--", rel)
        if ours is not None and remote is not None and remote != ours:
            copy = conflictName(rel, other, lambda p: (brain / p).exists())
            (brain / copy).write_bytes(remote)
            git.run(brain, "add", "--", copy)
            copies.append(copy)
    return copies


def rebase(brain: Path, cfg: dict) -> tuple[int, list[str]]:
    """Bring the remote's commits under our pending one. Returns (commits taken from the remote, conflict copies)."""
    if not hasRemoteBranch(brain):
        return 0, []
    new = behind(brain)
    if new == 0:
        return 0, []
    if not hasHead(brain) or git.ok(brain, "merge-base", "--is-ancestor", "HEAD", remoteRef()):
        git.run(brain, "merge", "-q", "--ff-only", "--autostash", remoteRef(), author=cfg["machine"])
        return new, []
    squash(brain, cfg)
    copies: list[str] = []
    marker = home(brain) / REBASE_MARK
    marker.write_bytes(b"")  # a rebase of ours: recoverLeftovers may undo it if this process is killed midway
    try:
        return rebaseMarked(brain, cfg, new, copies)
    finally:
        marker.unlink(missing_ok=True)


def rebaseMarked(brain: Path, cfg: dict, new: int, copies: list[str]) -> tuple[int, list[str]]:
    out = git.run(brain, "rebase", "-q", "--autostash", remoteRef(), check=False, author=cfg["machine"])
    for _ in range(10):
        if out.returncode == 0:
            break
        if not (Path(brain) / ".git" / "rebase-merge").is_dir() and not (Path(brain) / ".git" / "rebase-apply").is_dir():
            raise SyncError("rebase failed: " + out.stderr.decode("utf-8", "replace").strip()[-200:])
        copies += resolveConflicts(brain, cfg)
        out = git.run(brain, "-c", "core.editor=true", "rebase", "--continue", check=False, author=cfg["machine"])
        if out.returncode != 0 and b"nothing to commit" in out.stdout + out.stderr:
            out = git.run(brain, "rebase", "--skip", check=False, author=cfg["machine"])
    else:
        git.run(brain, "rebase", "--abort", check=False)
        raise SyncError("rebase did not finish; it was undone, nothing changed")
    if out.returncode != 0:
        git.run(brain, "rebase", "--abort", check=False)
        raise SyncError("rebase did not finish; it was undone, nothing changed")
    if copies:
        st = state(brain)
        updateState(brain, conflicts=sorted(set(st.get("conflicts", [])) | set(copies)))
    return new, copies


def pushNow(brain: Path, cfg: dict) -> bool:
    """Push the pending commit; on a rejected push (the remote moved) fetch, rebase and try again. True if pushed."""
    for _ in range(3):
        squash(brain, cfg)
        if ahead(brain) == 0:
            return False
        out = git.run(brain, "push", "-q", REMOTE, f"HEAD:refs/heads/{BRANCH}", check=False, timeout=git.NET_TIMEOUT,
                      author=cfg["machine"])
        if out.returncode == 0:
            git.run(brain, "update-ref", remoteRef(), "HEAD")
            updateState(brain, lastPush=time.time())
            return True
        err = out.stderr.decode("utf-8", "replace")
        if "rejected" not in err and "fetch first" not in err and "non-fast-forward" not in err:
            raise SyncError("push failed: " + (err.strip().splitlines() or ["?"])[-1])
        fetch(brain, cfg)
        rebase(brain, cfg)
    raise SyncError("push rejected 3 times (the other machine keeps pushing); try again")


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
    out = git.run(brain, "push", "-q", "--no-verify", REMOTE, f"{sha}:{ref}", check=False, timeout=git.NET_TIMEOUT)
    return out.returncode == 0


def publishStatus(brain: Path, cfg: dict) -> None:
    """Write this machine's status ref (outside main history: one ref overwritten each time)."""
    st = state(brain)
    info = {"machine": cfg["machine"], "mode": cfg["mode"], "intervalMinutes": cfg["intervalMinutes"],
            "lastSync": round(lastGood(st))}
    last = st.get("lastDrive") or {}
    if cfg.get("drive") and last:  # the other machines show (and warn about) this machine's Drive backup
        info["drive"] = {"time": last.get("time"), "stamp": last.get("stamp"), "ok": bool(last.get("ok"))}
    sha = git.text(brain, "commit-tree", git.EMPTY_TREE, "-m", json.dumps(info), author=cfg["machine"])
    branch = f"refs/heads/{STATUS_BRANCH}{cfg['machine']}"
    ok = pushRef(brain, "+" + sha, branch if st.get("statusBranch") else f"{STATUS_REF}{cfg['machine']}")
    if not ok and not st.get("statusBranch"):
        ok = pushRef(brain, "+" + sha, branch)
        if ok:
            updateState(brain, statusBranch=True)
    if not ok:
        raise SyncError("status push failed")
    if not st.get("oldPresenceGone"):  # the presence ref of 0.13 and before: deleted once (a missing ref is fine)
        for prefix in OLD_PRESENCE:
            pushRef(brain, "", f"{prefix}{cfg['machine']}")
    updateState(brain, lastStatus=time.time(), statusDrive=last.get("stamp"), statusMode=cfg["mode"],
                oldPresenceGone=True)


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
                              "stamp": float(drive["stamp"]) if isinstance(drive.get("stamp"), (int, float)) else 0.0}
        if entry["machine"] not in found or last > found[entry["machine"]]["lastSync"]:
            found[entry["machine"]] = entry
    return sorted(found.values(), key=lambda e: e["machine"])


def warnings(brain: Path, now: float | None = None, others: list[dict] | None = None,
             serviceCheck: bool = True) -> list[dict]:
    """What is wrong with sync, for session start, the web page and brain doctor: [{kind, machine, text, ...}].
    kind: service (should run here and does not), self (this machine's last good turn is old), other (another
    machine's), drive (backup failed, or old on a machine that syncs by itself)."""
    now = now or time.time()
    cfg, st = config(brain), state(brain)
    if not enabled(brain):
        return []
    found = []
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
    drives = [(cfg["machine"], cfg["mode"], st.get("lastDrive") or {})] if cfg.get("drive") else []
    drives += [(o["machine"], o["mode"], o["drive"]) for o in others if o.get("drive")]
    for machine, mode, last in drives:
        if last and not last.get("ok", True):
            found.append({"kind": "drive", "machine": machine, "failed": True, "time": last.get("time"),
                          "text": f"brain sync: Drive backup on {machine} failed {last.get('time')}"})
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
    mergeLines(brain / ".gitattributes", UNION_LINES)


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
    if hasRemoteBranch(brain) and (not hasHead(brain) or not git.ok(brain, "merge-base", remoteRef(), "HEAD")):
        raise SyncError(f"{remote} already holds another brain. Use an empty repo, or on this machine clone it "
                        "(git clone <remote> <folder>, then brain setup and brain sync on there)")
    cfg["enabled"] = True
    saveConfig(brain, cfg)
    updateState(brain, enabledAt=time.time())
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

def turnLocked(brain: Path, cfg: dict, timeout: float = git.NET_TIMEOUT) -> tuple[int, bool, list[str]]:
    """One turn, the lock already held: commit local work, pull, push; refresh the status ref when due.
    Returns (change sets pulled, pushed, conflict copies)."""
    recoverLeftovers(brain)
    commitLocal(brain, cfg)
    fetch(brain, cfg, timeout)
    new, copies = rebase(brain, cfg)
    pushed = pushNow(brain, cfg)
    now = time.time()
    updateState(brain, lastSync=now, lastError=None)
    if statusDue(cfg, state(brain), now):
        try:
            publishStatus(brain, cfg)
        except (GitError, SyncError) as e:  # the sync itself went fine
            recordError(brain, e)
    return new, pushed, copies


def recoverLeftovers(brain: Path) -> None:
    """With the sync lock held: a git step killed midway (machine off, systemctl stop) leaves a rebase in progress
    or an index.lock, and every later turn would fail. A rebase in progress with our marker (.git/brain/rebasing)
    is a leftover of ours: undo it (the pending commit is kept); one without it is the user's own and stays.
    An index.lock older than 10 min is a leftover too."""
    g = Path(brain) / ".git"
    index = g / "index.lock"
    try:  # first: the abort below needs the index
        if time.time() - index.stat().st_mtime > 600:
            index.unlink()
    except OSError:
        pass
    marker = home(brain) / REBASE_MARK
    if marker.exists():
        if (g / "rebase-merge").is_dir() or (g / "rebase-apply").is_dir():
            git.run(brain, "rebase", "--abort", check=False)
        marker.unlink(missing_ok=True)


def syncNow(brain: Path) -> dict:
    """brain sync now: one turn; waits for a running sync."""
    cfg = config(brain)
    with held(brain, 60):
        new, pushed, copies = turnLocked(brain, cfg)
    return {"pulled": new, "pushed": pushed, "conflicts": copies}


def pull(brain: Path, timeout: float) -> tuple[int, list[str]]:
    cfg = config(brain)
    recoverLeftovers(brain)
    commitLocal(brain, cfg)  # the tree is clean before the rebase (autostash covers a write in between)
    fetch(brain, cfg, timeout)
    return rebase(brain, cfg)


def tick(brain: Path) -> str:
    """One turn of the background service (or of `brain sync tick` from cron), then the Drive backup when due.
    Skips when a sync is running. Returns off, busy, ok, pushed or error: <message>."""
    cfg = config(brain)
    if not enabled(brain) or cfg["mode"] == "manual":
        return "off"
    try:
        with held(brain, 0):
            _, pushed, _ = turnLocked(brain, cfg)
    except lock.Busy:
        return "busy"
    except (GitError, SyncError) as e:
        recordError(brain, e)
        return f"error: {e}"
    from sync import drive  # noqa: PLC0415 (only when a turn really ran)
    drive.daily(brain)
    return "pushed" if pushed else "ok"


def status(brain: Path) -> dict:
    cfg, st = config(brain), state(brain)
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
