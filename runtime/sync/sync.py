"""Git sync of the brain with one remote (a private GitHub repo): optional, off until `brain sync init` / `on`.

How it stays safe with two machines (PC and server) writing at the same time (brainDev README, sync section):
1. pull before write: SessionStart pulls before the agent writes anything (sync/hooks.py).
2. push is compare-and-swap: the remote takes a push only if it did not move; else fetch, rebase, retry.
3. a merge never blocks and never loses data: plans/ and diary/ merge item by item (sync/merge.py); any other
   conflict keeps this machine's version in place and saves the other side's version next to it as
   `<name>.conflict-<machine>-YYYY-MM-DD<ext>` (brain doctor lists it). A note one side trashed and the other
   changed stays; one side moved and the other changed goes to the new place with the change (movedTo).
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
  config.json  enabled, mode, intervalMinutes, machine, drive, service (the background service is installed);
               config.backup.json is its last good copy, used when a power cut broke the file
  state.json   last good turn / fetch / push, last error, last Drive backup, the service's pid and heartbeat
  sync.lock    the lock
"""

import json
import os
import re
import shutil
import socket
import time
from datetime import datetime
from pathlib import Path

from core import fsUtil, lock
from sync import git, merge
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
SEEN = "refs/brainSeen/"
CONFIG_BACKUP = "config.backup.json"
LATE = "lateEdits"  # .git/brain/: notes written while a killed rebase was open
REBASE_MARK = "rebasing"  # .git/brain/: a sync rebase is running (or was killed midway)
FAILS = 3                  # failed turns in a row: a warning, without waiting for STALE
MAX_FILE = 95 * 1024 * 1024  # GitHub refuses a push with a file over 100 MB, and then every later one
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
    if state(brain).get("tooBig"):
        leaveOutBig(brain)  # one that got smaller or went away counts again
    if big := [f":(literal){rel}" for rel in state(brain).get("tooBig", [])]:  # in the repo since it was small: not ignored
        big = [f":(exclude,literal){rel}" for rel in git.text(brain, "ls-files", "-z", "--", *big).split("\0") if rel]
    git.run(brain, "add", "-A", "--", ".", *big, author=cfg["machine"])
    leaveOutBig(brain)
    if git.ok(brain, "diff", "--cached", "--quiet"):
        return False
    if ahead(brain) > 0:
        squash(brain, cfg, force=True)
    else:
        git.run(brain, "commit", "-q", "--no-verify", "-m", message(cfg), author=cfg["machine"])
    return True


def leaveOutBig(brain: Path) -> None:
    """A staged file over MAX_FILE stays on this machine (and is warned about): GitHub would refuse every push."""
    exclude = Path(brain) / ".git" / "info" / "exclude"
    st = state(brain)
    old = [rel for rel in st.get("tooBig", []) if isinstance(rel, str)]
    big = [rel for rel in old if sizeOf(Path(brain) / rel) > MAX_FILE]
    names = git.text(brain, "diff", "--cached", "--name-only", "--no-renames", "--diff-filter=AM", "-z").split("\0")
    for rel in [n for n in names if n and sizeOf(Path(brain) / n) > MAX_FILE]:
        git.run(brain, "reset", "-q", "--", rel) if hasHead(brain) else git.run(brain, "rm", "-q", "--cached", "--", rel)
        big += [rel] if rel not in big else []
    if big == old:
        return
    line = lambda rel: "/" + re.sub(r"([\\*?\[\]!# ])", r"\\\1", rel)  # noqa: E731
    text = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
    gone = {line(rel) for rel in old if rel not in big}
    kept = [x for x in text.splitlines() if x not in gone]
    kept += [line(rel) for rel in big if line(rel) not in kept]  # not staged (and hashed) again every minute
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_bytes(("\n".join(kept) + "\n").encode("utf-8"))
    updateState(brain, tooBig=big)


