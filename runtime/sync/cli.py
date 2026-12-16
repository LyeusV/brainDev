"""brain sync ...: the command line of sync/sync.py, sync/drive.py and the scheduled tick (host layer)."""

import hashlib
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import host
from core import lock, paths
from sync import drive, sync
from sync.git import GitError

ACTIONS = ["now", "init", "on", "off", "status", "mode", "idle", "tick", "schedule", "drive", "bg"]
TICK_MINUTES = 15 if os.name == "nt" else 5  # PC / always-on server


def taskName(brain: Path) -> str:
    key = hashlib.sha256(os.path.normcase(os.path.realpath(brain)).encode("utf-8")).hexdigest()[:8]
    return f"brainSync-{key}"


def tickArgs(brain: Path) -> list[str]:
    return ["-I", str(Path(brain) / paths.RUNTIME_DIR / "brain.py"), "sync", "tick", "--brain", str(brain)]


def when(stamp) -> str:
    return f"{datetime.fromtimestamp(stamp):%Y-%m-%d %H:%M}" if stamp else "never"


def printStatus(brain: Path, asJson: bool) -> None:
    st = sync.status(brain)
    st["scheduled"] = host.scheduled(taskName(brain)) if (brain / ".git").is_dir() else False
    if asJson:
        print(json.dumps(st, indent=1))
        return
    if not st["enabled"]:
        print("sync: off" + ("" if (brain / ".git").is_dir() else " (not a git repo: brain sync init <remote>)"))
        return
    print(f"sync: on, mode {st['mode']}, machine {st['machine']}, idle push after {st['idleMinutes']} min")
    print(f"remote: {st.get('remote', '?')}")
    print(f"pending local commits: {st.get('pending', '?')}, behind remote: {st.get('behind', '?')} (as last fetched)")
    print(f"last fetch {when(st['lastFetch'])}, last push {when(st['lastPush'])}, last activity {when(st['lastActivity'])}")
    for o in st.get("others", []):
        print(f"other machine {o['machine']}: {'active' if o['active'] else 'idle'}, last activity {o['minutesAgo']} min ago"
              + (", has unpushed work" if o["pending"] else ""))
    print(f"scheduled tick: {'on' if st['scheduled'] else 'off (brain sync schedule on)'}")
    if st["drive"]:
        last = st.get("lastDrive") or {}
        print(f"drive: {st['drive']}, last backup {last.get('time', 'never')}" + ("" if last.get("ok", True) else " FAILED"))
    if st["conflicts"]:
        print(f"conflict copies: {', '.join(st['conflicts'])}")
    if st["lastError"]:
        print(f"last error ({st['lastError']['time']}): {st['lastError']['message']}")


