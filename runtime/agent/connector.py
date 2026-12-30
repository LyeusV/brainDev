"""The program on the user's computer that takes work from the web page. It calls the server, nothing calls in:

  ask()   one request that waits up to 25 seconds for orders (orders.py), again and again
  tell()  what happened, each entry of the journals once and in order: the server says the last number it has, what comes after it goes
  main()  every second: work that waits, the computer awake while an agent works, a new version of brain, switched off

A cut connection changes nothing here: the agent goes on, the journal keeps it, and the server gets the rest later."""

import base64
import hashlib
import importlib
import json
import os
import re
import signal
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import host
from agent import folders, give, journal, keep, orders, reset, routines, service
from agent.changes import FILES, Changes, parts
from agent.journal import short
from agent.follow import Follow
from agent.job import PLAIN, Failed, Job, find
from core import features, fsUtil, hookSafe, lock, paths
from devices import codes, connect
from sync import hooks as syncHooks

DRIVERS = {"claude": "claude", "codex": "codex", "agy": "agy"}  # agent: its command; runtime/agent/<agent>.py
TRIES = 2  # so often a name is asked for
OPTIONS_LIFE = 86400
PART = 400_000  # bytes of entries in one request
PIECE = 2_000_000  # bytes of a file in one request
FULL_AGAIN = 600
WAITS = (2, 4, 8, 15, 30, 60)
TEXT = 200_000
FILE_MAX = give.FILE_MAX
GIVE_PIECE, GIVE_WAIT = 700_000, 20  # bytes of a file for the chat in one request; seconds its agent waits for it to be there
SHA = re.compile(r"[0-9a-f]{64}")


def driver(agent: str):
    if agent not in DRIVERS or not (Path(__file__).parent / f"{agent}.py").is_file():
        raise orders.Refused("noAgent")
    return importlib.import_module(f"agent.{agent}")


def free(q: dict) -> dict:
    return {k: v for k, v in q.items() if k not in ("held", "from", "first")}


def withs(q: dict) -> dict:
    """The files of a message as the page shows them: a picture by its hash (panel.file)."""
    return {"files": [f["name"] for f in q["files"]], "with": [{"name": f["name"][:200], "sha": f["sha"]} for f in q["files"]]}


def installed() -> list[str]:
    return [a for a, command in DRIVERS.items() if (Path(__file__).parent / f"{a}.py").is_file() and find(command)]


