"""What the web server knows about the devices that open the page and the computers that connect to it: <data>/web/<brain
key>/devices.json, and the log deviceLog.jsonl (LOG_DAYS). Outside the brain, not synced, on the server only (K6: lost, every
device is new again and has to be approved again).

devices.json: {"devices": {id: {pub, name, lang, first, seen, ip, country, push?, detail}}, "machines": {id: {name, os, seen,
service, approved: [device ids], revoked: [...], codesUntil}}, "gone": {removed computer: devices it had approved}, "vapid": private key, "seq": n, "notices": [...]}."""

import copy
import json
import threading
import time
from pathlib import Path

from core import fsUtil
from web import caller, control
from web.panels.base import PanelError

FILE, LOG = "devices.json", "deviceLog.jsonl"
LOG_DAYS = 90
LOG_BYTES = 6_000_000  # trimmed then, also when nobody looks at it
LOG_MAX = 20_000  # lines: somebody who knocks all day cannot fill the disk
FORGET_DAYS = 90  # a device not seen for so long is no device any more
UNUSED_DAYS = 30  # its approval ends (the computer decides: devices/codes.py)
_lock = threading.RLock()


def folder(brain: Path) -> Path:
    return control.stateDir(brain)


def read(brain: Path) -> dict:
    """Not to be read now is not "empty": what is written after it would take every device away. A damaged file is put aside."""
    path = folder(brain) / FILE
    with _lock:
        try:
            raw = fsUtil.currentBytes(path)
        except OSError:
            raise PanelError(503, "busy") from None
        try:
            data = json.loads(raw or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            data = {}
            fsUtil.replace(path, path.with_name(FILE + ".damaged"))
        for key, empty in (("devices", {}), ("machines", {}), ("gone", {}), ("notices", []), ("seq", 0)):
            if not isinstance(data.get(key), type(empty)):
                data[key] = copy.copy(empty)
        return data


class edit:
    """with edit(brain) as data: change it; written at the end, unless the block raised."""

    def __init__(self, brain: Path):
        self.brain = brain

    def __enter__(self) -> dict:
        _lock.acquire()
        try:
            self.data = read(self.brain)
        except BaseException:
            _lock.release()
            raise
        self.was = json.dumps(self.data)
        return self.data

    def __exit__(self, kind, *_) -> None:
        try:
            if kind is None and (text := json.dumps(self.data)) != self.was:
                fsUtil.atomicWrite(folder(self.brain) / FILE, text)
                private(folder(self.brain) / FILE)
        finally:
            _lock.release()


def private(path: Path) -> None:
    """Only this user may read it (Windows: the data folder is the user's already)."""
    try:
        path.chmod(0o600)
    except OSError:
        pass


def log(brain: Path, what: str, name: str = "", **more) -> None:
    """One line: when, what, the device or computer, where from. No text of notes or jobs."""
    c = caller.now()
    line = {"at": int(time.time()), "what": what, "name": name[:80], "ip": c["ip"], "country": c["country"], **more}
    path = folder(brain) / LOG
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.touch(mode=0o600)
        elif path.stat().st_size > LOG_BYTES:
            logged(brain)
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({k: v for k, v in line.items() if v != ""}, ensure_ascii=False) + "\n")
        private(path)


def logged(brain: Path, now: float | None = None) -> list[dict]:
    """The log, newest first; what is older than LOG_DAYS is taken out of the file."""
    path, first = folder(brain) / LOG, (now or time.time()) - LOG_DAYS * 86400
    with _lock:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        found = []
        for line in lines:
            try:
                x = json.loads(line)
                if isinstance(x, dict) and x["at"] >= first:
                    found.append(x)
            except (ValueError, KeyError, TypeError):
                continue
        found = found[-LOG_MAX:]
        if len(found) < len(lines):
            fsUtil.atomicWrite(path, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in found))
            private(path)
        return found[::-1]
