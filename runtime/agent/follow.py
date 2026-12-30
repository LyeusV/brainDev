"""What was said in a session of the page outside of it (in a terminal, in an editor) comes into its journal, so the page shows it too.

Whether there is something: the agent's own file of the session changed. Claude's says of each line which program wrote it; it is read on from
where the last look ended. Codex and Antigravity are asked for the whole talk; what the page knows is found in it by the user's messages.
In the session: seen (its file at the last look), mark (Claude: bytes, the others: messages read so far), upTo (our number then), tail (how
much of the last text), steps (how many of the agent's steps were there, not Claude), filled (what was said there before the page looked is in too; 2: with
the steps). What is older than something the page has says after which number it belongs (place), a step that came later than what was said around it
right after which one (behind): the journal only grows, the page puts it there."""

import threading
import time

from agent import folders
from agent.journal import cut, entry, newest
from core import hookSafe

EVERY = 3  # seconds
QUIET = 6  # seconds a file does not change before a program is started to read it
PATIENCE = 15  # seconds a message of the page waits for this at most


class Follow:
    def __init__(self, c, driver):
        self.c, self.driver, self.one = c, driver, threading.Lock()
        self.files, self.still, self.hurry, self.thread, self.at = {}, {}, {}, None, 0.0

    def sign(self, m: dict) -> list | None:
        """Its file as it is now; None: there is none."""
        if not m.get("native"):
            return None
        found, at = self.files.get(m["id"], ([], -1e9))
        if not found and time.monotonic() - at > 60:
            found = self.driver(m["agent"]).record(m["cwd"], m["native"])
            self.files[m["id"]] = found, time.monotonic()
        out = []
        for f in found:
            try:
                s = f.stat()
                out += [s.st_size, s.st_mtime_ns] if s.st_size else [0, 0]
            except OSError:
                out += [0, 0]
        return out if any(out) else None

    def known(self, m: dict, s: list) -> bool:
        return s == m.get("seen") and bool(m.get("filled") == 2 or not hasattr(self.driver(m["agent"]), "since"))

    # ---- when ----
    def tick(self) -> None:
        if time.monotonic() - self.at >= EVERY and not (self.thread and self.thread.is_alive()):
            self.at = time.monotonic()
            self.thread = threading.Thread(target=self.look, daemon=True)
            self.thread.start()

    def look(self) -> None:
        for m in list(self.c.book.meta.values()):
            if self.c.ending.is_set():
                return
            try:
                s = self.sign(m)
                if s is None or self.known(m, s) or m["id"] in self.c.jobs:
                    continue
                if not hasattr(self.driver(m["agent"]), "since"):
                    was = self.still.get(m["id"])
                    if not was or was[0] != s:
                        self.still[m["id"]] = s, time.monotonic()
                        continue
                    if time.monotonic() - was[1] < QUIET:
                        continue
                self.take(m, s)
            except Exception as e:  # noqa: BLE001  the other sessions go on
                hookSafe.record("agent.follow", e)

    def first(self, m: dict, order: str) -> bool:
        """True: a message of the page waits a moment, what was said there before it comes first."""
        ident = m["id"]
        now = self.hurry.get(ident)
        if now and now["order"] == order:
            return not now["done"].is_set() and time.monotonic() - now["at"] < PATIENCE
        s = self.sign(m)
        if s is None or s == m.get("seen"):
            return False
        now = self.hurry[ident] = {"order": order, "at": time.monotonic(), "done": threading.Event()}

        def look() -> None:
            try:
                self.take(m, s)
            except Exception as e:  # noqa: BLE001  the message goes on without it
                hookSafe.record("agent.follow", e)
            finally:
                now["done"].set()
        threading.Thread(target=look, daemon=True).start()
        return True

    def ours(self, m: dict) -> None:
        """A turn of the page is over: that its file changed is no news. (Claude's says itself which lines are ours.)"""
        if not hasattr(self.driver(m["agent"]), "since") and (s := self.sign(m)):
            self.c.book.set(m["id"], seen=s)

    # ---- what ----
    def take(self, m: dict, s: list) -> None:
        with self.one:
            if self.known(m, s) or not folders.allowed(self.c.brain, m["cwd"]):
                return
            d, new, now, last = self.driver(m["agent"]), [], {}, m["last"]
            try:
                if hasattr(d, "since"):
                    page = self.c.book.read(m["id"])
                    if m.get("filled") == 2:
                        new, now["mark"] = d.since(m["cwd"], m["native"], m.get("mark"), m["at"])
                    else:
                        new, now["mark"] = d.since(m["cwd"], m["native"], None, page[0]["at"] - 1 if page else 0)
                        now["filled"] = 2
                    new = placed(new, page)
                elif m.get("mark") is not None or s[1] // 10**9 > m["at"] + 60:
                    whole, page = d.told(m["cwd"], m["native"]), self.c.book.read(m["id"], m.get("upTo", 0))
                    new, now = beyond([(x[0], cut(x[1])) for x in whole if x[0] in ("user", "text")], page, m.get("mark"), m.get("tail", 0))
                    new, now["steps"] = withSteps(new, whole, m.get("steps"), not own(page))
            except Exception as e:  # noqa: BLE001  at its next change again, from the same place
                hookSafe.record("agent.follow", e)
                new, now = [], {"upTo": m.get("upTo", 0)}  # what the page said since then is still to be found in the talk
            with self.c.lock:
                if m["id"] in self.c.jobs or self.c.book.meta.get(m["id"]) is not m or m["last"] != last:
                    return  # the page works in it again: later
                if new and m.get("routine") and not m.get("talked"):
                    now["talked"] = True
                was = m["at"]
                for kind, what, ident, at, *where in newest(new):
                    self.c.book.add(m["id"], kind, **entry(kind, what, ident), **({"there": True} if kind == "user" else {}), **({"at": at} if at else {}), **(where[0] if where else {}))
                if new and all(x[3] for x in new):  # the list goes by when something was said, not by when it was found
                    now["at"] = max(was, *(x[3] for x in new))
                self.c.book.set(m["id"], **{"seen": s, "upTo": m["last"], **now})


