"""Git sync of the brain with one remote (a private GitHub repo): optional, off until `brain sync init` / `on`.

How it stays safe with two machines (PC and server) writing at the same time (brainDev README, sync section):
1. pull before write: SessionStart pulls before the agent writes anything (sync/hooks.py).
2. push is compare-and-swap: the remote takes a push only if it did not move; else fetch, rebase, retry.
3. a merge never blocks and never loses data: append-only folders merge line by line (.gitattributes
   merge=union); any other conflict keeps this machine's version in place and saves the other side's
   version next to it as `<name>.conflict-<machine>-YYYY-MM-DD<ext>` (brain doctor lists it).
4. one git operation at a time per clone: file lock in .git/brain/.
Local work is one pending commit, amended after each answer and pushed as one commit (small history).
Presence: each machine keeps a ref refs/brain/presence/<machine> (outside main history) saying it is active;
when the other machine is active, both push after every answer (live).

Per-clone files in .git/brain/ (never synced, never lost with the disposable data folder):
  config.json  enabled, mode (auto|live|manual), machine, idleMinutes, drive
  state.json   last activity / fetch / push, presence seen, last error, last Drive backup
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
MODES = ("auto", "live", "manual")
DEFAULT_IDLE = 60          # minutes without a message before an auto push
PRESENCE_STALE = 20 * 60   # seconds: an older presence is no longer "active"
PRESENCE_EVERY = 5 * 60    # seconds between presence refreshes of an active machine
FETCH_EVERY = 2 * 60       # auto mode: a prompt fetches if the last fetch is older
LIVE_FRESH = 5 * 60        # seconds the seen presence of the other machine is trusted without a new fetch
LOCK_STALE = 900
PRESENCE_REF = "refs/brain/presence/"
PRESENCE_BRANCH = "brainPresence-"  # fallback when a remote refuses refs outside heads/tags
SEEN = "refs/brainSeen/"
UNION_LINES = ["diary/** merge=union", "plans/** merge=union"]  # append-only notes: both sides' lines are kept
IGNORE_LINES = [".claude/settings.json", ".claude/settings.local.json", ".codex/hooks.json", ".agents/hooks.json",
                ".obsidian/workspace*.json", "__pycache__/", ".bt*.tmp"]  # machine-local or temporary files
CONFLICT = re.compile(r"\.conflict-[A-Za-z0-9]+-\d{4}-\d{2}-\d{2}(?:-\d+)?(?=\.[^.]+$|$)")


class SyncError(Exception):
    """A sync step failed; the brain is unchanged or consistent (nothing half-merged is left)."""


# ---------- config and state ----------

def home(brain: Path) -> Path:
    return Path(brain) / ".git" / "brain"


def machineName() -> str:
    """Host name as a camelCase-ish token for refs and file names (letters and digits only)."""
    parts = re.findall(r"[A-Za-z0-9]+", socket.gethostname()) or ["machine"]
    return parts[0].lower() + "".join(p.capitalize() for p in parts[1:])


def readJson(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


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
    cfg = {"enabled": False, "mode": "auto", "machine": machineName(), "idleMinutes": DEFAULT_IDLE, "drive": ""}
    cfg.update(readJson(home(brain) / "config.json"))
    if cfg["mode"] not in MODES:
        cfg["mode"] = "auto"
    return cfg


def saveConfig(brain: Path, cfg: dict) -> None:
    writeJson(home(brain) / "config.json", cfg)


def state(brain: Path) -> dict:
    return readJson(home(brain) / "state.json")


def updateState(brain: Path, **values) -> dict:
    st = state(brain)
    st.update(values)
    writeJson(home(brain) / "state.json", st)
    return st


def enabled(brain: Path) -> bool:
    return (Path(brain) / ".git").is_dir() and bool(config(brain).get("enabled"))


def held(brain: Path, wait: float):
    return lock.heldPath(home(brain) / "sync.lock", wait, LOCK_STALE)


def recordError(brain: Path, error: Exception) -> None:
    updateState(brain, lastError={"time": f"{datetime.now():%Y-%m-%d %H:%M}", "message": str(error)[:300]})


def markActivity(brain: Path) -> None:
    updateState(brain, lastActivity=time.time())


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
            updateState(brain, lastPush=time.time(), pushSoon=False)
            return True
        err = out.stderr.decode("utf-8", "replace")
        if "rejected" not in err and "fetch first" not in err and "non-fast-forward" not in err:
            raise SyncError("push failed: " + (err.strip().splitlines() or ["?"])[-1])
        fetch(brain, cfg)
        rebase(brain, cfg)
    raise SyncError("push rejected 3 times (the other machine keeps pushing); try again")


# ---------- presence ----------

def setPresence(brain: Path, cfg: dict, active: bool) -> None:
    """Publish whether this machine is active (outside main history: a ref overwritten each time)."""
    st = state(brain)
    info = {"machine": cfg["machine"], "active": active, "pending": ahead(brain) > 0,
            "lastActivity": st.get("lastActivity", 0)}
    last = st.get("lastDrive") or {}
    if cfg.get("drive") and last:  # the other machines' pages show this machine's last Drive copy
        info["drive"] = {"time": last.get("time"), "ok": bool(last.get("ok"))}
    sha = git.text(brain, "commit-tree", git.EMPTY_TREE, "-m", json.dumps(info), author=cfg["machine"])
    ref = (f"refs/heads/{PRESENCE_BRANCH}{cfg['machine']}" if st.get("presenceBranch")
           else f"{PRESENCE_REF}{cfg['machine']}")
    out = git.run(brain, "push", "-q", "--no-verify", REMOTE, f"+{sha}:{ref}", check=False, timeout=git.NET_TIMEOUT)
    if out.returncode != 0 and not st.get("presenceBranch"):
        ref = f"refs/heads/{PRESENCE_BRANCH}{cfg['machine']}"
        out = git.run(brain, "push", "-q", "--no-verify", REMOTE, f"+{sha}:{ref}", check=False, timeout=git.NET_TIMEOUT)
        if out.returncode == 0:
            updateState(brain, presenceBranch=True)
    if out.returncode != 0:
        raise SyncError("presence push failed: " + out.stderr.decode("utf-8", "replace").strip()[-200:])
    updateState(brain, lastPresence=time.time(), presenceActive=active, presenceDrive=last.get("stamp"))


def presences(brain: Path, cfg: dict, now: float | None = None) -> list[dict]:
    """Other machines' presence as last fetched: machine, active (fresh and active), minutes since activity."""
    now = now or time.time()
    out = git.text(brain, "for-each-ref", "--format=%(committerdate:unix) %(contents:subject)",
                   f"{SEEN}presence/", f"refs/remotes/{REMOTE}/{PRESENCE_BRANCH}*", check=False)
    found = {}
    for line in out.splitlines():
        stamp, _, subject = line.partition(" ")
        try:
            info = json.loads(subject)
            when = int(stamp)
        except ValueError:
            continue
        if not isinstance(info, dict) or info.get("machine") in (None, cfg["machine"]):
            continue
        fresh = now - when < PRESENCE_STALE
        last = info.get("lastActivity") or when
        entry = {"machine": str(info["machine"]), "active": bool(info.get("active")) and fresh,
                 "pending": bool(info.get("pending")), "minutesAgo": max(0, int((now - float(last)) // 60))}
        drive = info.get("drive")
        if isinstance(drive, dict) and isinstance(drive.get("time"), str):
            entry["drive"] = {"time": drive["time"][:16], "ok": bool(drive.get("ok"))}
        if entry["machine"] not in found or entry["active"]:
            found[entry["machine"]] = entry
    return list(found.values())


def otherActive(brain: Path, cfg: dict) -> list[dict]:
    return [p for p in presences(brain, cfg) if p["active"]]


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
    return cfg["machine"]


def turnOff(brain: Path) -> None:
    cfg = config(brain)
    cfg["enabled"] = False
    saveConfig(brain, cfg)


# ---------- the operations ----------

def syncNow(brain: Path) -> dict:
    """brain sync: commit, fetch, rebase, push, presence. Waits for a running sync."""
    cfg = config(brain)
    with held(brain, 60):
        commitLocal(brain, cfg)
        fetch(brain, cfg)
        new, copies = rebase(brain, cfg)
        pushed = pushNow(brain, cfg)
        try:
            setPresence(brain, cfg, time.time() - state(brain).get("lastActivity", 0) < PRESENCE_STALE)
        except (GitError, SyncError):
            pass
    updateState(brain, lastError=None)
    return {"pulled": new, "pushed": pushed, "conflicts": copies}


def pull(brain: Path, timeout: float) -> tuple[int, list[str]]:
    cfg = config(brain)
    commitLocal(brain, cfg)  # the tree is clean before the rebase (autostash covers a write in between)
    fetch(brain, cfg, timeout)
    return rebase(brain, cfg)


def tick(brain: Path, now: float | None = None) -> str:
    """Scheduler job: pull; push when idle (idleMinutes), when the other machine is active, or after a web write;
    refresh this machine's presence; daily Drive backup when set. Skips when a sync is running."""
    cfg = config(brain)
    if not enabled(brain) or cfg["mode"] == "manual":
        return "off"
    now = now or time.time()
    try:
        with held(brain, 0):
            pull(brain, git.NET_TIMEOUT)
            st = state(brain)
            idle = now - st.get("lastActivity", 0) >= float(cfg["idleMinutes"]) * 60
            other = otherActive(brain, cfg)
            pushed = False
            if ahead(brain) and (idle or other or st.get("pushSoon") or cfg["mode"] == "live"):
                pushed = pushNow(brain, cfg)
            active = now - st.get("lastActivity", 0) < PRESENCE_STALE
            newDrive = bool(cfg.get("drive")) and (st.get("lastDrive") or {}).get("stamp") != st.get("presenceDrive")
            if active != bool(st.get("presenceActive")) or newDrive \
                    or (active and now - st.get("lastPresence", 0) > PRESENCE_EVERY):
                setPresence(brain, cfg, active)
        updateState(brain, lastTick=now, lastError=None)
    except lock.Busy:
        return "busy"
    except (GitError, SyncError) as e:
        recordError(brain, e)
        return f"error: {e}"
    from sync import drive  # noqa: PLC0415 (only when a tick really runs)
    drive.daily(brain)
    return "pushed" if pushed else "ok"


def status(brain: Path) -> dict:
    cfg, st = config(brain), state(brain)
    out = {"enabled": enabled(brain), "mode": cfg["mode"], "machine": cfg["machine"], "idleMinutes": cfg["idleMinutes"],
           "drive": cfg.get("drive") or "", "lastFetch": st.get("lastFetch"), "lastPush": st.get("lastPush"),
           "lastActivity": st.get("lastActivity"), "lastError": st.get("lastError"), "lastDrive": st.get("lastDrive"),
           "conflicts": [c for c in st.get("conflicts", []) if (Path(brain) / c).exists()]}
    if (Path(brain) / ".git").is_dir():
        try:
            out.update(pending=ahead(brain), behind=behind(brain), others=presences(brain, cfg),
                       remote=git.text(brain, "remote", "get-url", REMOTE, check=False))
        except GitError as e:
            out["gitError"] = str(e)
    return out
