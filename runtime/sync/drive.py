"""Google Drive (or any rclone remote) copy of the brain: optional, off until `brain sync drive set <remote:path>`.

  test(brain)  can rclone reach the remote, and what would a backup change (dry run; changes nothing)
  now(brain)   rclone sync brain -> remote; files deleted or changed there first go to <path>Old/<stamp>/
  daily(brain) after a sync turn: when due, now() in a background process (a backup can take minutes)
  check(brain) is the copy whole: rclone compares it with the brain; what changed here since the last good backup is no error
Daily at 04:00 (this machine's clock; decision 2026-12-21): the first turn after 04:00 backs up; a failure is
tried again every hour; the next day starts again at 04:00 (a late or retried backup does not move it).
The remote must name a folder (`gdrive:brain`, never a bare `gdrive:`): rclone sync makes the target match the brain. So
the first backup to a folder looks into it: one that holds anything but a brain is refused (checkFolder).
Only fixed commands run; nothing from the web page reaches the command line except the saved remote.
Why a backup failed is told on every machine: the shared status holds only a word of REASONS, never rclone's own text (it may name
notes).
"""

import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

from core import fsUtil, lock, programs
from sync import git, sync, tree

EXCLUDES = [".git/brain/**", "**/__pycache__/**", ".bt*.tmp"]
TEST_TIMEOUT = 120
BACKUP_TIMEOUT = 3600
AT_HOUR = 4    # the daily backup is due from 04:00
RETRY = 3600  # a failed daily backup is tried again after an hour
RUNNING = 3600  # seconds a driveRunning mark is trusted (a killed backup must not block forever)
REMOTE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_ .-]*:[^\s].*$")
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_ .-]{0,60}:")  # the remote alone
ABOUT = re.compile(r"^.*?\b(?:ERROR|NOTICE|CRITICAL) *: .*?: ")  # rclone: <time> <level> : <file>: <what>
SAID = 300  # characters of rclone's words that are kept
REASONS = {  # a word for it: (how rclone or brain says it, what it means and what to do; {there}: " there" on another machine)
    "login": (r"invalid_grant|no refresh token|empty token found", "Google login expired, run `rclone config reconnect {remote}`{there}"),
    "full": (r"storageQuotaExceeded|storage quota|insufficient storage|no space left", "the Drive is full, make room in it"),
    "limit": (r"LimitExceeded|quotaExceeded", "Google takes no more for now, the next try comes by itself"),
    "offline": (r"no such host|dial tcp|network is unreachable|connection re(?:set|fused)|(?:i/o|handshake) timeout|"
                r"timeout awaiting|Client\.Timeout|deadline exceeded", "no connection to Drive, the next try comes by itself"),
    "remote": (r"didn't find section in config file", "rclone does not know {remote}{there}, run `rclone config`{there}"),
    "rclone": (r"rclone is not installed", "rclone is not installed{there} (https://rclone.org/install/)"),
    "folder": (r"holds other files", "the folder in Drive holds other files, run `brain sync drive set gdrive:<new folder>`{there}"),
}


def reason(text: str) -> str:
    """The word in REASONS for what rclone said, or "". The name of the file a line is about does not count (loginTimeout.md)."""
    said = "\n".join(ABOUT.sub("", line) for line in text.splitlines() if " INFO " not in line)  # those name the files that went well
    return next((why for why, (how, _) in REASONS.items() if re.search(how, said)), "")


def nameOf(remote) -> str:
    """The remote without its folder, for a command line; it may come from another machine's status."""
    name = m[0] if isinstance(remote, str) and (m := NAME.match(remote)) else "gdrive:"
    return f'"{name}"' if " " in name else name


def explain(why, remote="", there: bool = False) -> str:
    """What a word of REASONS means, with the fix; "" for no such word (another machine may have a newer brain)."""
    if not isinstance(why, str) or why not in REASONS:
        return ""
    return REASONS[why][1].format(remote=nameOf(remote), there=" there" if there else "")


def short(text: str) -> str:
    """rclone's words without names of private files; too long: the middle goes (what is wrong stands at the end)."""
    text = fsUtil.hidePrivate(text)
    return text if len(text) <= SAID else f"{text[:SAID // 2 - 5]} ... {text[-SAID // 2:]}"


class DriveError(Exception):
    """str(): what to do when the reason is known, then rclone's own words. why: the word in REASONS, or ""."""

    def __init__(self, said: str, remote: str = "", why: str = ""):
        self.why, self.said = why or reason(said), short(said)
        meaning = explain(self.why, remote) if remote else ""
        super().__init__(f"{meaning} ({self.said})" if meaning else self.said)


