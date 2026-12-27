"""The background sync service: one small process per brain that runs a sync turn every minute (live) or every
intervalMinutes (interval); nothing in manual mode. Decision 2026-12-21 (replaces the 15 min scheduled tick).

  brain sync service run      the loop (started by the safety task, the session start, or systemd)
  brain sync service ensure   start it if it does not run (safety task: at logon and every 4 h; session start)
  brain sync service on|off|status

Windows: a pythonw process (no window); the safety task (Task Scheduler: at logon and every 4 h) runs `ensure`.
Linux: a systemd user service (Restart=on-failure) and a timer (OnCalendar, every 4 h) that starts it if it stopped.
One per brain: the service keeps its pid and a heartbeat (a side thread, also during a long turn) in
.git/brain/service.json; a second one sees a live, fresh one and leaves. It reads config.json every few seconds,
so `brain sync mode` / `interval` apply at once; it leaves when sync is off, manual or the service removed; it
restarts when deploy or a pulled change brings new code (.brain/version.txt changed). A failing turn never ends it.
Stop: the file .git/brain/service.stop (Windows) or SIGTERM (systemctl); the running turn finishes first.
A clone whose config has no "service" yet counts as wanting the service: the first session start,
deploy or old scheduled tick installs it.
"""

import os
import signal
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import host
from core import paths
from sync import sync

STEP = 5             # seconds between looks at config, stop file and the clock
BEAT_EVERY = 30      # seconds between heartbeats
BEAT_STALE = 180     # seconds: an older heartbeat means the service is gone (its pid may belong to another program)
SAFETY_HOURS = 4     # the safety task / timer
STOP_FILE = "service.stop"
INFO_FILE = "service.json"
NEW_CODE = 75        # exit code: start again with the new code (systemd Restart=on-failure does)
_infoLock = threading.Lock()


def name(brain: Path) -> str:
    from sync import cli  # noqa: PLC0415
    return cli.taskName(brain)


def script(brain: Path) -> str:
    return str(Path(brain) / paths.RUNTIME_DIR / "brain.py")


def runArgs(brain: Path) -> list[str]:
    return ["-I", script(brain), "sync", "service", "run", "--brain", str(brain)]


def ensureArgs(brain: Path) -> list[str]:
    return ["-I", script(brain), "sync", "service", "ensure", "--brain", str(brain)]


def allowed() -> bool:
    """Tests and deploy --trial never install or start a real service."""
    return not (os.environ.get("BRAIN_NO_SERVICE") or os.environ.get("BRAIN_NO_SYNC"))


def version(brain: Path) -> str | None:
    """The deployed code's version.txt; None when it cannot be read right now (not "new code")."""
    try:
        return (Path(brain) / paths.RUNTIME_DIR / "version.txt").read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except OSError:
        return None


# ---------- service.json: pid, heartbeat, last turn (written only by the service) ----------

def info(brain: Path) -> dict:
    return sync.readJson(sync.home(brain) / INFO_FILE)


def setInfo(brain: Path, owner: int, **values) -> bool:
    """Update service.json if `owner` still owns it (or nobody does). False: unreadable now, or another owner."""
    with _infoLock:  # the heartbeat thread and the loop
        data = sync.loadJson(sync.home(brain) / INFO_FILE)
        if data is None:
            return False  # unreadable for a moment (Windows): the next beat writes it
        if data.get("pid") not in (None, owner):
            return False  # another service took over meanwhile: never write over its pid
        data.update(values)
        sync.writeJson(sync.home(brain) / INFO_FILE, data)
        return True


def running(brain: Path, now: float | None = None) -> bool:
    """A service runs for this brain: its pid is alive and its heartbeat is fresh."""
    data = info(brain)
    pid, beat = data.get("pid"), data.get("beat")
    if not isinstance(pid, int) or not isinstance(beat, (int, float)) or (now or time.time()) - beat > BEAT_STALE:
        return False
    if data.get("host") != socket.gethostname():  # the web page in a container: another pid space, trust the beat
        return True
    return host.alive(pid)


def wanted(brain: Path) -> bool:
    """Should a service run here: sync on, not manual, and not removed (`service` false). Missing = wanted."""
    cfg = sync.config(brain)
    return sync.enabled(brain) and cfg["mode"] != "manual" and cfg.get("service") is not False