def placed(new: list, page: list) -> list:
    """What the page does not have. What is older than something of the page itself says after which number it comes (place); a step between
    two texts that are here already says which one it follows (behind)."""
    ours, there = [], {}
    for e in page:
        if e.get("there") or str(e.get("id")).startswith("there"):
            there.setdefault((e["t"], e.get("id") or (e.get("text"), e["at"])), e["n"])
        else:
            ours.append((e["at"], e["n"]))
    out, last = [], None
    for x in new:
        said, here = x[0] in ("user", "text"), there.get((x[0], (cut(x[1]), x[3]) if x[0] == "user" else x[2]))
        if said:
            last = here
        if here:
            continue
        n = next((n for at, n in reversed(ours) if at <= x[3]), 0)
        out.append((*x, {"behind": last}) if last and not said else (*x, {"place": n}) if ours and x[3] and n < ours[-1][1] else x)
    return out


def own(page: list) -> list:
    """The messages of the page itself that its agent got."""
    back = {e.get("order") for e in page if e["t"] == "back"}
    return [e for e in page if e["t"] == "user" and not e.get("old") and e.get("order") not in back]


def withSteps(new: list, whole: list, had: int | None, alone: bool) -> tuple[list, int]:
    """(what is new of the talk with the steps in between, how many steps there are now). had: how many there were at the last look; alone: the
    page said nothing since then, so each new step was done outside of it."""
    first = int(new[0][2][5:]) if new else None
    talk, wanted, out, count, n = dict((int(x[2][5:]), x) for x in new), 0 if alone and had is not None else None if first is None else first + 1, [], 0, 0
    for kind, what, ident in whole:
        if kind in ("user", "text"):
            if n in talk:
                out.append(talk[n])
            n += 1
        else:
            count += 1
            if wanted is not None and n >= wanted and count > (had or 0):
                out.append((kind, what, f"there{kind[0]}{ident}", 0))
    return out, count


def same(text: str, e: dict) -> bool:
    """The agent has this message of the page, maybe with the names of its files or a routine's rules around it."""
    a, b = " ".join(text.split()), " ".join(cut(e.get("text") or "").split())
    return a == b or not b or b in a and (len(b) >= 20 or bool(e.get("files") or e.get("with")))


def beyond(talk: list, page: list, mark: int | None, tail: int) -> tuple[list, dict]:
    """([(kind, text, id, at)], what the session keeps): what the page does not know of a whole talk [(kind, text)]."""
    mine = own(page)
    pos, found, grown = min(mark or 0, len(talk)), False, []
    if mark is None:  # from before there was a mark: the last one the page knows
        users = [e for e in page if e["t"] == "user"]
        at = next((n for n in range(len(talk) - 1, -1, -1) if users and talk[n][0] == "user" and same(talk[n][1], users[-1])), None)
        pos, found = (len(talk), False) if at is None else (at + 1, True)
    else:
        for e in mine:
            at = next((n for n in range(pos, len(talk)) if talk[n][0] == "user" and same(talk[n][1], e)), None)
            if at is not None:
                pos, found = at + 1, True
        if mine and not found:  # not to be told apart: rather nothing than all of it twice
            pos = len(talk)
    if found:  # the answer to it is here already
        while pos < len(talk) and talk[pos][0] != "user":
            pos += 1
    elif not mine and tail and pos and talk[pos - 1][0] == "text" and len(talk[pos - 1][1]) > tail:
        grown = [("text", talk[pos - 1][1][tail:], f"there{pos - 1}", 0)]
    new = grown + [(kind, text, f"there{n}", 0) for n, (kind, text) in enumerate(talk[pos:], pos)]
    return new, {"mark": len(talk), "tail": len(talk[-1][1]) if new and talk[-1][0] == "text" else 0 if mine or not talk else tail}
