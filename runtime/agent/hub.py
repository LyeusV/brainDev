"""What the server keeps for the agents of the user's computers (link.py: their side, panel.py: the page's): <data>/web/<brain key>/agent/,
outside the brain, not synced. It carries and copies; a computer checks every order itself (orders.py) and has the originals.

  server.json            {id}: a new one tells the computers that this server knows nothing
  <computer>.json        {folders, agents, sessions: {id: what journal.py knows of it}, orders: [...]}
  logs/<session>.jsonl   the copy of its journal
  files/<sha256>         files of messages and files the agents gave (FILE_DAYS); <sha256>.<computer>: one that is on its way

An order that waits: {id, device, order, sig, at, kind, session, text, given, refused?}; the first four go to the computer as they came."""

import bisect
import json
import secrets
import shutil
import threading
import time
from collections import deque
from pathlib import Path

from agent.journal import ID
from core import fsUtil
from devices import store
from web.panels.base import PanelError

FILE_DAYS = 30  # also how long the page can show the pictures of a message and give out a file (web/src/features/agent/chat.ts)
FILE_MAX, FILES_MAX = 20 * 1024 * 1024, 2 << 30  # bytes of one, of all: an agent that gives files without end stops there
FILES = threading.Lock()
QUIET = 30  # seconds without a request: the computer is off or has no connection
FORGET = 90 * 86400
FREE = 500_000_000  # bytes that stay free on the server
WAITING = 300  # orders of one computer
CHANGED = threading.Condition(threading.RLock())
_hubs: dict = {}


def of(brain: Path) -> "Hub":
    with CHANGED:
        key = str(store.folder(brain))
        if key not in _hubs or not _hubs[key].dir.exists():
            _hubs[key] = Hub(brain)
        return _hubs[key]


def clear(brain: Path) -> None:
    with CHANGED:
        _hubs.pop(str(store.folder(brain)), None)
        shutil.rmtree(store.folder(brain) / "agent", **fsUtil.RMTREE_READONLY)


def room(brain: Path) -> None:
    """The server's disk is never filled by this."""
    if shutil.disk_usage(store.folder(brain)).free < FREE:
        raise PanelError(409, "diskFull")