def ensure(brain: Path) -> str:
    """Start the service if it should run and does not. Returns off, running, installed, started or failed: ..."""
    if not allowed() or not wanted(brain):
        return "off"
    try:
        if not sync.config(brain).get("service") or sync.state(brain).get("serviceRev") != host.SERVICE_REV:
            install(brain)  # none yet, or an older task / unit form
            return "installed"
        if running(brain):
            return "running"
        host.startService(name(brain), runArgs(brain))
    except OSError as e:
        sync.recordError(brain, OSError(f"sync service: {e}"))
        return f"failed: {e}"
    return "started"


def install(brain: Path, start: bool = True) -> str:
    """Install the safety task / systemd units and (start) start the service. Returns a line for the user."""
    if not allowed():
        return "service: skipped (BRAIN_NO_SERVICE)"
    cfg = sync.config(brain)
    cfg["service"] = True
    sync.saveConfig(brain, cfg)
    workDir = paths.DATA_DIR / "sync"
    host.installService(name(brain), runArgs(brain), ensureArgs(brain), SAFETY_HOURS, workDir)
    sync.updateState(brain, serviceRev=host.SERVICE_REV)
    if start and not host.MANAGED and not running(brain):
        host.startService(name(brain), runArgs(brain))
    note = host.serviceNote() if hasattr(host, "serviceNote") else ""
    return (f"service on: a sync turn every {sync.turnSeconds(cfg) // 60} min ({cfg['mode']}); safety check at "
            f"logon/boot and every {SAFETY_HOURS} h ({', '.join(host.writesOutside(name(brain)))})"
            + (f"; {note}" if note else ""))


def stop(brain: Path, wait: float = 90) -> bool:
    """Ask a running (unmanaged) service to leave after its current turn; True when it is gone."""
    (sync.home(brain) / STOP_FILE).write_bytes(b"")  # also when it looks dead: a slow one still reads it
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not running(brain):
            return True
        time.sleep(0.5)
    return False


def remove(brain: Path) -> str:
    cfg = sync.config(brain)
    had = cfg.get("service")
    cfg["service"] = False
    sync.saveConfig(brain, cfg)
    if not allowed():
        return "service: skipped (BRAIN_NO_SERVICE)"
    removed = host.removeService(name(brain))
    if not host.MANAGED and not stop(brain):
        return "service off; the running one leaves after its current turn"
    return "service off" if (had or removed) else "no service was set"


def restart(brain: Path) -> str | None:
    """After a deploy: an installed (or wanted) service runs the new code."""
    if not allowed() or not wanted(brain):
        return None
    try:
        install(brain, start=False)
        if host.MANAGED:
            host.restartService(name(brain))
        elif stop(brain, wait=30):
            host.startService(name(brain), runArgs(brain))
        else:  # still in a long turn: let it finish and see the new version.txt itself (no stop file left)
            (sync.home(brain) / STOP_FILE).unlink(missing_ok=True)
            return "brain sync: the old service is still in a turn; it restarts itself with the new code"
    except OSError as e:
        return f"brain sync: service not restarted ({e}); brain sync service on"
    return "brain sync service restarted"


def status(brain: Path) -> dict:
    data = info(brain)
    installed = False
    try:
        installed = host.serviceInstalled(name(brain))
    except OSError:
        pass
    return {"installed": installed, "wanted": wanted(brain), "running": running(brain), "pid": data.get("pid"),
            "beat": data.get("beat"), "lastTurn": data.get("lastTurn"), "lastTurnResult": data.get("lastTurnResult")}


def run(brain: Path, clock=time.time, sleep=time.sleep, turn=None, loops: int | None = None,
        beat: bool = True) -> str:
    """The loop. clock, sleep, turn, loops and beat are for tests. The wall clock spaces turns, so a laptop that
    wakes from sleep turns at once; a clock set back also turns at once (never waits for the old time)."""
    turn = turn or sync.tick
    me = os.getpid()
    if running(brain) and info(brain).get("pid") != me:
        return "already running"
    stopFile = sync.home(brain) / STOP_FILE
    stopFile.unlink(missing_ok=True)
    sync.home(brain).mkdir(parents=True, exist_ok=True)
    with _infoLock:
        sync.writeJson(sync.home(brain) / INFO_FILE, {"pid": me, "host": socket.gethostname(), "beat": time.time(),
                                                      "started": time.time()})
    from sync import hooks  # noqa: PLC0415
    hooks.newCode(brain)  # the version before this one may not have done it when it took the new code
    stopping = threading.Event()
    oldHandler = None
    if threading.current_thread() is threading.main_thread():
        oldHandler = signal.signal(signal.SIGTERM, lambda *_: stopping.set())  # systemctl stop: finish the turn

    def beater():
        while not stopping.wait(BEAT_EVERY):
            data = sync.loadJson(sync.home(brain) / INFO_FILE)
            if data is None:
                continue  # unreadable for a moment: beat next time
            pid = data.get("pid")
            if isinstance(pid, int) and pid != me:
                return  # another service owns the brain
            setInfo(brain, me, pid=me, beat=time.time())  # also writes the file again if it was removed
    thread = threading.Thread(target=beater, daemon=True)
    if beat:
        thread.start()
    try:
        return loop(brain, me, stopFile, stopping, clock, sleep, turn, loops)
    finally:
        stopping.set()
        if beat:
            thread.join(5)  # a last heartbeat being written ends first
        setInfo(brain, me, pid=None)  # gone at once for the others (the web page in a container sees no pids)
        if oldHandler is not None:
            signal.signal(signal.SIGTERM, oldHandler)


