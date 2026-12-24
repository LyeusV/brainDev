"""brain sync ...: the command line of sync/sync.py, sync/drive.py and the background service (sync/service.py)."""

import hashlib
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from core import fsUtil, lock
from sync import drive, service, sync
from sync.git import GitError

ACTIONS = ["now", "init", "on", "off", "status", "mode", "interval", "service", "tick", "drive", "bg"]


def taskName(brain: Path) -> str:
    key = hashlib.sha256(os.path.normcase(os.path.realpath(brain)).encode("utf-8")).hexdigest()[:8]
    return f"brainSync-{key}"


def when(stamp) -> str:
    return f"{datetime.fromtimestamp(stamp):%Y-%m-%d %H:%M}" if stamp else "never"


def every(st: dict) -> str:
    return {"live": "a turn every minute", "interval": f"a turn every {st['intervalMinutes']} min",
            "manual": "only brain sync now"}[st["mode"]]


def printStatus(brain: Path, asJson: bool) -> None:
    st = sync.status(brain)
    st["service"] = service.status(brain) if (brain / ".git").is_dir() else {}
    if asJson:
        print(json.dumps(fsUtil.masked(st), indent=1))
        return
    if not st["enabled"]:
        for w in st["warnings"]:
            print("warning: " + w["text"].removeprefix("brain sync: "))
        print("sync: off" + ("" if (brain / ".git").is_dir() else " (not a git repo: brain sync init <remote>)"))
        return
    print(f"sync: on, mode {st['mode']} ({every(st)}), machine {st['machine']}")
    print(f"remote: {st.get('remote', '?')}")
    print(f"pending local commits: {st.get('pending', '?')}, behind remote: {st.get('behind', '?')} (as last fetched)")
    print(f"last good sync {when(st['lastSync'])}, last push {when(st['lastPush'])}")
    if st["mode"] != "manual":
        sv = st["service"]
        last = f", last turn {when(sv['lastTurn'])} {sv.get('lastTurnResult') or ''}".rstrip() if sv.get("lastTurn") else ""
        print(f"service: {'running' if sv.get('running') else 'NOT running'}" + (last if sv.get("running") else "")
              + ("" if sv.get("installed") else " (not installed: brain sync service on)"))
    for o in st.get("others", []):
        print(f"other machine {o['machine']}: mode {o['mode']}, last good sync {o['lastSyncTime'] or 'never'}"
              + (" (old)" if o["stale"] else ""))
    if st["drive"]:
        last = st.get("lastDrive") or {}
        print(f"drive: {st['drive']}, daily at 04:00, last backup {last.get('time', 'never')}"
              + ("" if last.get("ok", True) else " FAILED"))
    if st["conflicts"]:
        print(f"conflict copies: {', '.join(dict.fromkeys(map(fsUtil.inWords, st['conflicts'])))}")
    if st["lastError"]:
        print(f"last error ({st['lastError']['time']}): {st['lastError']['message']}")
    for w in st["warnings"]:
        print("warning: " + w["text"].removeprefix("brain sync: "))