def lastLine(out: subprocess.CompletedProcess) -> str:
    return (out.stderr.strip().splitlines() or ["?"])[-1]


def checkRemote(remote: str) -> str:
    remote = remote.strip()
    if not REMOTE.match(remote) or remote.split(":", 1)[1].strip("/") == "":
        raise DriveError("give a folder on an rclone remote, e.g. gdrive:brain (see rclone config)")
    return remote


def oldDir(remote: str) -> str:
    name, path = remote.split(":", 1)
    return f"{name}:{path.rstrip('/')}Old/{datetime.now():%Y-%m-%d-%H%M}"


def rclone(*args: str, timeout: float) -> subprocess.CompletedProcess:
    exe = programs.which("rclone")
    if not exe:
        raise DriveError("rclone is not installed (https://rclone.org/install/)")
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, encoding="utf-8",
                              errors="replace", **({"creationflags": 0x08000000} if os.name == "nt" else {}))  # no console window
    except subprocess.TimeoutExpired as e:
        raise DriveError(f"rclone timed out after {timeout:.0f} s") from e


def excludes() -> list[str]:
    return [a for e in EXCLUDES for a in ("--exclude", e)]


def configured(brain: Path) -> str:
    remote = sync.config(brain).get("drive") or ""
    if not remote:
        raise DriveError("no Drive remote set: brain sync drive set gdrive:brain")
    return checkRemote(remote)


def setRemote(brain: Path, remote: str) -> None:
    cfg = sync.config(brain)
    cfg["drive"] = checkRemote(remote) if remote else ""
    sync.saveConfig(brain, cfg)


def counts(output: str) -> dict:
    """Numbers from rclone -v output (dry run lines say 'Skipped copy/delete as --dry-run is set')."""
    return {"copy": len(re.findall(r"Skipped (?:copy|update)", output)),
            "delete": len(re.findall(r"Skipped delete", output))}


def checkFolder(brain: Path, remote: str) -> None:
    """The folder can be reached and is new, empty or a copy of a brain; other files there would be moved away."""
    probe = rclone("lsjson", "--max-depth", "1", remote, timeout=TEST_TIMEOUT)
    if probe.returncode != 0 and "directory not found" not in probe.stderr.lower():
        raise DriveError(f"cannot reach {remote}: {lastLine(probe)}", remote, reason(probe.stderr))
    try:
        inside = {x["Name"] for x in json.loads(probe.stdout or "[]") or []} if probe.returncode == 0 else set()
    except (ValueError, KeyError, TypeError) as e:
        raise DriveError(f"rclone gave an answer that cannot be read for {remote}") from e
    if inside and ".brain" not in inside:
        raise DriveError(f"{remote} holds other files ({', '.join(sorted(inside)[:3])} ...); a backup would move them away. "
                         "Give a new or empty folder: brain sync drive set gdrive:brain")
    sync.updateState(brain, driveFolder=remote)


def test(brain: Path) -> dict:
    remote = configured(brain)
    checkFolder(brain, remote)
    dry = rclone("sync", str(brain), remote, "--dry-run", "-v", *excludes(), timeout=BACKUP_TIMEOUT)
    if dry.returncode != 0:
        raise DriveError(f"dry run failed: {lastLine(dry)}", remote, reason(dry.stderr))
    result = {"remote": remote, "reachable": True, "wouldChange": counts(dry.stderr),
              "time": f"{datetime.now():%Y-%m-%d %H:%M}"}
    sync.updateState(brain, lastDriveTest=result)
    return result


def failed(brain: Path, e: DriveError) -> None:
    sync.updateState(brain, lastDrive={"time": f"{datetime.now():%Y-%m-%d %H:%M}", "stamp": time.time(), "ok": False,
                                       "copied": 0, "deleted": 0, "message": e.said, "why": e.why}, driveRunning=None)


def now(brain: Path) -> dict:
    remote = configured(brain)  # drive off meanwhile: nothing to record
    if not programs.which("rclone"):  # recorded, so the warning says why and the hourly retry is not silent
        e = DriveError("rclone is not installed (https://rclone.org/install/)")
        failed(brain, e)
        raise e
    with lock.heldPath(sync.home(brain) / "drive.lock", 0):
        started = time.time()
        sync.updateState(brain, driveRunning=started)
        try:
            if sync.state(brain).get("driveFolder") != remote:
                checkFolder(brain, remote)
            out = rclone("sync", str(brain), remote, "--backup-dir", oldDir(remote), "-v", "--stats-one-line",
                         *excludes(), timeout=BACKUP_TIMEOUT)
        except DriveError as e:  # timed out, or not a folder for a backup
            failed(brain, e)
            raise
        finally:
            sync.updateState(brain, driveRunning=None)
    error = DriveError(lastLine(out), remote, reason(out.stderr)) if out.returncode else None
    result = {"time": f"{datetime.now():%Y-%m-%d %H:%M}", "stamp": time.time(), "ok": not error,
              "copied": len(re.findall(r": Copied", out.stderr)), "deleted": len(re.findall(r": (?:Moved into backup dir|Deleted)", out.stderr)),
              "message": error.said if error else "", "why": error.why if error else ""}
    sync.updateState(brain, lastDrive=result, **({} if error else {"driveGood": {"started": started, "time": result["time"], "remote": remote}}))
    if error:
        raise error
    return result


