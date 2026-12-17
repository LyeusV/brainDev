"""Sync steps inside agent hooks: the same for Claude, Codex and Antigravity (only events all have, plus the tick).

  start(brain)   SessionStart: pull before the agent writes; returns short notice lines for the context
  prompt(brain)  UserPromptSubmit (Claude, Codex): live, or last fetch older than FETCH_EVERY: pull
  turnEnd(brain) Stop: local commit; live: push in the background; refresh presence now and then
  end(brain)     session end event (Claude, Codex): push now in the background, presence inactive
Every step does nothing when sync is off or in manual mode, and never raises (errors go to state.json).
Network steps run in a detached process (host.detach), so a hook never waits on the network except at start.
"""

import os
import time
from pathlib import Path

import host
from core import lock
from sync import sync
from sync.git import GitError

LIVE_FRESH = sync.LIVE_FRESH
START_TIMEOUT = 8    # seconds for the fetch at session start
PROMPT_TIMEOUT = 5


def active(brain: Path) -> bool:
    if os.environ.get("BRAIN_NO_SYNC"):  # deploy --trial: a copy of the brain must never pull or push
        return False
    return sync.enabled(brain) and sync.config(brain)["mode"] != "manual"


def background(brain: Path, what: str) -> None:
    script = Path(brain) / ".brain" / "brain.py"
    host.detach(["-I", str(script), "sync", "bg", what, "--brain", str(brain)])


def live(brain: Path, cfg: dict, st: dict) -> bool:
    """Push after every answer: mode live, or the other machine was seen active lately."""
    return cfg["mode"] == "live" or (bool(st.get("otherActive")) and time.time() - st.get("lastFetch", 0) < LIVE_FRESH)



def start(brain: Path) -> list[str]:
    if not active(brain):
        return []
    lines = []
    try:
        sync.markActivity(brain)
        cfg = sync.config(brain)
        with sync.held(brain, 10):
            new, copies = sync.pull(brain, START_TIMEOUT)
            others = sync.otherActive(brain, cfg)
            sync.updateState(brain, otherActive=bool(others), lastError=None)
        if new:
            lines.append(f"brain sync: took {new} newer change set(s) from the remote before this session.")
        if copies:
            lines.append(f"brain sync: {len(copies)} conflict copies made ({', '.join(copies[:3])}); "
                         "compare each with its original and keep one (brain doctor lists them).")
        for o in others:
            lines.append(f"brain sync: {o['machine']} is active too (last activity {o['minutesAgo']} min ago); "
                         "both push after every answer.")
        background(brain, "presence")
    except lock.Busy:
        lines.append("brain sync: another sync is running; this session uses the local copy as it is.")
    except (GitError, sync.SyncError, OSError) as e:
        sync.recordError(brain, e)
        lines.append("brain sync: could not pull (offline?); working on the local copy, it syncs later.")
    return lines


def prompt(brain: Path) -> None:
    if not active(brain):
        return
    try:
        sync.markActivity(brain)
        cfg, st = sync.config(brain), sync.state(brain)
        if not live(brain, cfg, st) and time.time() - st.get("lastFetch", 0) < sync.FETCH_EVERY:
            return
        with sync.held(brain, 2):
            sync.pull(brain, PROMPT_TIMEOUT)
            sync.updateState(brain, otherActive=bool(sync.otherActive(brain, cfg)))
    except (lock.Busy, GitError, sync.SyncError, OSError) as e:
        if not isinstance(e, lock.Busy):
            sync.recordError(brain, e)


def turnEnd(brain: Path) -> None:
    if not active(brain):
        return
    try:
        sync.markActivity(brain)
        cfg, st = sync.config(brain), sync.state(brain)
        with sync.held(brain, 2):
            sync.commitLocal(brain, cfg)
        if live(brain, cfg, st):
            background(brain, "push")
        elif time.time() - st.get("lastPresence", 0) > sync.PRESENCE_EVERY:
            background(brain, "presence")
    except (lock.Busy, GitError, sync.SyncError, OSError) as e:
        if not isinstance(e, lock.Busy):
            sync.recordError(brain, e)


def end(brain: Path) -> None:
    """Session end: the links pass (links/auto.py), then push. With sync on, the sync job runs the pass first (so
    its edits go out in the same push); else the pass gets its own background process."""
    if not active(brain):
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
    """Hook entry (hooks/sessionEnd.py): the input is not needed; Antigravity would expect `{}`."""
    import sys  # noqa: PLC0415
    from core import paths  # noqa: PLC0415
    try:
        sys.stdin.buffer.read()
    except (OSError, ValueError):
        pass
    end(paths.ROOT)
    if "antigravity" in sys.argv:
        sys.stdout.write("{}")


def runBackground(brain: Path, what: str) -> None:
    """The detached part (brain sync bg <what>): push, presence or end; errors go to state.json."""
    cfg = sync.config(brain)
    try:
        with sync.held(brain, 30):
            if what == "end":
                try:
                    from links import auto  # noqa: PLC0415
                    auto.afterSession(brain)
                except Exception:  # never let the links pass stop the push
                    pass
            if what in ("push", "end"):
                sync.commitLocal(brain, cfg)
                sync.fetch(brain, cfg)
                sync.rebase(brain, cfg)
                sync.pushNow(brain, cfg)
            if what == "end":
                sync.updateState(brain, lastActivity=time.time() - sync.PRESENCE_STALE)  # this session is over
            st = sync.state(brain)
            sync.setPresence(brain, cfg, time.time() - st.get("lastActivity", 0) < sync.PRESENCE_STALE)
    except (lock.Busy, GitError, sync.SyncError, OSError) as e:
        sync.recordError(brain, e)
