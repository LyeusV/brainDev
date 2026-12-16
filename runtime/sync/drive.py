"""Google Drive (or any rclone remote) copy of the brain: optional, off until `brain sync drive set <remote:path>`.

  test(brain)  can rclone reach the remote, and what would a backup change (dry run; changes nothing)
  now(brain)   rclone sync brain -> remote; files deleted or changed there first go to <path>Old/<stamp>/
  daily(brain) from the sync tick: now() once a day when set
The remote must name a folder (`gdrive:brain`, never a bare `gdrive:`): rclone sync makes the target match the brain.
Only fixed commands run; nothing from the web page reaches the command line except the saved remote.
"""

import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from core import lock
from sync import sync

EXCLUDES = [".git/brain/**", "**/__pycache__/**", ".bt*.tmp"]
TEST_TIMEOUT = 120
BACKUP_TIMEOUT = 3600
DAY = 24 * 3600
RETRY = 3600  # a failed daily backup is tried again after an hour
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
                              errors="replace")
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


def test(brain: Path) -> dict:
    remote = configured(brain)
    probe = rclone("lsjson", "--max-depth", "1", remote, timeout=TEST_TIMEOUT)
    if probe.returncode != 0 and "directory not found" not in probe.stderr.lower():
        raise DriveError("cannot reach " + remote + ": " + (probe.stderr.strip().splitlines() or ["?"])[-1])
    dry = rclone("sync", str(brain), remote, "--dry-run", "-v", *excludes(), timeout=BACKUP_TIMEOUT)
    if dry.returncode != 0:
        raise DriveError("dry run failed: " + (dry.stderr.strip().splitlines() or ["?"])[-1])
    result = {"remote": remote, "reachable": True, "wouldChange": counts(dry.stderr),
              "time": f"{datetime.now():%Y-%m-%d %H:%M}"}
    sync.updateState(brain, lastDriveTest=result)
    return result


def now(brain: Path) -> dict:
    remote = configured(brain)
    with lock.heldPath(sync.home(brain) / "drive.lock", 0, BACKUP_TIMEOUT):
        sync.updateState(brain, driveRunning=time.time())
        try:
            out = rclone("sync", str(brain), remote, "--backup-dir", oldDir(remote), "-v", "--stats-one-line",
                         *excludes(), timeout=BACKUP_TIMEOUT)
        finally:
            sync.updateState(brain, driveRunning=None)
    ok = out.returncode == 0
    result = {"time": f"{datetime.now():%Y-%m-%d %H:%M}", "stamp": time.time(), "ok": ok,
              "copied": len(re.findall(r": Copied", out.stderr)), "deleted": len(re.findall(r": Deleted", out.stderr)),
              "message": "" if ok else (out.stderr.strip().splitlines() or ["?"])[-1][:300]}
    sync.updateState(brain, lastDrive=result)
    if not ok:
        raise DriveError(result["message"])
    return result


def daily(brain: Path) -> None:
    if not sync.config(brain).get("drive"):
        return
    last = sync.state(brain).get("lastDrive") or {}
    if time.time() - float(last.get("stamp", 0)) < (DAY if last.get("ok") else RETRY):
        return
    try:
        now(brain)
    except (DriveError, lock.Busy, OSError):
        pass  # recorded in lastDrive (or a backup is running)
