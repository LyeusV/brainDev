"""Random talks with stand-in agents (runtime/agent/): several sessions at once, orders sent twice, connections that drop before or
after the server heard, questions that are answered (also twice), a journal that cannot be written for a moment, a server that starts again, a connector that ends or is killed.
At the end: every message is there once and in order, every one has one end, no number comes twice, what an agent said is whole (but
for the work that was cut off), and it got to each question what the user said."""

import contextlib
import io
import json
import random
import re
import threading
import time
from unittest import mock

from tests.suite.web import testAgent as T
from agent import connector, hub, journal

MESSAGES = 9


class Talk(T.TestCuts):
    def runTest(self):
        self.log = []

    def kill(self) -> None:
        """As if its process was gone: it writes, reads and says nothing more."""
        def dead(*_):
            raise OSError(5, "dead")
        self.log.append(f"killed; not written: {[(i[:4], len(x)) for i, x in self.c.book.lines.items()]}, {[i[:4] for i in self.c.book.dirty]}")
        self.c.book._entries = dead
        self.c.book.settle, self.c.take, self.c.tellOnce = lambda: False, lambda *_: None, lambda *_: False
        self.c.ending.set()
        for work in list(self.c.jobs.values()):
            work.stop()
        self.thread.join(20)

    def talk(self, seed: int) -> str | None:
        r, save, real, until = random.Random(seed), journal.save, open, {}

        def check(path):
            """Another program (a virus scanner, a sync) holds this file for a while."""
            if "sessions" not in str(path) and "done.json" not in str(path):
                return
            now = time.monotonic()
            if now > until.get(str(path), 0) + 0.3 and r.random() < 0.15:
                until[str(path)] = now + r.uniform(0, 1.5)
            if now < until.get(str(path), 0):
                raise PermissionError(13, "held")

        def held(path, data):
            check(path)
            save(path, data)

        def full(path, mode="r", *a, **k):
            if "a" in mode:
                check(path)
            return real(path, mode, *a, **k)
        with self.chaos(seed, 0.2), mock.patch.object(connector, "FULL_AGAIN", 1), mock.patch.object(connector, "PART", 1500), mock.patch("agent.link.WAIT", 0.2), \
                mock.patch.object(journal, "save", held), mock.patch.object(journal, "open", full, create=True):
            self.run_()
            said: dict[str, list[str]] = {}
            for i in range(3):
                first = f"s{seed}a{i} " + " ".join(f"w{n}" for n in range(r.randrange(1, 60)))
                said[self.say(f"say {first};wait 0.{r.randrange(9)}")] = [first]
            over = threading.Event()

            def restarts():
                def gone(*_):
                    raise OSError(5, "this server ended")
                while not over.wait(r.uniform(0.4, 1.5)):
                    with hub.CHANGED:
                        for old in hub._hubs.values():  # what still answers there writes nothing more
                            old.save = gone
                        hub._hubs.clear()
            chosen: dict[str, str] = {}

            def answers():  # another device that looks and answers what is asked; its orders go like those of the page
                q = random.Random(seed + 1)
                while not over.wait(0.1):
                    for s in list(said):
                        entries = self.seen(s)
                        done = {e["id"] for e in entries if e["t"] == "answered"}
                        for e in entries:
                            if e["t"] == "ask" and e["id"] not in done and e["id"] not in chosen:
                                chosen[e["id"]] = q.choice(("allow", "deny"))
                                body = self.order("answer", session=s, ask=e["id"], option=chosen[e["id"]])
                                for _ in range(q.randrange(1, 3)):
                                    while self.ask("POST", "/api/agent/order", body)[0] >= 500 and not over.is_set():
                                        time.sleep(0.05)
            others = [threading.Thread(target=x) for x in (restarts, answers)]
            for x in others:
                x.start()
            try:
                for i in range(MESSAGES):
                    s = r.choice(list(said))
                    words = f"m{i} " + " ".join(f"x{n}" for n in range(r.randrange(40)))
                    said[s].append(words)
                    body = self.order("send", session=s, text="say " + words + r.choice(("", "", f";ask rm {i};say z{i}")))
                    self.until(lambda: self.state(s) or any(o["session"] == s for m in self.ask("GET", "/api/agent")[1]["machines"] for o in m["orders"]))
                    self.log.append(f"{s[:4]} {words[:3]} {json.loads(body['order'])['id'][:4]}")
                    self.until(lambda: self.ask("POST", "/api/agent/order", body)[0] == 200)  # like the page: until there is an answer
                    for _ in range(r.randrange(3)):
                        self.ask("POST", "/api/agent/order", body)
                    time.sleep(r.uniform(0, 0.4))
                    if r.random() < 0.12:
                        self.kill() if r.random() < 0.6 else self.end()
                        self.run_()
                for s, words in said.items():
                    end = time.monotonic() + 90
                    while sum(e["t"] == "end" for e in self.seen(s)) < len(words) or self.state(s)["queue"]:
                        if time.monotonic() > end:
                            def brief(entries):
                                return [(e["n"], e["t"], e.get("text", e.get("how", ""))[:12]) for e in entries if e["t"] in ("user", "end")]
                            return (f"not all came: {[w[:8] for w in words]}\nserver {brief(self.seen(s))}\nhere {brief(self.c.book.read(s))}\nstate {self.state(s)}\n"
                                    f"orders {hub.of(self.brain).machines[self.machine]['orders']}\n" + "\n".join(self.log))
                        time.sleep(0.05)
            finally:
                over.set()
                for x in others:
                    x.join()
            for s, words in said.items():
                entries = self.seen(s)
                numbers, ends = [e["n"] for e in entries], [e["how"] for e in entries if e["t"] == "end"]
                if (users := [e["text"].split(";")[0] for e in entries if e["t"] == "user"]) != ["say " + w for w in words]:
                    return f"messages: {users} not {words}"
                if numbers != sorted(set(numbers)):
                    return f"numbers: {numbers}"
                if len(ends) != len(words):
                    return f"{len(ends)} ends of {len(words)} messages: {ends}"
                told = [e for e in entries if e["t"] == "answered"]
                if len({e["id"] for e in told}) != len(told):
                    return f"answered twice: {told}"
                heard = [x.split(":")[0] for x in self.text(entries).split("[")[1:]]
                if wrong := [e for e in told if e["say"] not in (chosen.get(e["id"]), "stopped")]:
                    return f"answers: {wrong} not {chosen}"
                if set(ends) == {"done"}:
                    if heard != [chosen[e["id"]] for e in told]:
                        return f"it heard {heard} not {told}"
                    own = [x for x in re.sub(r"\[[^\]]*\]", " ", self.text(entries)).split() if x[0] != "z"]
                    if own != " ".join(words).split():
                        return f"answer: {own} not {words}"
        return None


def run(seed: int) -> str | None:
    case = Talk()
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            case.setUp()
            case.runTest()
            return case.talk(seed)
        except AssertionError as e:
            return str(e)[-1500:]
        finally:
            case.doCleanups()