def check(brain: Path) -> dict:
    """Compare the copy with the brain; nothing is changed on either side. Returns {remote, time (of the last good backup), same,
    changed (here since then), wrong: [files missing or different in the copy although they did not change]}."""
    remote = configured(brain)
    st = sync.state(brain)
    good, last = st.get("driveGood") or {}, st.get("lastDrive") or {}
    if good.get("remote") != remote:  # none by this version yet: the last one, if it went well (how long it took is not known)
        if not last.get("ok") or st.get("driveFolder") != remote:
            raise DriveError("no good backup is known yet: brain sync drive now")
        good = {"started": float(last["stamp"]) - BACKUP_TIMEOUT, "time": last["time"]}
    with lock.heldPath(sync.home(brain) / "drive.lock", 0):  # not while a backup writes there
        out = rclone("check", str(brain), remote, "--combined", "-", *excludes(), timeout=BACKUP_TIMEOUT)
    if out.returncode and ("differences found" not in out.stderr or reason(out.stderr)):
        raise DriveError(f"check failed: {lastLine(out)}", remote, reason(out.stderr))
    lines = [(x[0], x[2:]) for x in out.stdout.splitlines() if x[1:2] == " "]  # = same, + only here, - only there, * differs, ! unreadable
    odd = [p for sign, p in lines if sign in "+*!"]
    wrong = [p for p in odd if not changedSince(brain / p, good["started"])]
    if wrong:
        moved = changedInGit(brain, good["started"])
        wrong = [p for p in wrong if p not in moved]
    return {"remote": remote, "time": good["time"], "same": sum(sign == "=" for sign, _ in lines), "changed": len(odd) - len(wrong),
            "wrong": wrong}


def changedSince(path: Path, start: float) -> bool:
    """Written after start, or gone by now (git's own files come and go)."""
    try:
        st = os.stat(fsUtil.longPath(path))
    except OSError:
        return not os.path.lexists(fsUtil.longPath(path))
    return max(st.st_mtime, st.st_ctime) >= start - 1


def changedInGit(brain: Path, start: float) -> set[str]:
    """Paths whose content is not the one of that time. A note that was moved, or put back from elsewhere, keeps its old date."""
    head, then = (git.text(brain, *x, check=False) for x in (("rev-parse", "-q", "--verify", "HEAD"), ("rev-list", "-1", f"--before={int(start)}", "HEAD")))
    was, now_ = tree.ls(brain, then), tree.ls(brain, head)
    new = git.names(git.run(brain, "ls-files", "-z", "--others", "--modified", "--exclude-standard").stdout)  # not committed yet
    return {p for p, entry in now_.items() if entry != was.get(p)} | set(new)


def slotStart(now: float) -> float:
    """The 04:00 that the backup due at `now` belongs to: today's, or yesterday's before 04:00."""
    t = datetime.fromtimestamp(now)
    start = t.replace(hour=AT_HOUR, minute=0, second=0, microsecond=0)
    if t < start:
        start = start - timedelta(days=1)
    return start.timestamp()


def due(last: dict, now: float) -> bool:
    """Is a backup due: none since this slot's 04:00, and the last failure (if any) is an hour old."""
    stamp = float(last.get("stamp") or 0)
    if stamp < slotStart(now):
        return True
    return not last.get("ok") and now - stamp >= RETRY


def daily(brain: Path, now: float | None = None) -> bool:
    """Start the backup in the background when due. True if one was started."""
    if not sync.config(brain).get("drive"):
        return False
    now = now or time.time()
    st = sync.state(brain)
    if not due(st.get("lastDrive") or {}, now):
        return False
    if st.get("driveRunning") and now - float(st["driveRunning"]) < RUNNING:
        return False
    sync.updateState(brain, driveRunning=now)
    from sync import hooks  # noqa: PLC0415
    try:
        hooks.background(brain, "drive")
    except OSError:
        sync.updateState(brain, driveRunning=None)
        return False
    return True