def sizeOf(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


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


def saveCopy(brain: Path, rel: str, machine: str, data: bytes) -> str:
    copy = conflictName(rel, machine, lambda p: (brain / p).exists())
    (brain / copy).parent.mkdir(parents=True, exist_ok=True)
    (brain / copy).write_bytes(data)
    git.run(brain, "add", "--", copy)
    return copy


def remoteMachine(brain: Path) -> str:
    name = git.text(brain, "log", "-1", "--format=%an", remoteRef(), check=False)
    return "".join(re.findall(r"[A-Za-z0-9]+", name)) or "remote"


def movedTo(brain: Path, rel: str, base: bytes) -> str | None:
    """Where the side that no longer has rel moved it: a note of the same name (names are unique in a brain) that was
    not there before and holds at least half of its lines. A move to trash/ is a delete. Never from private/ to elsewhere:
    the text would be shown to agents."""
    lines = {x.strip() for x in base.splitlines() if x.strip()}
    name = rel.rsplit("/", 1)[-1]
    before = set(git.text(brain, "ls-tree", "-r", "-z", "--name-only", "REBASE_HEAD^", check=False).split("\0"))
    now = git.text(brain, "ls-files", "-z").split("\0")
    found = {n for n in now if n.rsplit("/", 1)[-1] == name and n != rel and n not in before and not n.startswith("trash/")
             and (fsUtil.isPrivate(n) or not fsUtil.isPrivate(rel))}
    found = {n for n in found if (brain / n).is_file()
             and 2 * len(lines & {x.strip() for x in (brain / n).read_bytes().splitlines()}) >= len(lines)}
    return found.pop() if len(found) == 1 else None


def resolveConflicts(brain: Path, cfg: dict) -> list[str]:
    """During a rebase of our pending commit onto the remote: stage 1 is the common version, 2 the remote, 3 ours.
    What cannot be put together (sync/merge.py) keeps ours in place, the remote's version goes next to it as a
    conflict copy. A delete never wins over an edit."""
    copies = []
    names = git.text(brain, "diff", "--name-only", "--diff-filter=U", "-z").split("\0")
    other = remoteMachine(brain)
    for rel in [n for n in names if n]:
        base, remote, ours = (stageBlob(brain, stage, rel) for stage in (1, 2, 3))
        target = brain / rel
        if remote is None and ours is None:  # gone on both sides
            git.run(brain, "rm", "-q", "--cached", "--ignore-unmatch", "--", rel)
            continue
        if remote is None or ours is None:
            edited = ours if ours is not None else remote
            place = movedTo(brain, rel, base) if base is not None else None
            if place is None:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(edited)
                git.run(brain, "add", "--", rel)
                continue
            text, left = merge.combine(place, base, (brain / place).read_bytes(), edited)  # the edit follows the move
            (brain / place).write_bytes(text)
            git.run(brain, "add", "--", place)
            git.run(brain, "rm", "-q", "-f", "--cached", "--ignore-unmatch", "--", rel)
            target.unlink(missing_ok=True)
            if left is not None:
                copies.append(saveCopy(brain, place, other if ours is None else cfg["machine"], left))
            continue
        text, left = merge.combine(rel, base, ours, remote)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text)
        git.run(brain, "add", "--", rel)
        if left is not None:
            copies.append(saveCopy(brain, rel, other, left))
    return copies


def rebase(brain: Path, cfg: dict) -> tuple[int, list[str]]:
    """Bring the remote's commits under our pending one. Returns (commits taken from the remote, conflict copies)."""
    if not hasRemoteBranch(brain):
        return 0, []
    new = behind(brain)
    if new == 0:
        return 0, []
    from undo import journal  # noqa: PLC0415
    with journal.others(brain, "sync"):  # the other machine's changes are no session's work
        return takeIn(brain, cfg, new)


def takeIn(brain: Path, cfg: dict, new: int) -> tuple[int, list[str]]:
    commitLocal(brain, cfg)  # what was written while the network was asked
    if not hasHead(brain) or git.ok(brain, "merge-base", "--is-ancestor", "HEAD", remoteRef()):
        git.run(brain, "merge", "-q", "--ff-only", "--autostash", remoteRef(), author=cfg["machine"])
        return new, unstash(brain, cfg)
    squash(brain, cfg)
    copies: list[str] = []
    marker = home(brain) / REBASE_MARK
    marker.write_bytes(b"")  # a rebase of ours: recoverLeftovers may undo it if this process is killed midway
    try:
        return rebaseMarked(brain, cfg, new, copies)
    finally:
        marker.unlink(missing_ok=True)


def unstash(brain: Path, cfg: dict) -> list[str]:
    """A note written during a merge step that git could not put back by itself: git left it in the stash as
    "autostash". Put it back here. Returns conflict copies."""
    if git.text(brain, "stash", "list", "-1", "--format=%gs", check=False) != "autostash":
        return []
    copies = []
    for rel in git.text(brain, "diff", "--name-only", "--no-renames", "--diff-filter=AM", "-z", "stash^1", "stash").split("\0"):
        if not rel:
            continue
        mine = git.run(brain, "show", f"stash:{rel}").stdout
        was = git.run(brain, "show", f"stash^1:{rel}", check=False)
        now = git.run(brain, "show", f"HEAD:{rel}", check=False)
        text, left = merge.combine(rel, was.stdout if was.returncode == 0 else None, mine,
                                   now.stdout if now.returncode == 0 else mine)
        (brain / rel).parent.mkdir(parents=True, exist_ok=True)
        (brain / rel).write_bytes(text)
        git.run(brain, "add", "--", rel)
        if left is not None:
            copies.append(saveCopy(brain, rel, remoteMachine(brain), left))
    git.run(brain, "stash", "drop", "-q")
    return copies


def stuck(brain: Path) -> str:
    names = [n for n in git.text(brain, "diff", "--name-only", "--diff-filter=U", "-z", check=False).split("\0") if n]
    return f" (stuck on: {', '.join(names[:3])}{' ...' if len(names) > 3 else ''})" if names else ""