class Connector:
    def __init__(self, brain: Path):
        self.brain, self.news, self.ending = Path(brain), threading.Event(), threading.Event()
        self.book = journal.Journal(brain, self.news.set, 600)
        self.dir, self.lock, self.since = self.book.dir, threading.RLock(), self.book.since()
        self.routines, self.saidRoutines = routines.Routines(self.dir), None
        self.jobs, self.always, self.done, self.looks = {}, {}, {}, {}
        self.sent, self.said, self.fullAt, self.greeted, self.server, self.options = {}, {}, 0.0, 0.0, "", {}
        self.began = {i: m["last"] for i, m in self.book.meta.items()}  # until the server said which numbers it has
        self.limits, self.limitLocks = {}, {}
        self.gives = threading.Event()  # a file for the chat waits
        self.gives.set()  # maybe one of before
        self.reached = 0.0  # when a request to the server worked last
        Changes("", self.dir / "changes").drop()  # of a program that was ended in the middle of it
        self.follow = Follow(self, driver)
        self.clock = None  # (the server's time, ours then without jumps)
        for m in list(self.book.meta.values()):
            self.after(m)

    def after(self, m: dict) -> None:
        """What the program before this one left in a session: work that was cut off gets its end, a message is not given twice."""
        said = self.book.read(m["id"])
        begun = {e["order"] for e in said if e["t"] == "user" and "order" in e}
        left = [q for q in m.get("queue", []) if q["id"] not in begun]
        if len(left) < len(m.get("queue", [])):
            self.book.set(m["id"], queue=left)
        if m.get("handed"):  # on their way into an agent that is gone, and it never said that it has them
            self.back(m["id"], m["handed"])
        last = next((e for e in reversed(said) if e["t"] in ("user", "end") and not e.get("old") and not e.get("now")), {})
        works = m["state"] in ("running", "asks")
        if last.get("t") == "user" and (works or m["id"] not in self.book.lost):  # it was ended in the middle of the work; the state on the disk may be older
            self.close(m["id"])
            self.book.add(m["id"], "end", how="failed", error="connectorEnded")
            self.book.set(m["id"], state="failed")
        elif works:  # it was over, only its state was not written any more
            self.book.set(m["id"], state={"done": "idle"}.get(last.get("how", "done"), last.get("how")))

    def close(self, ident: str) -> None:
        """Questions nobody can answer any more."""
        asked = {}
        for e in self.book.read(ident):
            if e["t"] == "ask":
                asked[e["id"]] = True
            elif e["t"] == "answered":
                asked.pop(e["id"], None)
        for a in asked:
            self.book.add(ident, "answered", id=a, by="", say="stopped")

    def now(self) -> float:
        """The server's time: a clock that jumps here ends no approval and deletes nothing."""
        return self.clock[0] + time.monotonic() - self.clock[1] if self.clock else time.time()

    # ---- orders ----
    def take(self, conn: dict, sent: dict) -> None:
        """Does one order, once, and keeps the answer for the server: "" or why not."""
        ident = sent.get("id") if isinstance(sent, dict) else None
        if not isinstance(ident, str) or ident in self.done:
            return
        if (was := self.book.taken(ident)) is not None:
            self.done[ident] = was
            return
        try:
            order, name = orders.check(self.brain, conn["machine"], self.since, sent, self.now(), conn)
            if order["id"] != ident:
                raise orders.Refused("badInput")
            do = getattr(self, f"do_{order.get('kind')}", None)
            if not do:
                raise orders.Refused("badInput")
            do(order, name)
            self.done[ident] = ""
        except orders.Refused as e:
            self.done[ident] = str(e)
            if str(e) == "notApproved":
                return  # not written down: approved later, it may be sent again
        except Exception as e:  # noqa: BLE001  one order must not end the connector
            hookSafe.record("agent.order", e)
            self.done[ident] = "failed"
        self.book.take(ident, self.done[ident])

    def session(self, order: dict) -> dict:
        m = self.book.meta.get(order.get("session"))
        if not m:
            raise orders.Refused("noSession")
        return m

    def chosen(self, order: dict, agent: str) -> dict:
        """model, effort and mode: only what the agent offers, they become arguments of its command."""
        out = {k: order.get(k) or "" for k in ("model", "effort", "mode")}
        if not all(isinstance(v, str) and (not v or PLAIN.fullmatch(v) and v[0] != "-") for v in out.values()):
            raise orders.Refused("badInput")
        if out["mode"] and out["mode"] not in [m["id"] for m in self.optionsOf(agent).get("modes", [])]:
            raise orders.Refused("noMode")
        return out

    def place(self, given: dict) -> tuple[str, str]:
        agent, cwd = given.get("agent"), given.get("cwd")
        driver(agent)
        if not folders.allowed(self.brain, cwd):
            raise orders.Refused("noFolder")
        return agent, cwd

    def do_send(self, order: dict, name: str) -> None:
        text, new, files = order.get("text"), order.get("new"), order.get("files") or []
        if not isinstance(text, str) or len(text) > TEXT or not isinstance(files, list) or not text.strip() and not files or "session" not in order:
            raise orders.Refused("badInput")
        for f in files:
            if not isinstance(f, dict) or not isinstance(f.get("name"), str) or not isinstance(f.get("sha"), str) or not SHA.fullmatch(f["sha"]) \
                    or not isinstance(f.get("size"), int) or not 0 <= f["size"] <= FILE_MAX:
                raise orders.Refused("badInput")
        m = self.book.meta.get(order["session"])
        if m is None and not isinstance(new, dict):
            raise orders.Refused("noSession")
        agent, cwd = self.place(new if m is None else m)
        choice = self.chosen(order, agent)
        with self.lock:
            if m is None:
                m = self.book.make(order["session"], agent=agent, cwd=cwd, title=short(text or files[0]["name"]), mark=0, **choice)
                self.after(m)  # its entries may be there without it
            if m.get("routine") and not m.get("talked"):  # the user goes on with it: a session as any other
                self.book.set(m["id"], talked=True)
            line = [q for q in m.get("queue", []) if not q.get("auto")]  # the user goes on with it now
            if not any(q["id"] == order["id"] for q in line) and not any(e.get("order") == order["id"] for e in self.book.read(m["id"])):
                self.book.set(m["id"], queue=[*line, {"id": order["id"], "text": text, "files": [{k: f[k] for k in ("name", "sha", "size")} for f in files], "by": name, "device": order["device"], **choice}])
        if order.get("now"):  # what the user wrote before it goes first; a command (/compact) there waits for the end, so this one does too
            line = [q for q in m.get("queue", []) if not q.get("held")]
            line = line[:next((n + 1 for n, q in enumerate(line) if q["id"] == order["id"]), 0)]
            for q in line[:next((n for n, q in enumerate(line[:-1]) if q["text"].lstrip().startswith("/")), len(line))]:
                self.now_(m["id"], q["id"])

    def do_unsend(self, order: dict, name: str) -> None:
        with self.lock:
            m = self.session(order)
            left = [q for q in m.get("queue", []) if q["id"] != order.get("order")]
            if len(left) == len(m.get("queue", [])):
                raise orders.Refused("tooLate")
            self.book.set(m["id"], queue=left)

    def do_now(self, order: dict, name: str) -> None:
        """A waiting message goes to the agent while it works; nobody works: it is the next one."""
        with self.lock:
            m = self.session(order)
            q = next((q for q in m.get("queue", []) if q["id"] == order.get("order")), None)
            if not q:
                raise orders.Refused("tooLate")
            job, rest = self.jobs.get(m["id"]), [x for x in m["queue"] if x is not q]
            before = [x for x in rest if x.get("first") and not x.get("held") or job and x["id"] in job.into]  # sent at once before this one: on their way (a file takes time), or next
            self.book.set(m["id"], queue=[*before, {**free(q), "first": True}, *(x for x in rest if x not in before)])
        self.now_(m["id"], q["id"])

    def now_(self, ident: str, message: str) -> None:
        with self.lock:
            m, job = self.book.meta[ident], self.jobs.get(ident)
            if job and getattr(driver(m["agent"]), "NOW", False) and message not in job.into:
                job.into.append(message)
                threading.Thread(target=self.into, args=(job, m, message), daemon=True).start()

    def into(self, job: Job, m: dict, message: str) -> None:
        """Gives a waiting message to the agent at work. It stays in the line, or comes back to it, when that is not possible."""
        try:
            while (not job.hand or job.into[0] != message) and not job.stopped.wait(0.1) and self.jobs.get(m["id"]) is job:
                pass  # its program starts, or one sent before this one is on its way
            q = next((q for q in m.get("queue", []) if q["id"] == message), None)
            if not q or not job.hand:
                return
            files = [self.fetch(m["id"], f, job) for f in q["files"]]
            with self.lock, job.lock:
                if job.closing or job.stopped.is_set() or self.jobs.get(m["id"]) is not job or q not in m.get("queue", []):
                    return
                job.handed[message] = q
                self.book.set(m["id"], handed=[*job.handed.values()], queue=[x for x in m["queue"] if x is not q])  # in one: killed in between, it is given again once
                job.add("user", text=q["text"], **withs(q), by=q["by"], order=message, now=True)
            end = time.monotonic() + journal.HELD
            while not self.book.written(m["id"]) and time.monotonic() < end and not job.stopped.wait(0.1):
                self.book.settle()
            if not job.hand(message, q["text"], files):
                with self.lock, job.lock:
                    if job.handed.pop(message, None):
                        self.back(m["id"], [q], [*job.handed.values()], job.held)
        except (Failed, orders.Refused):
            pass  # a file that did not come: its own turn says so
        except Exception as e:  # noqa: BLE001
            hookSafe.record("agent.into", e)
        finally:
            job.into.remove(message)

    def back(self, ident: str, given: list[dict], left: list[dict] = (), held: bool = False) -> None:
        """Messages the agent did not take: first in the line again, under new names."""
        with self.lock:
            for q in given:
                self.book.add(ident, "back", order=q["id"])
            self.book.set(ident, handed=[*left], queue=[*({**free(q), "id": str(uuid.uuid4()), **({"held": True} if held else {})} for q in given), *self.book.meta[ident].get("queue", [])])

    def do_goOn(self, order: dict, name: str) -> None:
        """What waits since the user stopped the work goes on: the messages named, not those of a later stop."""
        with self.lock:
            m, named = self.session(order), order.get("orders")
            if not isinstance(named, list):
                raise orders.Refused("badInput")
            self.book.set(m["id"], queue=[free(q) if q["id"] in named else q for q in m.get("queue", [])])

    def do_answer(self, order: dict, name: str) -> None:
        job, answers = self.jobs.get(self.session(order)["id"]), order.get("answers")
        out = {k: order[k] for k in ("option", "message") if isinstance(order.get(k), str)}
        if isinstance(answers, dict):
            out["answers"] = {k: [str(x) for x in v] for k, v in answers.items() if isinstance(v, list)}
        say = out.get("message") or "; ".join(", ".join(v) for v in out.get("answers", {}).values()) or out.get("option", "")
        if not job or not isinstance(order.get("ask"), str) or not job.answer(order["ask"], out, name, short(say, 300)):
            raise orders.Refused("tooLate")

    def do_stop(self, order: dict, name: str) -> None:
        m = self.session(order)
        with self.lock:
            job = self.jobs.get(m["id"])
            if job and order.get("turn") in (None, "", job.turn):  # not the next one, when it comes late
                self.book.set(m["id"], queue=[{**q, "held": True} for q in m.get("queue", [])])  # stopped is stopped: the rest waits for a word
                job.held = True
                job.stop()

    def aside(self) -> None:
        """`brain sessions` wants to open a session in a terminal: its work is stopped as from the page."""
        for f in (self.dir / journal.ASIDE).glob("*"):
            if f.name.startswith(fsUtil.TEMP_PREFIX):  # it is just being written
                continue
            if f.name in self.jobs:
                self.do_stop({"session": f.name}, "")
            f.unlink(missing_ok=True)

    def do_again(self, order: dict, name: str) -> None:
        """The last message once more: its agent failed, or says nothing (then it is ended first)."""
        with self.lock:
            m = self.session(order)
            job, q = self.jobs.get(m["id"]), m.get("given")
            if not isinstance(q, dict) or order.get("turn") != q["id"] or not job and any(not q.get("held") and not q.get("auto") for q in m.get("queue", [])):
                raise orders.Refused("tooLate")
            rest = [q for q in m.get("queue", []) if not q.get("auto")]  # what was to go on by itself later: the user is quicker
            self.book.set(m["id"], queue=[{**q, "id": order["id"], "by": name, "device": order["device"]}, *rest])
            if job:
                job.stop()

    def do_forget(self, order: dict, name: str) -> None:
        m = self.session(order)
        with self.lock:
            if m["id"] in self.jobs:
                raise orders.Refused("works")
            self.book.drop(m["id"])
            self.always.pop(m["id"], None)

    def do_look(self, order: dict, name: str) -> None:
        agent, cwd = self.place(order)

        def look() -> None:
            try:
                if order.get("what") == "commands":
                    self.looks[order["id"]] = {"commands": driver(agent).commands(cwd)[:400]}
                    self.news.set()
                    return
                if order.get("what") == "servers":
                    self.looks[order["id"]] = {"servers": driver(agent).servers(cwd)[:100]}
                    self.news.set()
                    return
                if order.get("what") == "limits":
                    self.looks[order["id"]] = {"limits": self.limitsOf(agent, cwd)}
                    self.news.set()
                    return
                known = {m.get("native") for m in list(self.book.meta.values()) if m["agent"] == agent}
                out = {"past": [p for p in driver(agent).past(cwd) if p["native"] not in known]}
            except Exception as e:  # noqa: BLE001
                out = {"error": str(e)[:300] or type(e).__name__}
            self.looks[order["id"]] = out
            self.news.set()
        threading.Thread(target=look, daemon=True).start()

    # ---- routines ----
    def asked(self, order: dict) -> dict:
        """The routine an order holds, as far as this computer can do it."""
        try:
            r = routines.clean(order.get("routine"))
        except ValueError:
            raise orders.Refused("badInput") from None
        self.place({"agent": r["agent"], "cwd": r["folder"] or str(self.brain)})
        if not find(DRIVERS[r["agent"]]):
            raise orders.Refused("noAgent")
        return r

    def do_routine(self, order: dict, name: str) -> None:
        r = self.asked(order)
        with self.lock:
            try:
                self.routines.put(r, order["device"], name, datetime.now())
            except ValueError as e:
                raise orders.Refused(str(e)) from None
        self.news.set()

    def do_routineOff(self, order: dict, name: str) -> None:
        with self.lock:
            self.routines.off(str(order.get("text")), gone=order.get("gone") is True)
            for m in self.runs(str(order.get("text"))):  # what waited to go on (goesOn) does not any more
                self.book.set(m["id"], queue=[q for q in m.get("queue", []) if not q.get("routine")])
        self.news.set()

    def do_routineNow(self, order: dict, name: str) -> None:
        r = self.asked(order)
        if not self.startRoutine(r, order["device"], name, order["id"]):
            raise orders.Refused("works")

    def runs(self, key: str) -> list[dict]:
        """Its sessions, the oldest first."""
        return sorted((m for m in list(self.book.meta.values()) if m.get("routine") == key), key=lambda m: m["made"])

    def startRoutine(self, r: dict, device: str, by: str, mark: str) -> bool:
        """A session of its own; False: the one before still works."""
        with self.lock:
            ident = routines.session(self.since, r["key"], mark)
            if ident not in self.book.meta:
                if any(m["id"] in self.jobs or m.get("queue") for m in self.runs(r["key"]) if not m.get("talked")):
                    return False
                choice = {"model": r["model"], "effort": r["effort"], "mode": ""}
                self.book.make(ident, agent=r["agent"], cwd=r["folder"] or str(self.brain), title=r["name"], named="hand", routine=r["key"], **choice, queue=[
                    {"id": str(uuid.uuid5(uuid.UUID(ident), "text")), "text": r["text"], "files": [], "by": by, "device": device, "routine": routines.rule(r), **choice}])
            if r["key"] in self.routines.all:
                self.routines.set(r["key"], last={"at": self.book.meta[ident]["made"], "session": ident})
            for m in [m for m in self.runs(r["key"]) if not m.get("talked")][:-routines.KEEP]:
                self.book.drop(m["id"])
            return True

    def clockwork(self, known: dict) -> None:
        """What is due begins. The time is this computer's own: the user means the clock on its wall."""
        with self.lock:
            for r in list(self.routines.all.values()):
                if r["on"] and r["device"] not in known:
                    self.routines.off(r["key"], "notApproved")
                    self.news.set()
            for r, at, soon in self.routines.due(datetime.now()):
                began = soon and self.startRoutine(r, r["device"], r["by"], at)
                moment = int(datetime.fromisoformat(at).timestamp())
                self.routines.set(r["key"], seen=at, **({} if began else {"skipped": {"at": moment, "why": "works" if soon else "late"}}))
                self.news.set()

    def told(self, key: str) -> list[tuple[int, str]]:
        """What a routine said the last times it had something to say."""
        found = [(m["made"], self.answer(m["id"])) for m in self.runs(key) if m["state"] == "idle" and m["id"] not in self.jobs]
        return [(at, x) for at, x in found if x and not routines.nothing(x)][-routines.TOLD:]

    def answer(self, ident: str) -> str:
        """What a routine said last, before the user wrote on in it."""
        texts, begun = {}, False
        for e in self.book.read(ident):
            if e["t"] == "user" and not e.get("now"):
                if begun and not e.get("auto"):
                    break
                texts, begun = {}, True
            elif e["t"] == "text":
                texts[e["id"]] = texts.pop(e["id"], "") + e.get("add", "")
        return [*texts.values()][-1].strip() if texts else ""

    def do_open(self, order: dict, name: str) -> None:
        agent, cwd = self.place(order)
        native, d = order.get("native"), driver(agent)
        if not isinstance(native, str) or not PLAIN.fullmatch(native) or native[0] == "-" or "session" not in order or "/" in native:
            raise orders.Refused("badInput")
        seen = self.follow.sign({"id": "", "agent": agent, "cwd": cwd, "native": native})  # before it is read
        self.follow.files.pop("", None)
        whole = d.told(cwd, native)
        talk = [n for n, x in enumerate(whole) if x[0] in ("user", "text")]
        said = journal.newest(whole[talk[-60:][0]:]) if talk else []
        if not said:
            raise orders.Refused("noSession")
        with self.lock:
            if order["session"] in self.book.meta:
                return
            title = next((x[1] for x in said if x[0] == "user"), "")
            m = self.book.make(order["session"], agent=agent, cwd=cwd, title=short(title), native=native, model="", effort="", mode="", asked=TRIES)
            mark = {"seen": seen, "mark": seen[0] if hasattr(d, "since") else len(talk), "tail": len(journal.cut(last[1])) if (last := whole[talk[-1]])[0] == "text" else 0, "steps": len(whole) - len(talk)} if seen else {}
            for n, (kind, what, ident) in enumerate(said):
                self.book.add(m["id"], kind, **journal.entry(kind, what, f"old{ident or n}"))
            self.book.set(m["id"], upTo=m["last"], **mark)
        self.learn(m["id"])

    def do_name(self, order: dict, name: str) -> None:
        """A name by hand: no other one takes its place. None: found by itself again."""
        m, title = self.session(order), order.get("title")
        if not isinstance(title, str) or len(title) > 200:
            raise orders.Refused("badInput")
        if title := short(title):
            self.book.set(m["id"], title=title, named="hand")
            return
        first = next((e.get("text") for e in self.book.read(m["id"]) if e["t"] == "user" and e.get("text")), "")
        self.book.set(m["id"], title=short(first) or m["title"], named="")
        threading.Thread(target=self.learn, args=(m["id"],), daemon=True).start()

    def learn(self, ident: str) -> None:
        """The name, the model and the effort its agent has for it. A session begun here has no name with Claude: its small model is asked once."""
        m = self.book.meta.get(ident)
        if not m or not m["native"]:
            return
        try:
            d, tries = driver(m["agent"]), m.get("asked", 0)
            if not hasattr(d, "naming") and (m.get("named") or tries >= TRIES):  # it costs a start of its program
                return
            found = d.known(m["cwd"], m["native"])
            self.book.set(ident, **{k: v for k, v in (("real", found["model"]), ("realEffort", found["effort"])) if v})
            title = found["title"] if found["named"] else ""
            if not title and not m.get("named") and tries < TRIES:
                self.book.set(ident, asked=tries + 1)
                title = short(d.naming(m["cwd"], self.beginning(ident))) if hasattr(d, "naming") else ""
            if title and m.get("named") != "hand":  # given meanwhile
                self.book.set(ident, title=title, named="agent")
        except Exception as e:  # noqa: BLE001  the first words stay its name
            hookSafe.record("agent.learn", e)

    def beginning(self, ident: str) -> str:
        """The first message and the first answer, not all of a long one."""
        user, answer = "", ""
        for e in self.book.read(ident):
            if e["t"] == "user" and not user:
                user = str(e.get("text") or "")
            elif e["t"] == "text" and len(answer) < 1500:
                answer += str(e.get("add") or "")
            elif e["t"] == "end" and answer:
                break
        return f"User: {user[:1500]}\nAnswer: {answer[:1500]}"

    # ---- work ----
    def begin(self) -> None:
        """A session with a waiting message and no agent at work gets one. What a device gave ends with its approval."""
        conn = connect.read(self.brain)
        known = codes.approved(self.brain, self.now(), conn) if conn else None
        for job in list(self.jobs.values()) if known is not None else ():
            if job.device not in known:
                job.stop()
        for job in list(self.jobs.values()):
            job.silent()
            if job.rule and time.monotonic() - job.begun > routines.LONGEST and not job.stopped.is_set():
                job.tooLong = True
                job.stop()
        if known is not None and not self.ending.is_set():
            self.clockwork(known)
        for m in list(self.book.meta.values()):
            with self.lock:
                if not m.get("queue") or m["id"] in self.jobs or self.ending.is_set() or self.book.meta.get(m["id"]) is not m:  # deleted just now
                    continue
                q = next((q for q in m["queue"] if not q.get("held")), None)
                if known is None or not q or q.get("from", 0) > self.now():
                    continue
                if self.follow.first(m, q["id"]):
                    continue
                rest = [x for x in m["queue"] if x is not q]
                if q.get("auto") and not reset.isOn(self.brain):  # switched off meanwhile
                    self.book.set(m["id"], queue=rest)
                    continue
                if q["device"] not in known:
                    self.book.set(m["id"], queue=rest, state="failed")
                    self.book.add(m["id"], "user", text=q["text"], **withs(q), by=q["by"], order=q["id"])
                    self.book.add(m["id"], "end", how="failed", error="notApproved")
                    continue
                job = self.jobs[m["id"]] = Job(self.book, {**m, **{k: q[k] for k in ("model", "effort", "mode", "device")}, "turn": q["id"]}, routines.prompt(q, self.told(m["routine"])) if q.get("routine") else q["text"], [])
                job.rule, job.brain = q.get("routine"), str(self.brain)
                job.give = lambda path, job=job: self.give(job, path)
                job.always = self.always.setdefault(m["id"], set())
                self.book.add(m["id"], "user", text=q["text"], **withs(q), by=q["by"], order=q["id"], mode=q["mode"], model=q["model"], effort=q["effort"], **({"auto": True} if q.get("auto") else {}))
                self.book.set(m["id"], queue=rest, state="running", given=q, **{k: q[k] for k in ("model", "effort", "mode")})
            threading.Thread(target=self.work, args=(job, m, q), daemon=True).start()

    def work(self, job: Job, m: dict, q: dict) -> None:
        how, error, seen, later = "done", "", None, None
        syncHooks.ahead(self.brain)  # the agent's session start asks the remote: that takes longest, so it begins now
        try:
            end = time.monotonic() + journal.HELD  # first the disk knows that the agent gets this message: after a crash it does not get it again
            while not self.book.written(m["id"]) and time.monotonic() < end and not job.stopped.wait(0.1):
                self.book.settle()
            job.files = [self.fetch(m["id"], f, job) for f in q["files"]]
            d = driver(m["agent"])
            if not folders.allowed(self.brain, m["cwd"]):
                raise Failed("noFolder")
            if job.native and d.openElsewhere(job.native):
                a = job.ask("elsewhere", options=[{"id": "go", "kind": "allow"}, {"id": "no", "kind": "deny"}])
                if not a or a.get("option") != "go":
                    job.stop()
            if not job.stopped.is_set():
                seen = Changes(m["cwd"], self.dir / "changes" / m["id"])
                seen.begin()
                d.run(job)
        except (Failed, orders.Refused) as e:
            how, error = "failed", str(e)
            if job.limited is not None and not job.stopped.is_set():
                later = self.goesOn(job, m, q)
        except Exception as e:  # noqa: BLE001  the session says so, the connector goes on
            hookSafe.record("agent.work", e)
            how, error = "failed", f"{type(e).__name__}: {e}"[:500]
        finally:
            try:
                job.kill()
                job.finish()
                if seen:
                    self.changes(job, seen)
                if job.stopped.is_set():
                    how, error = ("failed", "connectorEnded") if self.ending.is_set() else ("failed", "tooLong") if job.tooLong else ("stopped", "")
                job.flush()
                said = self.answer(m["id"]) if job.rule and how == "done" else ""
                if job.rule and how == "done" and not said:  # Antigravity ends at the first thing it may not do
                    how, error = "failed", "noAnswer"
                quiet = routines.nothing(said)
                job.add("end", how=how, **({"error": error} if error else {}), **({"quiet": True} if quiet else {}))
                self.follow.ours(m)
            finally:
                with self.lock:
                    with job.lock:
                        given = [*job.handed.values()]
                        job.handed.clear()
                    if given:
                        self.back(m["id"], given, held=job.held)
                    if later and how == "failed":  # what waits behind it waits too
                        self.book.set(m["id"], queue=[later, *m.get("queue", [])])
                    self.book.set(m["id"], state={"done": "idle"}.get(how, how))
                    del self.jobs[m["id"]]
        if how == "done":
            self.learn(m["id"])

    def goesOn(self, job: Job, m: dict, q: dict) -> dict | None:
        """Its limit is used up: the message that waits until it begins anew. Once for each time: one that got nowhere is not said again."""
        if not reset.isOn(self.brain):
            return None
        if q.get("auto"):
            did = self.book.read(m["id"])
            if not any(e["t"] == "tool" for e in did[next((n for n, e in enumerate(did) if e.get("order") == q["id"]), 0):]):
                return None
        at = job.limited or 0
        if not at and hasattr(d := driver(m["agent"]), "limits"):
            try:
                at = max((x["resets"] for x in d.limits(m["cwd"]) if x["used"] >= 100), default=0)
            except Exception as e:  # noqa: BLE001  it does not tell
                hookSafe.record("agent.limits", e)
        if not at or not -3600 < at - self.now() < reset.FARTHEST:
            return None
        given = {**q, "text": reset.SAY, "files": [], "by": "", "auto": True} if job.native else q  # an agent that never began gets the message itself
        return {**given, "id": str(uuid.uuid4()), "from": max(at, int(self.now())) + reset.AFTER}

    def changes(self, job: Job, seen: Changes) -> None:
        try:
            found = [] if self.ending.is_set() else seen.end()
            seen.drop()
            for part in parts(found):
                job.add("changed", id=job.turn, files=part, **({"all": len(found)} if len(found) > FILES else {}))
        except Exception as e:  # noqa: BLE001  the turn has its end in any case
            hookSafe.record("agent.changes", e)

    def fetch(self, session: str, f: dict, job: Job) -> str:
        """A file that came with a message, from the server; what the device signed is its hash."""
        clean = re.sub(r"[^\w. -]", "_", os.path.basename(f["name"].replace("\\", "/"))).strip(". ")[-80:] or "file"
        path = self.dir / "files" / session / f"{f['sha'][:12]}-{clean}"  # done again: it is here
        if path.is_file() and path.stat().st_size == f["size"] and hashlib.sha256(path.read_bytes()).hexdigest() == f["sha"]:  # the agent may have changed it
            return str(path)
        data, tries = b"", 0
        while len(data) < f["size"]:
            if job.stopped.is_set():
                raise Failed("")
            conn = connect.read(self.brain)
            try:
                got = connect.ask(conn, "agentFile", {"sha": f["sha"], "at": len(data), "size": PIECE}, 60) if conn else {}
                piece = base64.b64decode(got.get("data", ""))
            except connect.LinkError as e:
                if e.code != "offline" or tries > 40:
                    raise Failed("noFile") from None
                tries += 1
                self.ending.wait(5)
                continue
            if not piece:
                raise Failed("noFile")
            data += piece
        if hashlib.sha256(data).hexdigest() != f["sha"]:
            raise Failed("noFile")
        path.parent.mkdir(parents=True, exist_ok=True)
        fsUtil.atomicWrite(path, data)
        return str(path)

    def give(self, job: Job, path) -> dict:
        """A file for the chat (give.py): it is in it as soon as the server has it. {ok, text for the agent}"""
        try:
            with self.lock:
                job.given += 1
                if job.given > give.A_TURN:
                    raise give.No(f"No more than {give.A_TURN} files with one message: make an archive of them.")
            name, data = give.read(self.brain, job.cwd, path)
            sha, ident = give.keep(self.dir / "files" / job.id, data), str(uuid.uuid4())
            with self.lock:
                self.book.set(job.id, gives=[*self.book.meta[job.id].get("gives", []), {"id": ident, "name": name, "sha": sha, "size": len(data)}])
        except give.No as e:
            return {"ok": False, "text": str(e)}
        except (OSError, KeyError) as e:
            return {"ok": False, "text": f"It did not work: {type(e).__name__}"}
        self.gives.set()
        end = time.monotonic() + GIVE_WAIT
        while time.monotonic() < end and not job.stopped.wait(0.1):
            if not any(g["id"] == ident for g in self.book.meta.get(job.id, {}).get("gives", [])):
                return {"ok": True, "text": f"{name} is in the chat."}
        return {"ok": True, "text": f"{name} comes into the chat by itself when this computer reaches the server again."}

    def giveAll(self, conn: dict) -> None:
        for m in list(self.book.meta.values()):
            for g in list(m.get("gives", [])):
                path, error = self.dir / "files" / m["id"] / g["sha"], ""
                try:
                    data, at = path.read_bytes(), 0
                    while at < len(data) and m["id"] in self.book.meta and not self.ending.is_set():
                        at = connect.ask(conn, "agentGive", {"sha": g["sha"], "size": len(data), "at": at, "data": base64.b64encode(data[at:at + GIVE_PIECE]).decode()}, 60)["at"]
                    if at < len(data):
                        continue
                except FileNotFoundError:
                    error = "noFile"
                except connect.LinkError as e:
                    if e.code in ("offline", "access", "noAccess", "off"):  # later again; off: the server has an older version
                        raise
                    error = e.code
                with self.lock:
                    self.book.add(m["id"], "file", **g, **({"error": error} if error else {}))
                    left = [x for x in m.get("gives", []) if x["id"] != g["id"]]
                    self.book.set(m["id"], gives=left)
                    if not any(x["sha"] == g["sha"] for x in left):
                        path.unlink(missing_ok=True)

    def givesLoop(self) -> None:
        """Beside the others: a large file holds nothing up."""
        tries = 0
        while not self.ending.is_set():
            self.gives.wait(1)
            if not self.gives.is_set():
                continue
            self.gives.clear()
            try:
                if conn := connect.read(self.brain):
                    self.giveAll(conn)
                    tries = 0
                    continue
            except connect.LinkError:
                pass
            except Exception as e:  # noqa: BLE001
                hookSafe.record("agent.give", e)
            self.gives.set()
            self.rest(WAITS[min(tries, len(WAITS) - 1)])
            tries += 1

    # ---- what the agents offer ----
    def limitsOf(self, agent: str, cwd: str) -> list[dict]:
        """What is used of the subscription; asking costs a start of its program, not a message."""
        with self.lock:
            mine = self.limitLocks.setdefault(agent, threading.Lock())
        with mine:
            at, found = self.limits.get(agent, (0, []))
            if not at or time.monotonic() - at > 60:
                found = driver(agent).limits(cwd)
                self.limits[agent] = (time.monotonic(), found)
            return found

    def optionsOf(self, agent: str) -> dict:
        with self.lock:
            if not self.options:
                kept = journal.load(self.dir / "options.json", {})
                self.options = kept if kept.get("code") == version(self.brain) else {"code": version(self.brain)}  # a new brain may know more about them
            found = self.options.get(agent)
            if not isinstance(found, dict):
                try:
                    found = {**driver(agent).options(str(self.brain)), "at": int(time.time())}
                except (Failed, OSError, ValueError, KeyError, TypeError) as e:
                    hookSafe.record(f"agent.{agent}", e)
                    return {}
                self.options[agent] = found
                self.keepOptions()
            return found

    def keepOptions(self) -> None:
        try:
            journal.save(self.dir / "options.json", self.options)
        except OSError:
            pass  # only a copy, so the next start need not ask the agents

    def refresh(self) -> None:
        """Models change: once a day, asked in the background."""
        for agent in installed():
            if time.time() - self.optionsOf(agent).get("at", 0) > OPTIONS_LIFE:
                try:
                    found = {**driver(agent).options(str(self.brain)), "at": int(time.time())}
                except Exception as e:  # noqa: BLE001  the old list stays; again tomorrow
                    hookSafe.record(f"agent.{agent}", e)
                    found = {**self.optionsOf(agent), "at": int(time.time())}
                with self.lock:
                    self.options[agent] = found
                    self.keepOptions()
        self.fullAt = 0
        self.news.set()

    def about(self) -> dict:
        return {"since": self.since, "folders": folders.all(self.brain),
                "agents": [{"id": a, "name": driver(a).NAME, "now": driver(a).NOW, "limits": hasattr(driver(a), "limits"), **{k: v for k, v in self.optionsOf(a).items() if k != "at"}} for a in installed()]}

    # ---- the server ----
    def public(self, m: dict) -> dict:
        out = {k: m.get(k) or "" for k in ("id", "agent", "cwd", "title", "model", "effort", "mode", "state", "real", "realEffort", "named")}
        return {**out, "routine": "" if m.get("talked") else m.get("routine") or "", "made": m["made"], "handed": [q["id"] for q in m.get("handed", [])], "queue": [{"id": q["id"], "text": short(q["text"], 300), "files": len(q["files"]), "with": withs(q)["with"], "held": bool(q.get("held")), "from": q.get("from", 0), "auto": bool(q.get("auto"))} for q in m.get("queue", [])]}

    def askOnce(self, conn: dict) -> None:
        """Orders. The results of the ones before go with it, until the server has them."""
        if not self.book.settle():  # not on the disk yet: the server keeps its orders until they are
            self.ending.wait(1)
        results = dict(self.done) if self.book.settle() else {}
        answer = connect.told(self.brain, connect.ask(conn, "agent", {"done": results}))
        for k in results:
            self.done.pop(k, None)
        if isinstance(answer.get("now"), int):
            self.clock = (answer["now"], time.monotonic())
        if answer.get("server") != self.server:  # another one, or it lost what it had
            self.server, self.fullAt = answer.get("server"), 0
            self.news.set()
        fresh = connect.read(self.brain) if answer.get("orders") else None
        if answer.get("orders") and not fresh:  # held for a moment: they come again
            self.ending.wait(1)
            return
        for sent in answer.get("orders", []):
            self.take(fresh, sent)
        if answer.get("orders"):
            self.begin()

    def tellOnce(self, conn: dict) -> bool:
        """True: there is more to tell."""
        now, meet = time.time(), bool(self.began)
        full = meet or now - self.fullAt > FULL_AGAIN
        metas = {i: self.public(m) for i, m in list(self.book.meta.items())}
        changed = metas if full else {i: p for i, p in metas.items() if self.said.get(i) != p}
        gone = [i for i in self.said if i not in metas]
        body, room, more = {"sessions": [{**p, "at": self.book.meta[i]["at"]} for i, p in changed.items() if i in self.book.meta], "gone": gone, "events": {}}, PART, False
        for i in metas if not meet else ():  # first which numbers the server has
            last = self.book.last(i)
            if self.sent.get(i, 0) >= last:
                continue
            if room <= 0:
                more = True
                break
            entries = [e for e in self.book.read(i, self.sent.get(i, 0), room) if e["n"] <= last]
            if entries:
                body["events"][i] = {"after": self.sent.get(i, 0), "entries": entries}
                room -= sum(len(json.dumps(e, ensure_ascii=False).encode("utf-8", "replace")) for e in entries)
                more = more or entries[-1]["n"] < last
        looks, own = dict(self.looks), self.routines.public()
        if own != self.saidRoutines or full:
            body["routines"] = own
        if not (body["sessions"] or gone or body["events"] or looks or full or "routines" in body):
            return False
        if full:
            if now - self.greeted > FULL_AGAIN:  # which devices are approved here: the page shows it, and names those that are gone there
                connect.hello(self.brain, conn, self.now())
                self.greeted = now
            body.update(self.about(), all=True)
        answer = connect.told(self.brain, connect.ask(conn, "agentNews", {**body, "looks": looks}))
        if full:
            self.fullAt = now
        self.saidRoutines = own
        self.said = {**({} if full else {k: v for k, v in self.said.items() if k not in gone}), **changed}
        for k in looks:
            self.looks.pop(k, None)
        for i, n in (answer.get("last") or {}).items():
            if i in self.book.meta and isinstance(n, int):
                if n > self.began.get(i, n) and not self.book.shift(i, self.began[i], n - self.began[i]):  # lines lost here (a power cut) that the server has
                    self.ending.wait(1)
                    return True
                self.began.pop(i, None)
                self.sent[i] = n
        if meet:
            self.began = {}
        return more or meet

    def loop(self, once, pause) -> None:
        """once(conn) for ever; no connection: later again."""
        tries = 0
        while not self.ending.is_set():
            conn = connect.read(self.brain)
            try:
                if conn:
                    once(conn)
                    if tries:
                        self.fullAt = 0
                    tries, self.reached = 0, time.monotonic()
                    self.say("")
                    pause()
                    continue
                self.say("notConnected")
            except connect.LinkError as e:
                self.say(connect.why(e, conn))
            except Exception as e:  # noqa: BLE001
                hookSafe.record("agent.connector", e)
            self.rest(WAITS[min(tries, len(WAITS) - 1)])
            tries += 1

    def rest(self, seconds: float) -> None:
        """Until the next try. The other loop reached the server meanwhile: at once, what waits here must not wait for a long pause to end."""
        begun = time.monotonic()
        while (gone := time.monotonic() - begun) < seconds and not self.ending.wait(min(0.5, seconds - gone)):
            if self.reached > begun + 1:
                return

    def say(self, error: str) -> None:
        if error != self.__dict__.get("error") and not self.ending.is_set():  # ended: it leaves nothing behind any more
            try:
                journal.save(self.dir / service.INFO, {"pid": os.getpid(), "error": error})
                self.error = error
            except OSError:
                pass  # at the next turn

    def afterTold(self) -> None:
        if not self.news.is_set():
            self.news.wait(5)
        self.news.clear()
        self.ending.wait(0.25)  # several quick entries go together

    def tellAll(self, conn: dict) -> None:
        while self.tellOnce(conn):
            pass

    # ---- the clock ----
    def run(self, step: float = 1) -> str:
        """Until it is stopped; returns why."""
        code, tidied, cleaned = version(self.brain), 0.0, 0.0
        while "" in self.book.dirty and not self.ending.is_set():  # a new list: orders name it, so nobody hears of it before it is on the disk
            self.book.settle()
            self.ending.wait(step)
        for once, pause in ((self.askOnce, lambda: None), (self.tellAll, self.afterTold)):
            threading.Thread(target=self.loop, args=(once, pause), daemon=True).start()
        threading.Thread(target=self.givesLoop, daemon=True).start()
        try:
            while True:
                try:
                    if (self.dir / service.STOP).exists() or self.ending.is_set():
                        return "stopped"
                    if not self.dir.exists() or features.isOff(self.brain, "agent"):
                        return "off"
                    if not self.jobs and version(self.brain) not in (None, code) and self.book.settle():
                        return "new code"
                    self.book.settle()
                    self.aside()
                    self.begin()
                    self.follow.tick()
                    keep.awake(bool(self.jobs))
                    if time.time() - tidied > 6 * 3600:
                        tidied = time.time()
                        threading.Thread(target=self.refresh, daemon=True).start()
                    if self.clock and tidied > cleaned and abs(self.now() - time.time()) < 86400:
                        cleaned = tidied
                        self.book.tidy(self.now())
                except Exception as e:  # noqa: BLE001  a file not to be read for a moment
                    hookSafe.record("agent.clock", e)
                self.ending.wait(step)
        finally:
            self.ending.set()
            for job in list(self.jobs.values()):
                job.stop()
            end = time.monotonic() + 15
            while self.jobs and time.monotonic() < end:
                time.sleep(0.1)
            while not self.book.settle() and time.monotonic() < end:
                time.sleep(0.1)
            keep.awake(False)


def version(brain: Path) -> str | None:
    try:
        return (Path(brain) / paths.RUNTIME_DIR / "version.txt").read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except OSError:
        return None


def main(brain: Path) -> int:
    """brain agent run"""
    if why := service.refuse():
        print(f"error: {why}", file=sys.stderr)
        return 1
    where = journal.home(brain)
    where.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        where.chmod(0o700)  # what was said is for this user only
    try:
        with lock.heldPath(where / service.LOCK, 3):
            fsUtil.unlink(where / service.STOP) if (where / service.STOP).exists() else None
            keep.endTogether()
            c = Connector(brain)
            signal.signal(signal.SIGTERM, lambda *_: c.ending.set())
            why = c.run()
    except lock.Busy:
        why = "runs already"
    if sys.stdout and sys.stdout.isatty():
        print(f"connector: {why}")
    if why == "new code":
        if host.MANAGED:
            return 75  # systemd starts it again
        host.startService(service.name(brain), service.args(brain, "run"))
    return 0
