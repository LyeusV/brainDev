"""What this computer knows about the work it was given: <data>/agent/<brain key>/ (this user's, outside the brain, not synced).

  sessions/<id>.json    {id, agent, native (the agent's own session id), cwd, title, model, effort, mode, state, made, at, last}
  sessions/<id>.jsonl   what happened, numbered from 1; the phone asks for what comes after the number it has
  changes/<id>/         what changes.py needs while an agent works in that session
  files/<id>/           pictures and files that came with a message; copies of files on their way into the chat ("gives" of the session)
  done.json             the messages already taken (each runs once, also when it is delivered twice) with what was said to them, and an id of this list ("since"):
                        an order names it, so one from before the list was lost or agents were switched off does not run again
  folders.json          folders the user added

An entry: {"n": 7, "at": 1790000000, "t": ...}
  user {text, files, with: [{name, sha}], by, now?: given while it worked, there?: written outside the page (follow.py)}; place?: it belongs after this number, not at the end, back {order}: it did not get that one, it waits again; text {id, add}: a piece of an answer, the pieces of one id belong together; think {id, add};
  tool {id, name, title, input}, toolEnd {id, ok, out}, both and think also behind?: it belongs right after the entry with this number (follow.py); ask {id, what, ...}, answered {id, by, say}; note {text}; file {id, name, sha, size, error?}: for the user (give.py); changed {id, files: [{path, was?, how, plus, minus, diff, cut?}], all?}: in its folder while it worked (changes.py); quiet {seconds}: no sign of it for so long; end {how, error}"""

import errno
import hashlib
import itertools
import json
import re
import secrets
import threading
import time
from pathlib import Path

from core import fsUtil, paths

ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
KEEP_DONE = 9 * 86400
KEEP_DAYS = 90  # sessions nobody touched for so long go; the agent's own copy stays
LONG = 12_000  # characters of one input or output of a tool
HELD = 10  # seconds a file that cannot be written is waited for; then work goes on without it (a full disk)
ASIDE = "aside"  # a file named as a session: a terminal asks the connector to stop its work
STATES = ("idle", "running", "asks", "failed", "stopped")