def loop(brain, me, stopFile, stopping, clock, sleep, turn, loops) -> str:
    code = version(brain)
    nextTurn = lastTurn = None
    n = 0
    while loops is None or n < loops:
        n += 1
        if stopping.is_set():
            return "stopped"
        if stopFile.exists():
            stopFile.unlink(missing_ok=True)
            return "stopped"
        pid = info(brain).get("pid")
        if isinstance(pid, int) and pid != me:
            return "replaced"  # another service took over (two started at the same moment)
        try:  # what the switched-on parts need here, and notifications that found no connection
            from core import features  # noqa: PLC0415
            features.follow(brain)
            features.call(brain, "notify", "sendLeft")
        except Exception:  # never stop the sync for them
            pass
        try:
            newCode = version(brain)
            if newCode is not None and newCode != code:
                if host.MANAGED or not allowed():
                    setInfo(brain, me, pid=None)
                    return "new code"  # systemd starts it again (exit NEW_CODE, Restart=on-failure)
                setInfo(brain, me, pid=None)
                try:
                    host.startService(name(brain), runArgs(brain))
                except OSError:
                    setInfo(brain, me, pid=me)  # could not start the new one: keep running the old code
                    code = newCode
                    raise
                return "new code"
            if not wanted(brain):
                return "not wanted"  # sync off, manual, or the service removed
            every = sync.turnSeconds(sync.config(brain))
            now = clock()
            if lastTurn is not None and now < nextTurn and lastTurn + every < nextTurn:
                nextTurn = lastTurn + every  # the interval got shorter (mode or interval changed)
            if nextTurn is None or now >= nextTurn or now < lastTurn:
                try:
                    result = turn(brain)
                except Exception as e:  # never let one turn end the service
                    result = f"error: {e.__class__.__name__}: {e}"[:300]
                lastTurn = clock()
                nextTurn = lastTurn + every
                setInfo(brain, me, lastTurn=time.time(), lastTurnResult=result, beat=time.time())
        except Exception as e:  # a config or state file unreadable for a moment, a failed restart ...
            setInfo(brain, me, lastTurnResult=f"error: {e.__class__.__name__}: {e}"[:300])
        sleep(STEP)
    return "loops done"


def main(brain: Path, what: str) -> int:
    quiet = not (sys.stdout and sys.stdout.isatty())  # pythonw has no stdout
    if what == "run":
        result = run(brain) if sync.enabled(brain) else "not wanted"
        if not quiet:
            print(f"service: {result}")
        return NEW_CODE if result == "new code" else 0
    if what == "ensure":
        result = ensure(brain)
        if not quiet:
            print(f"service: {result}")
    elif what == "on":
        if not sync.enabled(brain):
            sys.exit("turn sync on first (brain sync init <remote> or brain sync on)")
        if sync.config(brain)["mode"] == "manual":
            sys.exit("mode is manual: no service needed (brain sync mode live|interval)")
        print(install(brain))
    elif what == "off":
        print(remove(brain))
    elif what == "status":
        st = status(brain)
        last = (f", last turn {datetime.fromtimestamp(st['lastTurn']):%Y-%m-%d %H:%M} ({st['lastTurnResult']})"
                if isinstance(st["lastTurn"], (int, float)) else "")
        print(f"service: {'running' if st['running'] else 'not running'}, "
              f"{'installed' if st['installed'] else 'not installed'}{last}")
    else:
        sys.exit("usage: brain sync service on|off|status|run|ensure")
    return 0
