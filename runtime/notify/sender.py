"""Carries what hook.py wrote down to the server, in a process of its own: the agent waits for nothing. One entry goes when the user
has not touched this computer for AWAY seconds; when they have since it happened, they are here and it is dropped. No connection:
it stays in <data>/notify/<brain key>/out/ and is tried again, for a while by this process, later by the next hook or the sync
service; after OLD hours it is no news any more."""

import hashlib
import json
import os
import time
from contextlib import suppress
from pathlib import Path

import host
from core import features, fsUtil, lock, paths
from devices import connect
from notify import presence

AWAY = 60
OLD = 12 * 3600
AGAIN = 600  # seconds between two starts for what an earlier one could not send
WAITS = (10, 30, 120, 300, 600)  # seconds between two tries without a connection


def home(brain: Path) -> Path:
    key = hashlib.sha1(str(Path(brain).resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return paths.DATA_DIR / "notify" / key


def waiting(brain: Path) -> list[Path]:
    return sorted((home(brain) / "out").glob("*.json"))


def start(brain: Path, onlyIfWaiting: bool = False) -> None:
    """onlyIfWaiting: for what is left from before (each message to an agent, and the sync service every few seconds, ask for it)."""
    if os.environ.get("BRAIN_NO_BACKGROUND") or onlyIfWaiting and not waiting(brain):
        return
    stamp = home(brain) / "startedAt"
    with suppress(OSError):
        if onlyIfWaiting and 0 <= time.time() - stamp.stat().st_mtime < AGAIN:
            return
    with suppress(OSError):
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text("", encoding="utf-8")
    host.detach(["-I", str(Path(brain) / paths.RUNTIME_DIR / "brain.py"), "notify", "send", "--brain", str(brain)])


def clear(brain: Path) -> None:
    """Switched off: nothing of it stays."""
    for f in [*waiting(brain), *(home(brain) / "turns").glob("*.json"), home(brain) / "startedAt"]:
        with suppress(FileNotFoundError):
            fsUtil.unlink(f)


def ready(entry: dict, now: float) -> bool | None:
    """True: send it, None: wait a little, False: the user is here."""
    idle = presence.idle(entry.get("tty") or None)
    if idle is None or entry["at"] > now + 60:  # not known, or the clock was set back since
        return True
    if now - idle > entry["at"] + 1:
        return False
    return True if idle >= AWAY else None


def send(brain: Path, pause=time.sleep, clock=time.time) -> int:
    """How many arrived."""
    sent, tries = 0, 0
    try:
        with lock.held(brain, "notify", 5):
            while (files := waiting(brain)) and features.isOn(brain, "notify"):
                conn, waits, offline = connect.read(brain), False, False
                if not conn:
                    clear(brain)
                    break
                for f in files:
                    try:
                        entry = json.loads(fsUtil.readText(f))
                        old = clock() - entry["at"] > OLD
                    except (OSError, ValueError, KeyError, TypeError):
                        old = True
                    what = False if old else ready(entry, clock())
                    if what is None:
                        waits = True
                        continue
                    if what:
                        try:
                            connect.told(brain, connect.ask(conn, "event", {k: entry.get(k) for k in ("id", "kind", "title", "text", "at")}, 20))
                            sent += 1
                        except connect.LinkError as e:
                            if e.code != "badInput":  # not taken now: it stays
                                offline = True
                                continue
                    fsUtil.unlink(f)
                if offline:
                    if tries >= len(WAITS):
                        break
                    for _ in range(WAITS[tries] // 5):  # something new: maybe the connection is back
                        pause(5)
                        if set(waiting(brain)) - set(files):
                            break
                    tries += 1
                elif waits:
                    pause(5)
    except lock.Busy:  # another one is at it and looks again before it ends
        pass
    return sent
