"""Google Drive (or any rclone remote) copy of the brain: optional, off until `brain sync drive set <remote:path>`.

  test(brain)  can rclone reach the remote, and what would a backup change (dry run; changes nothing)
  now(brain)   rclone sync brain -> remote; files deleted or changed there first go to <path>Old/<stamp>/
  daily(brain) after a sync turn: when due, now() in a background process (a backup can take minutes)
Daily at 04:00 (this machine's clock; decision 2026-12-21): the first turn after 04:00 backs up; a failure is
tried again every hour; the next day starts again at 04:00 (a late or retried backup does not move it).
The remote must name a folder (`gdrive:brain`, never a bare `gdrive:`): rclone sync makes the target match the brain. So
the first backup to a folder looks into it: one that holds anything but a brain is refused (checkFolder).
Only fixed commands run; nothing from the web page reaches the command line except the saved remote.
"""

import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

from core import lock
from sync import sync

EXCLUDES = [".git/brain/**", "**/__pycache__/**", ".bt*.tmp"]
TEST_TIMEOUT = 120
BACKUP_TIMEOUT = 3600
AT_HOUR = 4    # the daily backup is due from 04:00
RETRY = 3600  # a failed daily backup is tried again after an hour
RUNNING = 3600  # seconds a driveRunning mark is trusted (a killed backup must not block forever)
REMOTE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_ .-]*:[^\s].*$")


class DriveError(Exception):
    pass


def checkRemote(remote: str) -> str:
    remote = remote.strip()
    if not REMOTE.match(remote) or remote.split(":", 1)[1].strip("/") == "":
        raise DriveError("give a folder on an rclone remote, e.g. gdrive:brain (see rclone config)")
    return remote


def oldDir(remote: str) -> str:
    name, path = remote.split(":", 1)
    return f"{name}:{path.rstrip('/')}Old/{datetime.now():%Y-%m-%d-%H%M}"


def rclone(*args: str, timeout: float) -> subprocess.CompletedProcess:
    exe = shutil.which("rclone")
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
        raise DriveError("cannot reach " + remote + ": " + (probe.stderr.strip().splitlines() or ["?"])[-1])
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
        raise DriveError("dry run failed: " + (dry.stderr.strip().splitlines() or ["?"])[-1])
    result = {"remote": remote, "reachable": True, "wouldChange": counts(dry.stderr),
              "time": f"{datetime.now():%Y-%m-%d %H:%M}"}
    sync.updateState(brain, lastDriveTest=result)
    return result


def failed(brain: Path, message: str) -> None:
    sync.updateState(brain, lastDrive={"time": f"{datetime.now():%Y-%m-%d %H:%M}", "stamp": time.time(), "ok": False,
                                       "copied": 0, "deleted": 0, "message": message[:300]}, driveRunning=None)


def now(brain: Path) -> dict:
    remote = configured(brain)  # drive off meanwhile: nothing to record
    if not shutil.which("rclone"):  # recorded, so the warning says why and the hourly retry is not silent
        failed(brain, "rclone is not installed (https://rclone.org/install/)")
        raise DriveError("rclone is not installed (https://rclone.org/install/)")
    with lock.heldPath(sync.home(brain) / "drive.lock", 0):
        sync.updateState(brain, driveRunning=time.time())
        try:
            if sync.state(brain).get("driveFolder") != remote:
                checkFolder(brain, remote)
            out = rclone("sync", str(brain), remote, "--backup-dir", oldDir(remote), "-v", "--stats-one-line",
                         *excludes(), timeout=BACKUP_TIMEOUT)
        except DriveError as e:  # timed out, or not a folder for a backup
            failed(brain, str(e))
            raise
        finally:
            sync.updateState(brain, driveRunning=None)
    ok = out.returncode == 0
    result = {"time": f"{datetime.now():%Y-%m-%d %H:%M}", "stamp": time.time(), "ok": ok,
              "copied": len(re.findall(r": Copied", out.stderr)), "deleted": len(re.findall(r": (?:Moved into backup dir|Deleted)", out.stderr)),
              "message": "" if ok else (out.stderr.strip().splitlines() or ["?"])[-1][:300]}
    sync.updateState(brain, lastDrive=result)
    if not ok:
        raise DriveError(result["message"])
    return result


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