def run(brain: Path, action: str, values: list[str], asJson: bool = False) -> int:
    brain = Path(brain)
    try:
        if action == "now":
            if not sync.enabled(brain):
                sys.exit("sync is off: brain sync init <remote> (first machine) or brain sync on (a clone)")
            r = sync.syncNow(brain)
            print(f"synced: {r['pulled']} change set(s) pulled, {'pushed' if r['pushed'] else 'nothing to push'}"
                  + (f"; conflict copies: {', '.join(r['conflicts'])}" if r["conflicts"] else ""))
        elif action == "init":
            if len(values) != 1:
                sys.exit("usage: brain sync init <remote url> (an empty private repo)")
            machine = sync.init(brain, values[0])
            print(f"sync on: this brain is pushed to {values[0]} as machine {machine}. "
                  "Next: brain sync schedule on (idle pushes, also after a restart)")
        elif action == "on":
            print(f"sync on (machine {sync.turnOn(brain)}); brain sync now to sync at once")
        elif action == "off":
            sync.turnOff(brain)
            print("sync off: hooks and ticks do nothing; the git repo and remote stay")
        elif action == "status":
            printStatus(brain, asJson)
        elif action == "mode":
            if len(values) != 1 or values[0] not in sync.MODES:
                sys.exit(f"usage: brain sync mode {'|'.join(sync.MODES)}")
            cfg = sync.config(brain)
            cfg["mode"] = values[0]
            sync.saveConfig(brain, cfg)
            print(f"sync mode: {values[0]}")
        elif action == "idle":
            if len(values) != 1 or not values[0].isdigit() or int(values[0]) < 1:
                sys.exit("usage: brain sync idle <minutes>")
            cfg = sync.config(brain)
            cfg["idleMinutes"] = int(values[0])
            sync.saveConfig(brain, cfg)
            print(f"idle push after {values[0]} min without a message")
        elif action == "tick":
            result = sync.tick(brain)
            if sys.stdout and sys.stdout.isatty():
                print(f"tick: {result}")
        elif action == "schedule":
            return schedule(brain, values[0] if values else "status")
        elif action == "drive":
            return driveCommand(brain, values, asJson)
        elif action == "bg":
            from sync import hooks  # noqa: PLC0415
            if values and values[0] == "drive":
                try:
                    drive.now(brain)
                except (drive.DriveError, lock.Busy, OSError):
                    pass  # recorded in lastDrive
            elif values and values[0] == "drivetest":
                try:
                    drive.test(brain)
                    sync.updateState(brain, driveTestError=None)
                except (drive.DriveError, OSError) as e:
                    sync.updateState(brain, driveTestError=str(e)[:300])
                finally:
                    sync.updateState(brain, driveTestRunning=None)
            elif values and values[0] in ("push", "presence", "end"):
                hooks.runBackground(brain, values[0])
        else:
            sys.exit(f"unknown sync action {action}; use {', '.join(ACTIONS[:-1])}")
    except (GitError, sync.SyncError, drive.DriveError) as e:
        sync.recordError(brain, e) if (brain / ".git").is_dir() else None
        print(f"error: {e}", file=sys.stderr)
        return 1
    except lock.Busy:
        print("another sync is running; try again in a moment", file=sys.stderr)
        return 1
    return 0


def schedule(brain: Path, what: str) -> int:
    name = taskName(brain)
    if what == "on":
        if not sync.enabled(brain):
            sys.exit("turn sync on first (brain sync init <remote> or brain sync on)")
        host.schedule(name, tickArgs(brain), TICK_MINUTES, paths.DATA_DIR / "sync")
        print(f"scheduled: brain sync tick every {TICK_MINUTES} min and at logon/boot ({', '.join(host.writesOutside(name))}); "
              "brain sync schedule off removes it")
    elif what == "off":
        print("schedule removed" if host.unschedule(name) else "no schedule was set")
    elif what == "status":
        print(f"schedule {'on' if host.scheduled(name) else 'off'} ({name})")
    else:
        sys.exit("usage: brain sync schedule on|off|status")
    return 0


def driveCommand(brain: Path, values: list[str], asJson: bool) -> int:
    what = values[0] if values else "status"
    if what == "set":
        if len(values) != 2:
            sys.exit("usage: brain sync drive set <rclone remote:folder>, e.g. gdrive:brain")
        drive.setRemote(brain, values[1])
        print(f"drive backup: {values[1]} (daily with the sync tick; brain sync drive now for one now)")
    elif what == "off":
        drive.setRemote(brain, "")
        print("drive backup off (the copy on the remote stays)")
    elif what == "test":
        r = drive.test(brain)
        print(json.dumps(r, indent=1) if asJson else
              f"{r['remote']} reachable; a backup now would copy {r['wouldChange']['copy']} and remove "
              f"{r['wouldChange']['delete']} file(s) there (removed ones are kept in the Old folder)")
    elif what == "now":
        start = time.time()
        r = drive.now(brain)
        print(f"backed up to {sync.config(brain)['drive']}: {r['copied']} copied, {r['deleted']} moved to the Old folder "
              f"({time.time() - start:.0f} s)")
    elif what == "status":
        last = sync.state(brain).get("lastDrive") or {}
        print(f"drive: {sync.config(brain).get('drive') or 'off'}; last backup {last.get('time', 'never')}"
              + ("" if last.get("ok", True) else f" FAILED: {last.get('message')}"))
    else:
        sys.exit("usage: brain sync drive set <remote:folder>|off|test|now|status")
    return 0