def home(brain: Path) -> Path:
    key = hashlib.sha1(str(Path(brain).resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return paths.DATA_DIR / "agent" / key


def load(path: Path, empty):
    try:
        data = json.loads(fsUtil.currentBytes(path) or b"null")
    except (OSError, ValueError):
        return empty
    return data if isinstance(data, type(empty)) else empty


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(path, (json.dumps(data, ensure_ascii=False) + "\n").encode("utf-8", "replace"))  # half an emoji fits in no file


def cut(text, limit: int = LONG) -> str:
    text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)
    return text if len(text) <= limit else f"{text[:limit * 3 // 4]}\n... ({len(text) - limit} more characters) ...\n{text[-limit // 4:]}"


TOLD = (2000, 2_000_000)  # entries and characters of what was said and done elsewhere that are taken at once


def entry(kind: str, what, ident: str) -> dict:
    """One of what an agent told of its session (told, since) as an entry."""
    if kind == "user":
        return {"text": cut(what), "old": True}
    if kind == "tool":
        return {"id": ident, "name": what["name"], "title": cut(what["title"] or "", 300), "input": cut("" if what["input"] is None else what["input"])}
    return {"id": ident, "ok": what["ok"], "out": cut(what["out"])} if kind == "toolEnd" else {"id": ident, "add": cut(what)}


def newest(told: list) -> list:
    """[(kind, what, ...)] without the oldest steps when it is too much at once; what was said stays before what was done."""
    count, size = TOLD[0] - sum(x[0] in ("user", "text") for x in told), TOLD[1]
    out = []
    for x in reversed(told):
        if x[0] not in ("user", "text"):
            e = entry(*x[:3])
            count, size = count - 1, size - sum(len(v) for v in e.values() if isinstance(v, str))
            if count < 0 or size < 0:
                count = -1
                continue
        out.append(x)
    return out[::-1][-TOLD[0]:]


def short(text: str, limit: int = 80) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


class Journal:
    """All sessions of one brain on this computer. news: called after each entry. What happens is known here at once and written at once; a
    file that cannot be written now (another program holds it, the disk is full) gets it later (settle), and nobody who adds has to care."""

    def __init__(self, brain: Path, news=lambda: None, wait: float = 5):
        """wait: seconds for a file that cannot be read now; then OSError. Never as if it were not there."""
        self.dir, self.news, self.lock = home(brain), news, threading.RLock()
        self.meta, self.lines, self.dirty, self.gone, self.held = {}, {}, set(), set(), {}
        self.lost = set()  # sessions whose last entries did not reach the disk, although what the session is did (a power cut)
        self.list = patient(lambda: strict(self.dir / "done.json"), wait)
        for f in (self.dir / "sessions").glob("*.json"):
            m = patient(lambda f=f: strict(f), wait)
            if m.get("id") != f.stem or not ID.fullmatch(f.stem):
                continue
            last = max((e["n"] for e in patient(lambda f=f: self.read(f.stem, sure=True), wait)), default=0)
            if isinstance(m.get("last"), int) and m["last"] > last:
                self.lost.add(f.stem)
            m["last"] = last
            self.meta[f.stem] = m
        if not isinstance(self.list.get("since"), str):
            self.list = {"since": secrets.token_hex(8)}
            self.dirty.add("")
            self.settle()

    def file(self, ident: str, ending: str) -> Path:
        if not ID.fullmatch(ident):
            raise ValueError(ident)
        return self.dir / "sessions" / f"{ident}.{ending}"

    def read(self, ident: str, after: int = 0, limit: int = 1 << 30, sure: bool = False) -> list[dict]:
        """The entries after a number, up to limit bytes (at least one). A line cut off by a power failure is left out. sure: OSError when the
        file cannot be read."""
        out, size = [], 0
        with self.lock:
            waiting = list(self.lines.get(ident, []))  # before the file: what is written in between comes once, by its number
        try:
            with open(self.file(ident, "jsonl"), encoding="utf-8", errors="replace") as f:
                for line in itertools.chain(f, waiting):
                    try:
                        e = json.loads(line)
                        fresh = e["n"] > max(after, out[-1]["n"] if out else 0)
                    except (ValueError, KeyError, TypeError):
                        continue
                    if fresh:
                        size += len(line.encode("utf-8", "replace"))
                        if out and size > limit:
                            break
                        out.append(e)
        except FileNotFoundError:
            return [e for e in map(json.loads, waiting) if e["n"] > after]
        except OSError:
            if sure:
                raise
        return out

    # --- writing ---
    def _entries(self, ident: str) -> None:
        path, text = self.file(ident, "jsonl"), "".join(self.lines[ident])
        try:
            with open(path, "rb") as f:
                f.seek(-1, 2)
                if f.read(1) != b"\n":  # the last write was cut off: its rest must not swallow this one
                    text = "\n" + text
        except FileNotFoundError:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            if e.errno != errno.EINVAL:  # an empty file
                raise
        with open(path, "a", encoding="utf-8", errors="replace", newline="\n") as f:
            f.write(text)
        del self.lines[ident]
        if self.held.pop(ident, None):
            self.news()

    def settle(self) -> bool:
        """Writes what waits; True: nothing is left (a file to be deleted may be). The list of what was taken comes last: without it an order comes again, and is known by
        its id in the session."""
        with self.lock:
            left = False
            for ident in [*self.lines]:
                left |= not self._try(lambda: self._entries(ident))
            for ident in sorted(self.dirty, reverse=True):
                if not ident and left:
                    break
                if ident in self.lines:  # what it says stands on entries that are not written
                    continue
                if self._try(lambda: save(self.dir / "done.json", self.list) if not ident else save(self.file(ident, "json"), self.meta[ident])):
                    self.dirty.discard(ident)
                else:
                    left = True
            for f in [*self.gone]:
                if self._try(lambda: fsUtil.unlink(f)):
                    self.gone.discard(f)
            return not (self.lines or self.dirty)

    @staticmethod
    def _try(do) -> bool:
        try:
            do()
            return True
        except FileNotFoundError:
            return True
        except OSError:
            return False

    def make(self, ident: str, **more) -> dict:
        with self.lock:
            now = int(time.time())
            self.gone -= {self.file(ident, "json"), self.file(ident, "jsonl")}
            m = self.meta[ident] = {"id": ident, "native": "", "state": "idle", "made": now, "at": now,
                                     "last": max((e["n"] for e in self.read(ident)), default=0), **more}  # entries without it: it was not written before a crash
            self.dirty.add(ident)
            self.settle()
            return m

    def set(self, ident: str, **now) -> None:
        with self.lock:
            m = self.meta.get(ident)
            if m is not None and any(m.get(k) != v for k, v in now.items()):
                m.update(now)
                self.dirty.add(ident)
                self.settle()
                self.news()

    def add(self, ident: str, t: str, **more) -> int:
        with self.lock:
            m = self.meta.get(ident)
            if m is None:
                return 0
            n, now = m["last"] + 1, int(time.time())
            self.lines.setdefault(ident, []).append(json.dumps({"n": n, "at": now, "t": t, **more}, ensure_ascii=False) + "\n")
            m["last"], m["at"] = n, now
            if not self._try(lambda: self._entries(ident)):
                self.held.setdefault(ident, time.monotonic())
        self.news()
        return n

    def written(self, ident: str) -> bool:
        """All of this session is on the disk: when the program is killed now, the next one knows it."""
        with self.lock:
            return ident not in self.lines and ident not in self.dirty

    def last(self, ident: str) -> int:
        """The number up to which others may be told: what is not on the disk yet could get another number after a crash."""
        with self.lock:
            if ident not in self.meta:
                return 0
            if ident in self.lines and time.monotonic() - self.held.get(ident, 0) < HELD:
                return json.loads(self.lines[ident][0])["n"] - 1
            return self.meta[ident]["last"]

    def shift(self, ident: str, start: int, by: int) -> bool:
        """The entries after number start get higher ones: a power cut took lines from here that others have seen under those numbers."""
        with self.lock:
            m = self.meta.get(ident)
            if m is None:
                return True
            try:
                now = [{**e, "n": e["n"] + (by if e["n"] > start else 0)} for e in self.read(ident, sure=True)]
                fsUtil.atomicWrite(self.file(ident, "jsonl"), "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in now).encode("utf-8", "replace"))
            except OSError:
                return False
            self.lines.pop(ident, None)
            self.held.pop(ident, None)
            m["last"] += by
            return True

    def drop(self, ident: str) -> None:
        with self.lock:
            if self.meta.pop(ident, None) is not None:
                self.lines.pop(ident, None)
                self.held.pop(ident, None)
                self.dirty.discard(ident)
                self.gone |= {self.file(ident, "json"), self.file(ident, "jsonl"), *(self.dir / "files" / ident).glob("*")}
                self.settle()
        self.news()

    def tidy(self, now: float) -> None:
        """now: a clock that is known to be right."""
        for m in [m for m in list(self.meta.values()) if now - m.get("at", 0) > KEEP_DAYS * 86400 and m.get("state") not in ("running", "asks") and not m.get("queue")]:
            self.drop(m["id"])
        with self.lock:
            left = {k: v for k, v in self.list.items() if k == "since" or now - v[0] < KEEP_DONE}
            if left != self.list:
                self.list = left
                self.dirty.add("")

    # --- messages taken ---
    def since(self) -> str:
        return self.list["since"]

    def taken(self, ident: str) -> str | None:
        """What was said to it: "" (done) or why not; None: not seen yet."""
        found = self.list.get(ident)
        return found[1] if found and ident != "since" else None

    def take(self, ident: str, said: str = "") -> None:
        with self.lock:
            self.list[ident] = [int(time.time()), said]
            self.dirty.add("")
            self.settle()


def strict(path: Path) -> dict:
    """{} when there is no such file or it is damaged; OSError when it cannot be read now."""
    try:
        data = json.loads(fsUtil.currentBytes(path) or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def patient(read, wait: float):
    end = time.monotonic() + wait
    while True:
        try:
            return read()
        except OSError:
            if time.monotonic() > end:
                raise
            time.sleep(0.2)