def run(brain: Path, action: str, values: list[str], asJson: bool = False) -> int:
    brain = Path(brain)
    try:
        if action == "now":
            if not sync.enabled(brain):
                sys.exit("sync is off: brain sync init <remote> (first machine) or brain sync on (a clone)")
            if values and values != ["restore"] and values != ["deleted"]:
                sys.exit("usage: brain sync now [restore|deleted] (many notes are gone: put them back, or let them go)")
            r = sync.syncNow(brain, values[0] if values else "")
            print(f"synced: {r['pulled']} change set(s) pulled, {'pushed' if r['pushed'] else 'nothing to push'}"
                  + (f"; conflict copies: {', '.join(dict.fromkeys(map(fsUtil.inWords, r['conflicts'])))}" if r["conflicts"] else ""))
        elif action == "init":
            if len(values) != 1:
                sys.exit("usage: brain sync init <remote url> (an empty private repo)")
            machine = sync.init(brain, values[0])
            print(f"sync on: this brain is pushed to {values[0]} as machine {machine}")
            serviceLine(brain)
        elif action == "on":
            print(f"sync on (machine {sync.turnOn(brain)})")
            serviceLine(brain)
        elif action == "off":
            sync.turnOff(brain)
            print(service.remove(brain))
            print("sync off: hooks do nothing, no service; the git repo and remote stay")
        elif action == "status":
            printStatus(brain, asJson)
        elif action == "mode":
            if len(values) != 1 or values[0] not in sync.MODES:
                sys.exit(f"usage: brain sync mode {'|'.join(sync.MODES)}")
            cfg = sync.config(brain)
            cfg["mode"] = values[0]
            sync.saveConfig(brain, cfg)
            print(f"sync mode: {values[0]} ({every({**cfg})})")
            if values[0] == "manual":
                print(service.remove(brain))
            elif sync.enabled(brain):
                serviceLine(brain)
        elif action == "interval":
            if len(values) != 1 or not values[0].isdigit() or not 1 <= int(values[0]) <= 1440:
                sys.exit("usage: brain sync interval <minutes 1-1440> (used in interval mode)")
            cfg = sync.config(brain)
            cfg["intervalMinutes"] = int(values[0])
            sync.saveConfig(brain, cfg)
            print(f"interval: a turn every {values[0]} min in interval mode (mode now: {cfg['mode']})")
        elif action == "service":
            return service.main(brain, values[0] if values else "status")
        elif action == "tick":  # one turn (cron without systemd; the old scheduled task) and the service check
            result = sync.tick(brain)
            service.ensure(brain)
            if sys.stdout and sys.stdout.isatty():
                print(f"tick: {result}")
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
                    sync.updateState(brain, driveTestError=str(e) if isinstance(e, drive.DriveError) else drive.short(str(e)))
                finally:
                    sync.updateState(brain, driveTestRunning=None)
            elif values and values[0] == "code":
                hooks.newCode(brain)
            elif values and values[0] in ("push", "end"):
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


def serviceLine(brain: Path) -> None:
    """After sync is turned on or the mode changes: install and start the service (never fails the command)."""
    if sync.config(brain)["mode"] == "manual":
        print("mode manual: no service; brain sync now when you want")
        return
    try:
        print(service.install(brain))
    except OSError as e:
        print(f"warning: the service could not be installed ({e}); brain sync service on", file=sys.stderr)


def driveCommand(brain: Path, values: list[str], asJson: bool) -> int:
    what = values[0] if values else "status"
    if what == "set":
        if len(values) != 2:
            sys.exit("usage: brain sync drive set <rclone remote:folder>, e.g. gdrive:brain")
        drive.setRemote(brain, values[1])
        print(f"drive backup: {values[1]} (the first one with the next sync turn, then daily at 04:00)")
    elif what == "off":
        drive.setRemote(brain, "")
        print("drive backup off (the copy on the remote stays)")
    elif what == "test":
        r = drive.test(brain)
        print(json.dumps(r, indent=1) if asJson else
              f"{r['remote']} reachable; a backup now would copy {r['wouldChange']['copy']} and remove "
              f"{r['wouldChange']['delete']} file(s) there (removed ones are kept in the Old folder)")
    elif what == "check":
        r = drive.check(brain)
        if asJson:
            print(json.dumps({**r, "wrong": [fsUtil.inWords(p) for p in r["wrong"]]}, indent=1))
        else:
            since = f"{r['changed']} changed here since the backup of {r['time']}" if r["changed"] else f"backup of {r['time']}"
            names = list(dict.fromkeys(map(fsUtil.inWords, r["wrong"])))
            print(f"the copy in {r['remote']} is " + (f"whole: {r['same']} files are the same, {since}" if not r["wrong"] else
                  f"NOT whole: {len(r['wrong'])} files are missing or different there ({', '.join(names[:3])}{' ...' if len(names) > 3 else ''}); "
                  "brain sync drive now copies them again"))
        return 1 if r["wrong"] else 0
    elif what == "now":
        start = time.time()
        r = drive.now(brain)
        print(f"backed up to {sync.config(brain)['drive']}: {r['copied']} copied, {r['deleted']} moved to the Old folder "
              f"({time.time() - start:.0f} s)")
    elif what == "status":
        last = sync.state(brain).get("lastDrive") or {}
        print(f"drive: {sync.config(brain).get('drive') or 'off'}; last backup {last.get('time', 'never')}"
              + ("" if last.get("ok", True) else " FAILED: " + " / ".join(filter(None, dict.fromkeys([
                  drive.explain(last.get("why"), sync.config(brain).get("drive")), fsUtil.hidePrivate(str(last.get("message") or ""))])))))
    else:
        sys.exit("usage: brain sync drive set <remote:folder>|off|test|now|check|status")
    return 0