def load(path: Path) -> dict:
    try:
        data = json.loads(fsUtil.currentBytes(path) or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def texts(path: Path) -> list[str]:
    """What was said in a session: the messages and the answers, not the steps. For searching; the end may just be written."""
    try:
        raw = path.read_bytes()
    except OSError:
        return []
    out, open_ = [], {}
    for line in raw.splitlines():
        if b'"t": "text"' not in line and b'"t": "user"' not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("t") == "user":
            out.append(str(e.get("text") or ""))
        elif e.get("t") == "text":  # an answer comes in pieces
            if e.get("id") not in open_:
                open_[e.get("id")] = len(out)
                out.append("")
            out[open_[e.get("id")]] += str(e.get("add") or "")
    return out


class Log:
    """The copy of one journal: its lines, and where each number begins in the file."""

    def __init__(self, path: Path):
        self.path, self.numbers, self.places, self.size = path, [], [], 0
        try:
            raw = path.read_bytes()
        except OSError:
            raw = b""
        for line in raw.splitlines(keepends=True):
            try:
                n = json.loads(line)["n"]
            except (ValueError, KeyError, TypeError):
                break
            if not line.endswith(b"\n"):
                break
            self.numbers.append(n)
            self.places.append(self.size)
            self.size += len(line)

    @property
    def last(self) -> int:
        return self.numbers[-1] if self.numbers else 0

    def add(self, after: int, entries: list) -> list[dict]:
        """The ones that are new. after: the number before the first of them; more than what is here: something is missing in between, nothing
        is taken and the computer sends from our last number."""
        if after > self.last:
            return []
        fresh, last = [], self.last
        for e in entries:
            if isinstance(e, dict) and isinstance(e.get("n"), int) and e["n"] > last and isinstance(e.get("t"), str):
                fresh.append(e)
                last = e["n"]
        if fresh:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            lines = [json.dumps(e, ensure_ascii=False).encode("utf-8", "replace") + b"\n" for e in fresh]
            with open(self.path, "r+b" if self.path.exists() else "wb") as f:
                f.seek(self.size)
                f.truncate()  # the rest of a line that a power cut broke off
                f.write(b"".join(lines))
            store.private(self.path)
            for e, line in zip(fresh, lines):
                self.numbers.append(e["n"])
                self.places.append(self.size)
                self.size += len(line)
        return fresh

    def read(self, after: int, limit: int) -> list[dict]:
        """What comes after a number, up to limit bytes; pieces of one text are put together."""
        at = bisect.bisect_right(self.numbers, after)
        if at >= len(self.numbers):
            return []
        end = bisect.bisect_left(self.places, self.places[at] + limit, at + 1)
        with open(self.path, "rb") as f:
            f.seek(self.places[at])
            raw = f.read((self.places[end] if end < len(self.places) else self.size) - self.places[at])
        out = []
        for line in raw.splitlines():
            e = json.loads(line)
            if out and e["t"] in ("text", "think") and (out[-1]["t"], out[-1].get("id")) == (e["t"], e.get("id")):
                out[-1] = {**out[-1], "n": e["n"], "from": out[-1].get("from", out[-1]["n"]), "add": out[-1].get("add", "") + e.get("add", "")}
            else:
                out.append(e)
        return out


class Hub:
    """Everything under CHANGED."""

    def __init__(self, brain: Path):
        self.brain, self.dir = Path(brain), store.folder(brain) / "agent"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.id = load(self.dir / "server.json").get("id")
        if not isinstance(self.id, str):
            self.id = secrets.token_hex(8)
            fsUtil.atomicWrite(self.dir / "server.json", json.dumps({"id": self.id}) + "\n")
        self.machines, self.logs = {}, {}
        for f in self.dir.glob("*.json"):
            if f.name != "server.json":
                m = load(f)
                self.machines[f.stem] = {"folders": [], "agents": [], "sessions": {}, "orders": [], "at": 0, **m}
        self.heard, self.open, self.watching, self.looks, self.turns = {}, {}, {}, {}, {}
        self.past, self.dropped = deque(maxlen=1000), deque(maxlen=1000)  # orders that were done; ones taken back before they arrived
        self.count, self.boot = 0, secrets.token_hex(4)  # turns: {device: how often its page looked away}

    # --- the page looks at rev: another one means that something but the texts changed ---
    def rev(self) -> str:
        return f"{self.boot}.{self.count}.{''.join('1' if self.online(m) else '0' for m in sorted(self.machines))}"

    def changed(self) -> None:
        self.count += 1
        CHANGED.notify_all()

    def online(self, machine: str) -> bool:
        return self.open.get(machine, 0) > 0 or time.monotonic() - self.heard.get(machine, -1e9) < QUIET

    def machine(self, ident: str) -> dict:
        return self.machines.setdefault(ident, {"folders": [], "agents": [], "sessions": {}, "orders": [], "at": 0})

    def save(self, ident: str) -> None:
        path = self.dir / f"{ident}.json"
        self.machines[ident]["at"] = int(time.time())
        fsUtil.atomicWrite(path, json.dumps(self.machines[ident], ensure_ascii=False) + "\n")
        store.private(path)

    def log(self, session: str) -> Log:
        if not ID.fullmatch(session):
            raise ValueError(session)
        if session not in self.logs:
            self.logs[session] = Log(self.dir / "logs" / f"{session}.jsonl")
        return self.logs[session]

    def owner(self, session) -> str | None:
        return next((i for i, m in self.machines.items() if session in m["sessions"]), None) if isinstance(session, str) else None

    def dropSession(self, session: str) -> None:
        self.logs.pop(session, None)
        self.remove(self.dir / "logs" / f"{session}.jsonl")

    def forget(self, ident: str) -> None:
        for s in list(self.machines.pop(ident, {}).get("sessions", {})):
            self.dropSession(s)
        self.remove(self.dir / f"{ident}.json")
        self.changed()

    @staticmethod
    def remove(path: Path) -> None:
        try:
            fsUtil.unlink(path)
        except OSError:
            pass

    def tidy(self) -> None:
        now = time.time()
        for ident in [i for i, m in self.machines.items() if now - m["at"] > FORGET and not self.online(i)]:
            self.forget(ident)
        for f in (self.dir / "files").glob("*"):
            try:
                old = now - f.stat().st_mtime > FILE_DAYS * 86400
            except OSError:
                continue
            if old:
                self.remove(f)
