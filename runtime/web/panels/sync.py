"""Sync: git sync status (pending, other machines, service, warnings, conflicts, errors), "sync now", Drive.
Long jobs (Drive) run detached (brain sync bg ...); the page polls this panel for their result."""

import time

from core import fsUtil
from web.panels.base import PanelError

NAME = "sync"
SLOW = {"now"}  # git over the network: other requests do not wait for it (web/app.py)


def data(store, query: dict) -> dict:
    from sync import sync  # noqa: PLC0415
    from sync import service  # noqa: PLC0415
    st = sync.status(store.brain)
    state = sync.state(store.brain)
    st["serviceRunning"] = service.running(store.brain) if (store.brain / ".git").is_dir() else False
    st["driveRunning"] = bool(state.get("driveRunning")) and time.time() - float(state["driveRunning"]) < 3600
    st["driveTestRunning"] = bool(state.get("driveTestRunning")) and time.time() - float(state["driveTestRunning"]) < 600
    st["lastDriveTest"] = state.get("lastDriveTest")
    st["driveTestError"] = state.get("driveTestError")
    return fsUtil.masked(st) if store.hiddenRel("private/x") else st


def now(store, body: dict) -> dict:
    from sync import sync  # noqa: PLC0415
    if not sync.enabled(store.brain):
        raise PanelError(409, "syncOff")
    try:
        result = sync.syncNow(store.brain)
    except Exception as e:  # shown on the page; recorded in state.json too
        sync.recordError(store.brain, e)
        raise PanelError(502, "syncFailed") from e
    return {"result": result, **data(store, {})}


def background(store, what: str) -> dict:
    from sync import drive, hooks, sync  # noqa: PLC0415
    if not sync.config(store.brain).get("drive"):
        raise PanelError(409, "driveOff")
    try:
        drive.configured(store.brain)
    except drive.DriveError as e:
        raise PanelError(409, "driveOff") from e
    key = "driveRunning" if what == "drive" else "driveTestRunning"
    sync.updateState(store.brain, **{key: time.time()})
    hooks.background(store.brain, what)
    return data(store, {})


ACTIONS = {"now": now, "driveTest": lambda store, body: background(store, "drivetest"),
           "driveNow": lambda store, body: background(store, "drive")}
