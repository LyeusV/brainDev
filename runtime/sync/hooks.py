"""Sync steps inside agent hooks: the same for Claude, Codex and Antigravity (only events all have).

  start(brain)   SessionStart: pull before the agent writes; makes sure the background service runs;
                 returns short notice lines for the context (pulled changes, conflict copies, sync warnings)
  ahead(brain)   an agent is about to be started (a message of the page): the pull begins now, start() finds it done
  turnEnd(brain) Stop: commit this answer's changes locally (the service or the session end pushes them)
  end(brain)     session end event (Claude, Codex): push now in the background
Every step does nothing when sync is off or in manual mode, and never raises (errors go to state.json).
Network steps run in a detached process (host.detach), so a hook never waits on the network except at start.
"""

import os
import time
from datetime import date
from pathlib import Path

import host
from core import fsUtil, lock, paths
from sync import guard, sync
from sync.git import GitError

START_TIMEOUT = 8    # seconds for the fetch at session start
FRESH = 10           # seconds: what ahead() was told by the remote counts so long; asking takes over a second


def active(brain: Path) -> bool:
    if os.environ.get("BRAIN_NO_SYNC"):  # deploy --trial: a copy of the brain must never pull or push
        return False
    try:
        return sync.enabled(brain) and sync.config(brain)["mode"] != "manual"
    except sync.ConfigUnreadable:
        return False


def background(brain: Path, what: str) -> None:
    if os.environ.get("BRAIN_NO_BACKGROUND"):  # deploy --trial, tests
        return
    script = Path(brain) / ".brain" / "brain.py"
    host.detach(["-I", str(script), "sync", "bg", what, "--brain", str(brain)])


def warningLines(brain: Path, serviceCheck: bool = True) -> list[str]:
    """Sync warnings for the session start: another machine's at most once a day (a PC that is off is normal), one that
    needs no answer (a repository inside the brain, copies of deleted notes) once."""
    found = sync.warnings(brain, serviceCheck=serviceCheck)
    today = date.today().isoformat()
    seen = sync.state(brain).get("warnedOthers") or {}
    keys = {id(w): (w["machine"], today) if w["kind"] == "other" else ("+".join(w.get("paths") or [w.get("path", "")]), "once")
            for w in found if w["kind"] in ("other", "repo", "lost")}
    lines = [w["text"] for w in found if id(w) not in keys or seen.get(keys[id(w)][0]) != keys[id(w)][1]]
    told = dict(keys.values())
    if any(seen.get(m) != d for m, d in told.items()):
        sync.updateState(brain, warnedOthers={**seen, **told})
    return lines


def ahead(brain: Path) -> None:
    if active(brain):
        try:
            background(brain, "pull")
        except OSError:  # start() does it
            pass


def start(brain: Path) -> list[str]:
    if not active(brain):
        return [] if os.environ.get("BRAIN_NO_SYNC") else [w["text"] for w in sync.warnings(brain, others=[]) if w["kind"] == "config"]
    lines = []
    try:
        with sync.held(brain, 10):
            told = 0 <= time.time() - float(sync.state(brain).get("ahead") or 0) <= FRESH
            new, copies = sync.pull(brain, START_TIMEOUT, ask=not told)
            sync.updateState(brain, lastError=None)
        if new:
            lines.append(f"brain sync: took {new} newer change set(s) from the remote before this session.")
        if copies:
            lines.append(f"brain sync: {len(copies)} conflict copies made ({', '.join(dict.fromkeys(map(fsUtil.inWords, copies[:3])))}); "
                         "compare each with its original and keep one (brain doctor lists them).")
    except lock.Busy:
        lines.append("brain sync: another sync is running; this session uses the local copy as it is.")
    except (sync.SyncError, guard.Vanished) as e:  # it needs the user, not the network
        sync.recordError(brain, e)
        lines.append(f"brain sync: {e}")
    except (GitError, OSError) as e:
        sync.recordError(brain, e)
        lines.append("brain sync: could not pull (offline?); working on the local copy, it syncs later.")
    try:
        from sync import service  # noqa: PLC0415
        started = service.ensure(brain)
        lines += warningLines(brain, serviceCheck=started in ("off", "running"))  # just started: give it a moment
    except Exception:  # never break session start
        pass
    return lines


def turnEnd(brain: Path) -> None:
    if not active(brain):
        return
    try:
        cfg = sync.config(brain)
        with sync.held(brain, 2):
            sync.commitLocal(brain, cfg)
    except (lock.Busy, GitError, sync.SyncError, OSError) as e:
        if not isinstance(e, lock.Busy):
            sync.recordError(brain, e)


def end(brain: Path) -> None:
    """Session end: the links pass (links/auto.py), then push. With sync on, the sync job runs the pass first (so
    its edits go out in the same push); else the pass gets its own background process."""
    if not active(brain):
        if not os.environ.get("BRAIN_NO_BACKGROUND"):
            try:
                script = Path(brain) / ".brain" / "brain.py"
                host.detach(["-I", str(script), "related", "--after", "--brain", str(brain)])
            except OSError:
                pass
        return
    try:
        background(brain, "end")
    except OSError as e:
        sync.recordError(brain, e)


def endMain() -> None:
    """Hook entry (hooks/sessionEnd.py): a turn that was cut off is over (undo/journal.py), then end(); Antigravity
    would expect `{}`."""
    import json  # noqa: PLC0415
    import sys  # noqa: PLC0415
    from core import paths  # noqa: PLC0415
    from undo import journal  # noqa: PLC0415
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except (OSError, ValueError, RecursionError):
        data = None
    if isinstance(data, dict):
        journal.ended(paths.ROOT, "codex" if "codex" in sys.argv else "claude", data)
    end(paths.ROOT)
    if "antigravity" in sys.argv:
        sys.stdout.write("{}")


def newCode(brain: Path) -> None:
    """The hook files of the new version that sync brought; the new code itself writes them (a process of its own)."""
    from clients import link  # noqa: PLC0415
    from install import pathSetup  # noqa: PLC0415
    try:
        link.afterNewCode(brain)
        pathSetup.refresh(brain / paths.RUNTIME_DIR)
    except (OSError, lock.Busy, fsUtil.WriteRefused) as e:  # brain doctor --fix does it too
        sync.recordError(brain, e)


def runBackground(brain: Path, what: str) -> None:
    """The detached part (brain sync bg <what>): push (one turn), end (links pass, then one turn) or pull (ahead)."""
    cfg = sync.config(brain)
    try:
        if what == "pull":
            with sync.held(brain, 0):
                began = time.time()
                sync.pull(brain, START_TIMEOUT)
                sync.updateState(brain, ahead=began)
            return
        if what == "end":
            try:
                from links import auto  # noqa: PLC0415
                auto.afterSession(brain, hold=lambda: sync.held(brain, 30))  # looks without the lock, writes with it
            except Exception:  # never let the links pass stop the push
                pass
        with sync.held(brain, 30):
            sync.turnLocked(brain, cfg)
    except (lock.Busy, GitError, sync.SyncError, OSError) as e:
        if what != "pull":  # the session start asks again and says it
            sync.recordError(brain, e)
