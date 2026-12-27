"""What this computer knows about the work it was given: <data>/agent/<brain key>/ (this user's, outside the brain, not synced).

  sessions/<id>.json    {id, agent, native (the agent's own session id), cwd, title, model, effort, mode, state, made, at, last}
  sessions/<id>.jsonl   what happened, numbered from 1; the phone asks for what comes after the number it has
  files/<id>/           pictures and files that came with a message
  done.json             the messages already taken (each runs once, also when it is delivered twice), and an id of this list ("since"):
                        an order names it, so one from before the list was lost or agents were switched off does not run again
  folders.json          folders the user added

An entry: {"n": 7, "at": 1790000000, "t": ...}
  user {text, files, by}; text {id, add}: a piece of an answer, the pieces of one id belong together; think {id, add};
  tool {id, name, title, input}, toolEnd {id, ok, out}; ask {id, what, ...}, answered {id, by, say}; note {text}; end {how, error}"""

import hashlib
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
    fsUtil.atomicWrite(path, json.dumps(data, ensure_ascii=False) + "\n")


def cut(text, limit: int = LONG) -> str:
    text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)
    return text if len(text) <= limit else f"{text[:limit * 3 // 4]}\n... ({len(text) - limit} more characters) ...\n{text[-limit // 4:]}"


def short(text: str, limit: int = 80) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


class Journal:
    """All sessions of one brain on this computer. news: called after each entry."""

    def __init__(self, brain: Path, news=lambda: None):
        self.dir, self.news, self.lock = home(brain), news, threading.RLock()
        self.meta = {}
        for f in (self.dir / "sessions").glob("*.json"):
            m = load(f, {})
            if m.get("id") != f.stem or not ID.fullmatch(f.stem):
                continue
            m["last"] = max((e["n"] for e in self.read(f.stem)), default=0)
            self.meta[f.stem] = m

    def file(self, ident: str, ending: str) -> Path:
        if not ID.fullmatch(ident):
            raise ValueError(ident)
        return self.dir / "sessions" / f"{ident}.{ending}"

    def read(self, ident: str, after: int = 0, limit: int = 1 << 30) -> list[dict]:
        """The entries after a number. A line cut off by a power failure is left out."""
        out, size = [], 0
        try:
            with open(self.file(ident, "jsonl"), encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        e = json.loads(line)
                        fresh = e["n"] > max(after, out[-1]["n"] if out else 0)
                    except (ValueError, KeyError, TypeError):
                        continue
                    if fresh:
                        size += len(line)
                        if out and size > limit:
                            break
                        out.append(e)
        except OSError:
            pass
        return out

    def make(self, ident: str, **more) -> dict:
        with self.lock:
            now = int(time.time())
            m = self.meta[ident] = {"id": ident, "native": "", "state": "idle", "made": now, "at": now, "last": 0, **more}
            save(self.file(ident, "json"), m)
            return m

    def set(self, ident: str, **now) -> None:
        with self.lock:
            m = self.meta.get(ident)
            if m is not None and any(m.get(k) != v for k, v in now.items()):
                m.update(now)
                save(self.file(ident, "json"), m)
                self.news()

    def add(self, ident: str, t: str, **more) -> int:
        with self.lock:
            m = self.meta.get(ident)
            if m is None:
                return 0
            path = self.file(ident, "jsonl")
            n, cutOff = m["last"] + 1, False
            try:
                with open(path, "rb") as f:
                    f.seek(-1, 2)
                    cutOff = f.read(1) != b"\n"  # the last write was cut off: its rest must not swallow this one
            except OSError:
                pass
            with open(path, "a", encoding="utf-8", errors="replace", newline="\n") as f:
                f.write(("\n" if cutOff else "") + json.dumps({"n": n, "at": int(time.time()), "t": t, **more}, ensure_ascii=False) + "\n")
            m["last"], m["at"] = n, int(time.time())
        self.news()
        return n

    def drop(self, ident: str) -> None:
        with self.lock:
            if self.meta.pop(ident, None) is not None:
                for f in (self.file(ident, "json"), self.file(ident, "jsonl"), *(self.dir / "files" / ident).glob("*")):
                    try:
                        fsUtil.unlink(f)
                    except OSError:
                        pass
        self.news()

    def tidy(self, now: float) -> None:
        for m in [m for m in self.meta.values() if now - m.get("at", 0) > KEEP_DAYS * 86400 and m.get("state") not in ("running", "asks")]:
            self.drop(m["id"])

    # --- messages taken ---
    def since(self) -> str:
        with self.lock:
            found = load(self.dir / "done.json", {}).get("since")
            if not isinstance(found, str):
                found = secrets.token_hex(8)
                save(self.dir / "done.json", {"since": found})
            return found

    def taken(self, ident: str) -> bool:
        return ident in load(self.dir / "done.json", {})

    def take(self, ident: str) -> None:
        with self.lock:
            now = time.time()
            since, was = self.since(), load(self.dir / "done.json", {})
            save(self.dir / "done.json", {"since": since, **{k: v for k, v in was.items() if k != "since" and now - v < KEEP_DONE}, ident: int(now)})