def rebaseMarked(brain: Path, cfg: dict, new: int, copies: list[str]) -> tuple[int, list[str]]:
    # recursive + no-renames: git before 2.50 (Debian, Ubuntu servers) follows renames whatever merge.renames says
    out = git.run(brain, "rebase", "-q", "-s", "recursive", "-Xno-renames", "--autostash", remoteRef(), check=False, author=cfg["machine"])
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
        names = stuck(brain)
        git.run(brain, "rebase", "--abort", check=False)
        raise SyncError(f"rebase did not finish{names}; it was undone, nothing changed")
    if out.returncode != 0:
        names = stuck(brain)
        git.run(brain, "rebase", "--abort", check=False)
        raise SyncError(f"rebase did not finish{names}; it was undone, nothing changed")
    copies += unstash(brain, cfg)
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
        if "GH0" in err or "hook declined" in err or "exceeds" in err:  # refused for its content: trying again is no use
            said = [x.removeprefix("remote:").strip() for x in err.splitlines() if x.startswith("remote:")]
            raise SyncError("the remote refused the push: " + " ".join(x for x in said if x)[:240])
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
    for rel in [r for r in st.get("tooBig", []) if (Path(brain) / r).is_file()]:
        found.append({"kind": "big", "machine": cfg["machine"], "path": rel,
                      "text": f"brain sync: {rel} is over 95 MB, GitHub takes no such file; it stays only on this machine"})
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

def turnLocked(brain: Path, cfg: dict, timeout: float = git.NET_TIMEOUT) -> tuple[int, bool, list[str]]:
    """One turn, the lock already held: commit local work, pull, push; refresh the status ref when due.
    Returns (change sets pulled, pushed, conflict copies)."""
    recoverLeftovers(brain)
    commitLocal(brain, cfg)
    fetch(brain, cfg, timeout)
    new, copies = rebase(brain, cfg)
    pushed = pushNow(brain, cfg)
    now = time.time()
    updateState(brain, lastSync=now, lastError=None, failures=0)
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
            saveLateEdits(brain)
            git.run(brain, "rebase", "--abort", check=False)
            if (g / "rebase-merge").is_dir() or (g / "rebase-apply").is_dir():
                raise SyncError("a half-done merge could not be undone; look at `git status` in the brain")
        putLateEdits(brain)
        marker.unlink(missing_ok=True)


def saveLateEdits(brain: Path) -> None:
    """The user went on writing while a killed rebase was still open (the machine went off mid-turn): undoing it would
    throw those notes away. Keep them in .git/brain/lateEdits/ first; only what git itself did not write counts."""
    orig = git.text(brain, "rev-parse", "-q", "--verify", "ORIG_HEAD", check=False)
    for d in ("rebase-merge", "rebase-apply"):
        head = Path(brain) / ".git" / d / "orig-head"
        if head.is_file():
            orig = head.read_text(encoding="utf-8").strip()
    unmerged = {n for n in git.text(brain, "diff", "--name-only", "--diff-filter=U", "-z").split("\0") if n}
    changed = {n for n in git.text(brain, "diff", "--name-only", "--no-renames", "--diff-filter=AMU", "-z").split("\0") if n}
    for rel in changed | unmerged:
        path = Path(brain) / rel
        if not path.is_file():
            continue
        now = path.read_bytes()
        known = [git.run(brain, "show", f"{rev}:{rel}", check=False) for rev in (orig, remoteRef())]
        if any(k.returncode == 0 and k.stdout == now for k in known):
            continue
        if rel in unmerged:
            base, remote, ours = (stageBlob(brain, stage, rel) for stage in (1, 2, 3))
            if remote is not None and ours is not None and merge.sameButMarkers(now, merge.byLine(base or b"", remote, ours)[0]):
                continue  # git's own half-done text
        kept = home(brain) / LATE / rel
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(now)


def putLateEdits(brain: Path) -> None:
    """Put the notes saveLateEdits kept back in place (also after a second power cut in between)."""
    root = home(brain) / LATE
    if not root.is_dir():
        return
    for f in [f for f in root.rglob("*") if f.is_file()]:
        target = Path(brain) / f.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        if any(x.startswith(merge.MARKERS[0]) for x in f.read_bytes().split(b"\n")):  # written between conflict marks
            saveCopy(Path(brain), f.relative_to(root).as_posix(), "unfinished", f.read_bytes())
        else:
            target.write_bytes(f.read_bytes())
    shutil.rmtree(root)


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
        result = "pushed" if pushed else "ok"
    except lock.Busy:
        return "busy"
    except (GitError, SyncError, OSError) as e:
        recordError(brain, e)
        updateState(brain, failures=int(state(brain).get("failures") or 0) + 1)
        result = f"error: {e}"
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
