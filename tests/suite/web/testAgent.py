"""Agents from the phone (runtime/agent/): a real server, the real connector, a stand-in for Claude Code (tests/fake/claude.py)."""

import base64
import hashlib
import io
from datetime import datetime, timezone
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import unittest
import uuid
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from tests.helpers import DATA, ROOT, RUNTIME
from tests.suite.web import testDevices as D
from core import features, fsUtil, settings  # noqa: E402
from devices import codes, connect, p256, store  # noqa: E402
from devices import panel as devicesPanel  # noqa: E402
from agent import agy, claude, codex, connector, feature, folders, follow, give, hub, job, journal, orders, panel, rpc, service, sessions  # noqa: E402
from web.app import Web  # noqa: E402

FAKE = ROOT / "tests/fake"
CLAUDE = ({"slash_commands": ["compact", "tidy", "color", "model", "__remote-workflow"], "terminal_slash_commands": ["color"], "skills": ["tidy"], "model": "claude-opus-5-6"}, "")


def fake(command: list) -> list:
    return [sys.executable, str(FAKE / ("rpc.py" if command[1] in ("app-server", "acp") else "claude.py")), *command[1:]]


class Base(D.Base):
    def setUp(self):
        super().setUp()
        shutil.rmtree(Path(DATA.name) / "brain/agent", ignore_errors=True)
        hub._hubs.clear()
        settings.put(self.brain, "features", {"notify": True})
        features.run(self.brain, "on", "agent")
        self.serve()
        self.key, self.device = self.hello()
        now = int(time.time())
        connect.write(self.brain, {**self.conn, "approved": {self.device: {"pub": p256.publicOf(self.key), "name": "Phone", "since": now, "used": now}}})
        connect.ask(connect.read(self.brain), "hello", {"approved": [self.device]})
        self.fake = Path(self.tmp.name) / "fake"
        self.fake.mkdir()
        start, quiet = job.Job.start, rpc.Quiet.start
        for p in (mock.patch.dict(os.environ, {"FAKE_CLAUDE": str(self.fake)}), mock.patch.object(claude, "find", return_value="claude"),
                  mock.patch.object(codex, "find", return_value="codex"), mock.patch.object(agy, "find", return_value="agy"),
                  mock.patch.object(rpc.Quiet, "start", lambda q, command: quiet(q, fake(command))),
                  mock.patch.object(claude, "ask", lambda *_: CLAUDE), mock.patch.object(claude, "naming", lambda *_: "Short name"), mock.patch.object(connector, "find", lambda c: c), mock.patch.object(claude, "openElsewhere", return_value=False),
                  mock.patch.object(job.Job, "start", lambda j, command: start(j, fake(command))),
                  mock.patch.object(connector, "WAITS", (0.05, 0.1, 0.2)), mock.patch("agent.link.WAIT", 1)):
            p.start()
            self.addCleanup(p.stop)
        self.machine = self.conn["machine"]

    def run_(self):
        """The connector, until the test ends (or self.end())."""
        journal.home(self.brain).mkdir(parents=True, exist_ok=True)
        self.c = connector.Connector(self.brain)
        self.thread = threading.Thread(target=self.c.run, args=(0.05,), daemon=True)
        self.thread.start()
        self.addCleanup(self.end)
        self.until(lambda: any(m["agents"] for m in self.ask("GET", "/api/agent")[1]["machines"]))
        return self.c

    def end(self):
        self.c.ending.set()
        self.thread.join(20)
        for t in threading.enumerate():  # what they started runs in the brain's folder, which goes now
            if t.name.endswith(("(work)", "(learn)", "(look)", "(refresh)")):
                t.join(20)

    def order(self, kind, key=None, device=None, **more):
        o = {"id": str(uuid.uuid4()), "machine": self.machine, "since": self.c.since if getattr(self, "c", None) else journal.Journal(self.brain).since(), "at": int(time.time()), "kind": kind, **more}
        text = json.dumps(o, ensure_ascii=False)  # like the page
        return {"device": device or self.device, "order": text, "sig": p256.b64(p256.sign(key or self.key, f"brain-agent|{text}".encode()))}

    def give(self, kind, **more):
        body = self.order(kind, **more)
        status, out = self.ask("POST", "/api/agent/order", body)
        self.assertEqual(status, 200, out)
        return json.loads(body["order"])["id"]

    def back(self, ident, key=None, device=None):
        return {"id": ident, "device": device or self.device, "sig": p256.b64(p256.sign(key or self.key, f"brain-drop|{ident}".encode()))}

    def sent(self, session, text, **more):
        body = self.order("send", session=session, text=text, **more)
        self.assertEqual(self.ask("POST", "/api/agent/order", body)[0], 200)
        return body["order"]

    def refused(self, kind, why, **more):
        ident = self.give(kind, **more)
        self.assertEqual(self.until(lambda: self.c.book.taken(ident)), why)

    def say(self, text, session=None, agent="claude", **more):
        """A message; a new session without one."""
        new = {} if session else {"new": {"agent": agent, "cwd": str(self.brain)}}
        session = session or str(uuid.uuid4())
        self.give("send", session=session, text=text, **new, **more)
        return session

    def upload(self, data, key=None, device=None):
        from email.message import Message  # noqa: PLC0415
        from web.app import Request  # noqa: PLC0415
        h = Message()
        for k, v in {"Host": D.HOST, "X-User": "1", "Origin": f"https://{D.HOST}", "Content-Type": "application/octet-stream", "Content-Length": str(len(data)),
                     "X-Brain-CSRF": self.web.csrfFor("me@example.com")}.items():
            h[k] = v
        sig = p256.b64(p256.sign(key or self.key, f"brain-file|{hashlib.sha256(data).hexdigest()}".encode()))
        r = self.web.handle(Request("POST", f"/api/agent/upload?device={device or self.device}&sig={sig}", h, lambda n: data))
        return r.status, json.loads(r.body)

    def seen(self, session, after=0):
        return self.ask("GET", f"/api/agent?session={session}&after={after}&device={self.device}")[1].get("entries", [])

    def state(self, session):
        for m in self.ask("GET", "/api/agent")[1]["machines"]:
            for s in m["sessions"]:
                if s["id"] == session:
                    return s
        return None

    def until(self, what, seconds=20):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if found := what():
                return found
            time.sleep(0.05)
        self.fail(f"it did not happen; {[m for m in self.c.book.meta.values()]} {[(p.name, p.read_text('utf-8')[-1500:]) for p in (Path(DATA.name) / 'brain').glob('*rror*')]}")

    def ended(self, session, times=1):
        return self.until(lambda: sum(e["t"] == "end" for e in self.seen(session)) >= times and self.seen(session))

    @staticmethod
    def text(entries):
        return "".join(e["add"] for e in entries if e["t"] == "text")


class TestWork(Base):
    def testAMessageAndTheNext(self):
        self.run_()
        s = self.say("say one two three;tool", model="haiku", effort="low", mode="plan")
        found = self.ended(s)
        self.assertEqual([e["t"] for e in found], ["user", "text", "tool", "toolEnd", "end"])
        self.assertEqual((self.text(found).strip(), found[0]["by"], found[-1]["how"]), ("one two three", "Phone", "done"))
        self.say("say more", s)
        self.ended(s, 2)
        calls = [json.loads(x) for x in (self.fake / f"{s}.txt").read_text("utf-8").splitlines()]
        self.assertIn("--session-id", calls[0][0]); self.assertIn("--resume", calls[1][0])
        self.assertEqual([calls[0][0][calls[0][0].index(k) + 1] for k in ("--model", "--effort", "--permission-mode")], ["haiku", "low", "plan"])
        self.assertNotIn("--permission-mode", calls[1][0])
        self.until(lambda: self.state(s)["state"] == "idle")  # told a moment after the end
        self.assertIn(self.state(s)["title"], ("say one two three;tool", "Short name"))
        self.assertEqual([n[0] for n in self.notices() if n[0] == "done"], ["done", "done"])
        self.assertEqual(store.read(self.brain)["notices"][-1]["to"], f"agent/{s}")

    def testAsksAndWaits(self):
        self.run_()
        s = self.say("ask rm x;ask rm x;ask ls")
        ask = lambda n: self.until(lambda: [e for e in self.seen(s) if e["t"] == "ask"][n:])[0]  # noqa: E731
        first = ask(0)
        self.assertEqual((first["what"], first["title"]), ("permission", "rm x"))
        self.until(lambda: self.state(s)["state"] == "asks")
        self.assertIn("asks", [n[0] for n in self.notices()])
        self.give("answer", session=s, ask=first["id"], option="always")
        second = ask(1)  # the same command is not asked again, another one is
        self.assertEqual(second["title"], "ls")
        self.give("answer", session=s, ask=second["id"], option="deny", message="not now")
        self.assertEqual(self.text(self.ended(s)), "[allow:][allow:][deny:The user doesn't want to proceed with this tool use. The tool use was rejected (eg. if it was a file edit, the new_string was NOT "
                         "written to the file). To tell you how to proceed, the user said:\nnot now]")
        s = self.say("question;plan")
        q = self.until(lambda: [e for e in self.seen(s) if e["t"] == "ask"])[0]
        self.give("answer", session=s, ask=q["id"], answers={"0": ["B"]})
        p = self.until(lambda: [e for e in self.seen(s) if e["t"] == "ask"][1:])[0]
        self.assertEqual((p["what"], p["text"]), ("plan", "# Do it"))
        self.give("answer", session=s, ask=p["id"], option="deny")
        self.assertEqual(self.text(self.ended(s)), '["allow", {"Which?": "B"}]["deny", null]')

    def testItEndsWhileItAsks(self):
        """Its question ends with it; the next one is a new one."""
        self.run_()
        s = self.say("leave")
        found = self.ended(s)
        self.assertEqual([(e["t"], e.get("say")) for e in found if e["t"] in ("ask", "answered", "end")], [("ask", None), ("answered", "stopped"), ("end", None)])
        self.assertEqual((found[-1]["how"], found[-1]["error"]), ("failed", "it broke"))
        self.until(lambda: self.state(s)["state"] == "failed")
        self.say("ask ls", s)
        second = self.until(lambda: [e for e in self.seen(s) if e["t"] == "ask"][1:])[0]
        self.give("answer", session=s, ask=second["id"], option="allow")
        self.assertEqual(self.ended(s, 2)[-1]["how"], "done")

    def testDeletedWhileItsMessageWaits(self):
        c = self.run_()
        s = self.say("say x")
        self.ended(s)
        self.until(lambda: not c.jobs)
        old = c.book.meta[s]
        with c.lock:
            old["queue"] = [{"id": "x"}]
            c.book.drop(s)
        with mock.patch.object(c.book, "meta", type("Late", (dict,), {"values": lambda d: [old]})()):
            c.begin()  # it looked at the sessions just before
        self.assertEqual(c.jobs, {})

    def testStoppedFromATerminal(self):
        """`brain sessions` stops the work of the session it opens, and only that; what waits in line stays there."""
        self.run_()
        a, b = self.say("say one;wait 50"), self.say("say two;wait 50")
        for s in (a, b):
            self.until(lambda s=s: self.text(self.seen(s)))
        self.say("say later", a)
        self.until(lambda: self.state(a)["queue"])
        native = self.until(lambda: self.c.book.meta[a].get("native"))
        with redirect_stdout(io.StringIO()):
            self.assertTrue(sessions.freed(self.brain, {"agent": "claude", "native": native}, lambda _: "s"))
        self.assertEqual([(m["state"], [q.get("held") for q in m.get("queue", [])]) for m in (self.c.book.meta[a], self.c.book.meta[b])], [("stopped", [True]), ("running", [])])
        self.assertEqual(list((self.c.dir / journal.ASIDE).iterdir()), [])
        self.give("stop", session=b)
        self.ended(b)

    def testAsideLeavesWhatIsBeingWritten(self):
        self.run_()
        half = self.c.dir / journal.ASIDE / f"{fsUtil.TEMP_PREFIX}x.tmp"
        half.parent.mkdir(parents=True, exist_ok=True)
        half.write_bytes(b"")
        self.c.aside()  # and what the running one does by itself meanwhile
        self.assertTrue(half.exists())

    def testStopAndGoOn(self):
        self.run_()
        s = self.say("say begun;wait 50")
        self.until(lambda: self.text(self.seen(s)))
        self.say("say later", s)
        self.until(lambda: self.state(s)["queue"])
        waits = self.say("say never", s)
        ident = self.until(lambda: self.state(s)["queue"][1:])[0]["id"]
        self.give("unsend", session=waits, order=ident)
        self.until(lambda: len(self.state(s)["queue"]) == 1)
        self.give("stop", session=s)
        self.ended(s)
        time.sleep(0.6)  # what waits does not begin by itself; a new message does, the rest still waits
        self.assertEqual([q["held"] for q in self.until(lambda: self.state(s)["state"] == "stopped" and self.state(s)["queue"])], [True])
        self.say("say first", s)
        self.ended(s, 2)
        self.assertEqual(len(self.state(s)["queue"]), 1)
        self.give("goOn", session=s, orders=[ident])  # of an earlier stop: this one still waits
        self.refused("goOn", "badInput", session=s)
        self.assertTrue(self.state(s)["queue"][0]["held"])
        self.give("goOn", session=s, orders=[self.state(s)["queue"][0]["id"]])
        found = self.ended(s, 3)
        self.assertEqual([e["how"] for e in found if e["t"] == "end"], ["stopped", "done", "done"])
        self.assertEqual(self.text(found).split(), ["begun", "first", "later"])
        s = self.say("ask rm;say x")  # a question that waits is stopped too
        self.until(lambda: self.state(s) and self.state(s)["state"] == "asks")
        self.give("stop", session=s)
        self.assertEqual([e["t"] for e in self.ended(s)], ["user", "ask", "answered", "end"])
        s = self.say("early")  # stopped before it said who it is: the next message does not begin a second session with the same id
        self.until(lambda: (self.fake / f"{s}.txt").exists())
        self.give("stop", session=s)
        self.ended(s)
        self.say("say back", s)
        self.assertEqual(self.text(self.ended(s, 2)).strip(), "back")

    def testNamesAndModels(self):
        """A session gets a short name once, by hand it stays; the page shows which model it really has."""
        self.run_()
        s = self.say("say one two")
        self.ended(s)
        self.until(lambda: self.state(s)["title"] == "Short name")
        with mock.patch.object(claude, "naming", side_effect=AssertionError):
            self.give("name", session=s, title="  My own\nname ")
            self.until(lambda: self.state(s)["title"] == "My own name")
            named = {"title": "From Claude", "named": True, "model": "Opus 5.6", "effort": "high"}
            with mock.patch.object(claude, "known", return_value=named):
                self.say("say three", s)
                self.ended(s, 2)
                self.until(lambda: self.state(s)["real"] == "Opus 5.6")
                self.assertEqual((self.state(s)["title"], self.state(s)["realEffort"]), ("My own name", "high"))
                self.give("name", session=s, title="")
                self.until(lambda: self.state(s)["title"] == "From Claude")
        self.refused("name", "badInput", session=s, title=5)
        s = self.say("say x", agent="codex")
        self.ended(s)
        self.assertEqual((self.state(s)["real"], self.state(s)["title"]), ("gpt-9", "say x"))
        s = self.say("say x", agent="agy", model="gem")
        self.ended(s)
        self.assertEqual(self.state(s)["real"], "Gem")

    def testNoName(self):
        """No name came (no more tokens, no network): the first words stay, and it is not asked for ever."""
        with mock.patch.object(claude, "naming", side_effect=OSError("x")) as naming:
            self.run_()
            s = self.say("say one")
            for n in range(1, 5):
                self.ended(s, n)
                self.say("say one", s)
            self.ended(s, 5)
            time.sleep(0.3)
            self.assertEqual((naming.call_count, self.state(s)["title"]), (connector.TRIES, "say one"))

    def testTranscripts(self):
        """The name, folder, model and effort of a terminal's session from its transcript, however long it is."""
        home = Path(self.tmp.name) / "claude"
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(home)}):
            f = claude.folder("/x/y") / "a.jsonl"
            f.parent.mkdir(parents=True)
            line = lambda **d: json.dumps(d, separators=(",", ":"), ensure_ascii=False)  # noqa: E731
            begun = [line(type="mode"), line(type="user", cwd="/x/y", timestamp="2026-12-28T10:00:00Z", message={"content": "Fix the lamp"})]
            f.write_text("\n".join(begun) + "\n", "utf-8")
            self.assertEqual([(x["native"], x["title"], x["cwd"]) for x in claude.past()], [("a", "Fix the lamp", "/x/y")])
            self.assertFalse(claude.known("/x/y", "a")["named"])
            many = [line(type="assistant", message={"model": "claude-haiku-4-5-20251001", "content": [{"type": "text", "text": "ş" * 900}]}, effort="low")] * 900
            f.write_text("\n".join([*begun, line(type="ai-title", aiTitle="Old"), *many, line(type="ai-title", aiTitle="Lamp"), line(type="custom-title", customTitle="My lamp"),
                                    line(type="assistant", isSidechain=True, message={"model": "claude-fable-5-2"}), line(type="assistant", effort="high", message={"model": "claude-opus-5-6"}), "{cut"]), "utf-8")
            now = claude.known("/x/y", "a")
            self.assertEqual((now["title"], now["named"], now["model"], now["effort"], now["cwd"]), ("My lamp", True, "Opus 5.6", "high", "/x/y"))
            self.assertEqual(claude.known("/x/y", "gone")["title"], "")
        self.assertEqual([claude.nameOf(x) for x in ("claude-haiku-4-5-20251001", "claude-opus-5", "claude-opus-4-20250514", "gem", "")], ["Haiku 4.5", "Opus 5", "Opus 4", "", ""])

    def testSearchInWhatWasSaid(self):
        self.run_()
        a, b = self.say("Fix the İSTANBUL lamp"), self.say("something else")
        self.until(lambda: all((self.state(s) or {}).get("state") == "idle" for s in (a, b)))
        find = lambda words: [x["id"] for x in self.ask("POST", "/api/agent/find", {"words": words})[1]["found"]]  # noqa: E731
        self.assertEqual(find("istanbul LAMP"), [a])
        self.assertEqual(find("istanbul else"), [])
        self.assertEqual([find(x) for x in ("", "x", None, ["lamp"])], [[]] * 4)
        log = hub.of(self.brain).dir / "logs" / f"{b}.jsonl"
        with open(log, "ab") as f:  # an answer in pieces, a step, a line that is just being written
            f.write(b"".join(json.dumps(e, ensure_ascii=False).encode() + b"\n" for e in ({"n": 900, "t": "text", "id": "z", "add": "The but"}, {"n": 901, "t": "tool", "id": "y", "title": "hidden words"}, {"n": 902, "t": "text", "id": "z", "add": "terfly"})) + b'{"n": 903, "t": "text", "a')
        self.assertEqual((find("butterfly"), find("hidden")), ([b], []))
        self.assertIn("butterfly", self.ask("POST", "/api/agent/find", {"words": "butterfly"})[1]["found"][0]["piece"])

    def testChangedFiles(self):
        """What a turn changed in its folder is told before its end, of a stopped one too."""
        self.run_()
        s = self.say("write notes/one.md first words;say ok")
        found = self.ended(s)
        self.assertEqual([e["t"] for e in found][-2:], ["changed", "end"])
        self.assertEqual([(x["path"], x["how"], x["diff"].splitlines()[-1]) for x in found[-2]["files"] if x["path"].startswith("notes/")], [("notes/one.md", "new", "+first words")])
        self.say("write notes/two.md x;say go;wait 50", s)
        self.until(lambda: "go" in self.text(self.seen(s)))
        self.give("stop", session=s)
        self.assertEqual([(e["t"], e.get("how")) for e in self.ended(s, 2)][-2:], [("changed", None), ("end", "stopped")])
        self.assertEqual([e["t"] for e in self.ended(self.say("say nothing"))][-2:], ["text", "end"])
        self.assertEqual([(e["t"], [x["diff"] for x in e.get("files", [])]) for e in self.ended(self.say("empty notes/three.md"))][-2:], [("changed", [""]), ("end", [])])
        with mock.patch.object(connector, "parts", side_effect=IndexError), mock.patch.object(connector.hookSafe, "record"):  # the turn has its end in any case
            self.assertEqual(self.ended(self.say("write notes/one.md other"))[-1]["how"], "done")

    def testNow(self):
        """A message goes to the agent while it works, without stopping it; one that comes too late for that begins by itself."""
        self.run_()
        for agent in ("claude", "codex"):
            with self.subTest(agent):
                s = self.say("say begun;wait 2.5;say on", agent=agent)
                self.until(lambda: self.text(self.seen(s)))
                self.say("say later", s)
                waits = self.until(lambda: self.state(s)["queue"])[0]["id"]
                self.give("now", session=s, order=waits)
                self.say("say quick", s, now=True)
                found = self.ended(s)
                time.sleep(0.5)
                self.assertEqual([(e["t"], e.get("now")) for e in self.seen(s) if e["t"] in ("user", "end", "back")], [("user", None), ("user", True), ("user", True), ("end", None)])
                self.assertEqual(self.text(found).split()[:2] + sorted(self.text(found).split()[2:]), ["begun", "on", "later", "quick"])
                self.assertFalse(self.c.book.meta[s].get("handed"))
                self.refused("now", "tooLate", session=s, order=waits)
        s = self.say("say a;wait 1.5", agent="agy")  # this one cannot: it waits in line
        self.until(lambda: self.text(self.seen(s)))
        self.say("say b", s, now=True)
        self.assertEqual([e["t"] for e in self.ended(s, 2) if e["t"] in ("user", "end")], ["user", "end"] * 2)
        with mock.patch.dict(os.environ, {"FAKE_LATE": "1"}):  # taken in the moment its answer was over
            s = self.say("say a;wait 1.5")
            self.until(lambda: self.text(self.seen(s)))
            self.say("say b", s, now=True)
            self.until(lambda: self.text(self.seen(s)).split() == ["a", "b"])  # on a slow computer in a turn of its own

    def testNowInOrder(self):
        """Several at once arrive in the order they were sent, also when an earlier one takes longer; the page knows which the agent has not taken yet."""
        c = self.run_()
        s = self.say("say begun;wait 3")
        self.until(lambda: self.text(self.seen(s)))
        c.jobs[s].hand = lambda *_: True  # it never says that it has it
        fetch = c.fetch
        with mock.patch.object(c, "fetch", lambda *a: time.sleep(0.6) or fetch(*a)):
            data = b"a file"
            sha = self.upload(data)[1]["sha"]
            self.say("say 1", s, now=True, files=[{"name": "a.txt", "sha": sha, "size": len(data)}])
            self.say("say 2", s, now=True)
            self.say("say 3", s, now=True)
            got = self.until(lambda: [e for e in self.seen(s) if e.get("now")][2:] and [e for e in self.seen(s) if e.get("now")])
        self.assertEqual([e["text"] for e in got], ["say 1", "say 2", "say 3"])
        self.assertEqual(self.until(lambda: self.state(s)["handed"]), [e["order"] for e in got])
        self.assertEqual(c.jobs[s].into, [])
        self.give("stop", session=s)

    def testNowGoesNotBefore(self):
        """What waits already (sent while the computer was away) reaches the agent before a message written while it works; behind a
        command, which waits for the end, that one waits too."""
        for waiting, want in (("say B", ["A", "B", "C"]), ("/say B", ["A", "/say B", "C"])):
            with self.subTest(waiting):
                self.run_()
                s = self.say("say hello")
                self.ended(s)
                self.end()
                for words in ("wait 2;say A", waiting):
                    self.sent(s, words)
                self.run_()
                self.until(lambda: self.state(s)["state"] == "running" and len(self.state(s)["queue"]) == 1)
                self.sent(s, "say C", now=True)
                self.until(lambda: not self.c.book.meta[s].get("queue") and s not in self.c.jobs)
                said = [e["text"].split("say ")[-1] if e["text"][0] != "/" else e["text"] for e in self.c.book.read(s) if e["t"] == "user"]  # the server's copy comes a moment later
                self.assertEqual(said, ["hello", *want])
                self.end()

    def testLettersThroughTheBridge(self):
        """The agents write UTF-8 as it is, whatever this computer's own encoding is: an allowed text goes back to the agent, and into the file, letter by letter."""
        box = Path(self.tmp.name) / "box"
        box.mkdir()
        p = subprocess.Popen(give.bridge(box, "mcp"), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        done, got, words = threading.Event(), [], {"file_path": "ş/ığüİ.md", "content": "“Çok” iyi ✓ \u0081"}
        threading.Thread(target=give.listen, args=(box, done, lambda q: got.append(q) or ({"ok": True, "text": "given"} if q["via"] == "file" else {"behavior": "allow", "updatedInput": q["input"]})), daemon=True).start()
        try:
            for n, (name, given) in enumerate((("giveFile", {"path": "araştırmaları.docx"}), ("ask", {"tool_name": "Write", "input": words}))):
                p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": name, "arguments": given}}, ensure_ascii=False) + "\n").encode())
                p.stdin.flush()
                answer = json.loads(p.stdout.readline() or b"{}")
                self.assertEqual(answer.get("id"), n)
        finally:
            done.set()
            p.stdin.close()
            p.wait(10)
            p.stdout.close()
        self.assertEqual(got[0]["path"], "araştırmaları.docx")
        self.assertEqual(json.loads(answer["result"]["content"][0]["text"])["updatedInput"], words)

    def testKilledWhileAMessageGoesIn(self):
        """At each moment the disk says of it either that it waits or that it is on its way, never both: it would be given twice."""
        c = self.run_()
        s = self.say("say begun;wait 1")
        self.until(lambda: self.text(self.seen(s)))
        real, seen = journal.save, []

        def save(path, data):
            real(path, data)
            if path.stem == s:
                seen.append([q["text"] for q in [*data.get("queue", []), *data.get("handed", [])]])
        with mock.patch.object(journal, "save", save):
            self.say("say mine", s, now=True)
            self.ended(s)
        self.assertIn(["say mine"], seen)
        self.assertNotIn(["say mine"] * 2, seen)
        self.until(lambda: s not in c.jobs)

    def testTwoNowKeepTheirOrder(self):
        """"Send now" on two that wait, the first with a file; the work ends before the file is here: they go on in that order."""
        c = self.run_()
        s = self.say("say begun;wait 1")
        self.until(lambda: self.text(self.seen(s)))
        fetch, sha = c.fetch, self.upload(b"a file")[1]["sha"]
        self.sent(s, "say 1", files=[{"name": "a.txt", "sha": sha, "size": 6}])
        self.sent(s, "say 2")
        one, two = [q["id"] for q in self.until(lambda: self.state(s)["queue"][1:] and self.state(s)["queue"])]
        with mock.patch.object(c, "fetch", lambda *a: time.sleep(2) or fetch(*a)):
            self.give("now", session=s, order=one)
            self.give("now", session=s, order=two)
            self.until(lambda: not c.book.meta[s].get("queue") and s not in c.jobs)
        self.assertEqual([e["text"] for e in c.book.read(s) if e["t"] == "user" and e["text"].startswith("say ") and "begun" not in e["text"]], ["say 1", "say 2"])
        self.until(lambda: self.seen(s) and self.seen(s)[-1]["n"] == c.book.last(s))  # and the page hears of all

    def testTwoNowWhileNobodyWorks(self):
        """The work ended just before "Send now" on two: the next work has not begun, and the first one stays the first."""
        c = self.run_()
        s = self.say("say begun;wait 50")
        self.until(lambda: self.text(self.seen(s)))
        self.sent(s, "say 1")
        self.sent(s, "say 2")
        self.until(lambda: self.state(s)["queue"][1:])
        self.give("stop", session=s)
        one, two = [q["id"] for q in self.until(lambda: s not in c.jobs and [q for q in c.book.meta[s]["queue"] if q["held"]])]
        with c.lock:
            for ident in (one, two):
                c.do_now({"session": s, "order": ident, "device": self.device}, "Phone")
            self.assertEqual([q["id"] for q in c.book.meta[s]["queue"]], [one, two])
        self.until(lambda: not c.book.meta[s].get("queue") and s not in c.jobs)

    def testNowIsNotLost(self):
        """The agent ends before it took the message: it is first in the line again. The connector ends: the next one knows."""
        c = self.run_()
        s = self.say("say begun;wait 1;crash")
        self.until(lambda: c.jobs and self.text(self.seen(s)))
        c.jobs[s].hand = lambda *_: True  # it never says that it has it
        self.say("say again", s, now=True)
        found = self.ended(s, 2)
        self.assertEqual([(e["t"], e.get("text") or e.get("how")) for e in found if e["t"] in ("user", "end", "back")],
                         [("user", "say begun;wait 1;crash"), ("user", "say again"), ("end", "failed"), ("back", None), ("user", "say again"), ("end", "done")])
        s = self.say("say begun;wait 50")
        self.until(lambda: self.text(self.seen(s)))
        c.jobs[s].hand = lambda *_: True
        ident = json.loads(self.sent(s, "say mine", now=True))["id"]
        self.until(lambda: any(e.get("order") == ident for e in self.seen(s)))
        self.give("stop", session=s)  # stopped: it waits with the others
        self.assertEqual([(q["text"], q["held"]) for q in self.until(lambda: [q for q in self.state(s)["queue"] if q["held"]])], [("say mine", True)])
        self.until(lambda: s not in c.jobs)  # else the next lines take the old one for the new one
        m = c.book.meta[s]
        c.book.set(s, queue=[])
        self.say("wait 50", s)
        job = self.until(lambda: c.jobs.get(s) and c.jobs[s].hand and c.jobs[s])
        job.hand = lambda *_: bool(job.stopped.wait(9)) and False  # refused, because the user stopped it
        self.say("say mine", s, now=True)
        self.until(lambda: m.get("handed"))
        self.give("stop", session=s)
        self.assertEqual([(q["text"], q["held"]) for q in self.until(lambda: [q for q in self.state(s)["queue"] if q["held"]])], [("say mine", True)])
        self.until(lambda: s not in c.jobs)
        c.book.set(s, handed=[{**m["queue"][0], "id": ident}], queue=[])
        c.after(m)
        self.assertEqual(([q["text"] for q in m["queue"]], m["handed"]), (["say mine"], []))

    def testCommands(self):
        self.run_()
        skill = self.brain / ".claude/skills/tidy/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: tidy\ndescription: Tidies up\n---\n", encoding="utf-8")
        for agent, want in (("claude", [("/tidy", "Tidies up"), ("/compact", "")]), ("codex", [("$fix", "Fixes it")]), ("agy", [("/goal", "Goes on")])):
            look = self.give("look", agent=agent, cwd=str(self.brain), what="commands")
            found = self.until(lambda: self.ask("POST", "/api/agent/look", {"id": look})[1]["look"])
            self.assertEqual([(x["name"], x["about"]) for x in found["commands"]], want)

    def testReadyMessages(self):
        """One list for all devices, in the brain's settings; the other settings stay."""
        ready = lambda **b: self.ask("POST", "/api/agent/ready", b)  # noqa: E731
        self.assertEqual(self.ask("GET", "/api/agent")[1]["ready"], [])
        self.assertEqual(ready(add=" Read it all \n"), (200, {"ready": ["Read it all"]}))
        ready(add="Read it all"); ready(add="Close the day\nand plan")
        self.assertEqual(self.ask("GET", "/api/agent")[1]["ready"], ["Read it all", "Close the day\nand plan"])
        self.assertEqual(ready(remove="Read it all")[1]["ready"], ["Close the day\nand plan"])
        self.assertTrue(settings.read(self.brain)["features"])
        self.assertEqual([ready(**b)[0] for b in ({}, {"add": " "}, {"add": 5}, {"add": "x" * 5000})], [400] * 4)
        for n in range(29):
            ready(add=str(n))
        self.assertEqual(ready(add="one more")[1]["error"], "tooMany")
        settings.put(self.brain, "readyMessages", [1, "", "a", None])  # changed by hand
        self.assertEqual(ready(remove="b")[1]["ready"], ["a"])
        ready(remove="a")
        self.assertNotIn("readyMessages", settings.read(self.brain))
        self.web.readOnly = True
        self.assertEqual(ready(add="x")[0], 403)

    def testLimits(self):
        """How much of the subscription is used; asked at most once a minute."""
        said = "You are ...\n\nCurrent session: 75% used · 3h 29m of 5h · resets Dec 29, 12:40am (Europe/Istanbul)\nCurrent week (all models): 61% used · day 7 of 7 · resets Dec 29, 9am (Europe/Istanbul)\nCurrent week (Opus): 7% used\n\nLast 24h\n  76%  Start fresh"
        self.run_()
        with mock.patch.object(claude, "ask", return_value=({}, said)) as asked:
            for _ in range(2):
                look = self.give("look", agent="claude", cwd=str(self.brain), what="limits")
                found = self.until(lambda: self.ask("POST", "/api/agent/look", {"id": look})[1]["look"])["limits"]
            self.assertEqual(asked.call_count, 1)
        self.assertEqual([(x["of"], x["model"], x["used"], bool(x["resets"])) for x in found], [("session", "", 75, True), ("week", "", 61, True), ("week", "Opus", 7, False)])
        at = lambda text: datetime.fromtimestamp(n).strftime("%Y-%m-%d %H:%M") if (n := claude.resetAt(text, datetime(2026, 12, 28, 23, 9))) else ""  # noqa: E731
        self.assertEqual([at(x) for x in ("Dec 29, 12:40am ", "Jan 2 at 9pm", "11pm", "11:30pm", "soon", "Feb 31, 1am", "")],
                         ["2026-12-29 00:40", "2027-01-02 21:00", "2026-12-29 23:00", "2026-12-28 23:30", "", "", ""])
        look = self.give("look", agent="codex", cwd=str(self.brain), what="limits")
        found = self.until(lambda: self.ask("POST", "/api/agent/look", {"id": look})[1]["look"])["limits"]
        self.assertEqual(found, [{"of": "session", "model": "", "used": 34, "resets": 1798494000}, {"of": "week", "model": "", "used": 100, "resets": 1798824480}])
        agents = self.ask("GET", "/api/agent")[1]["machines"][0]["agents"]
        self.assertEqual({a["id"]: a["limits"] for a in agents}, {"claude": True, "codex": True, "agy": False})

    def testFailures(self):
        self.run_()
        for text, error in (("say a;crash", "it broke"), ("fail", "no more tokens")):
            s = self.say(text)
            self.assertEqual((self.ended(s)[-1]["how"], self.ended(s)[-1]["error"]), ("failed", error))
            self.until(lambda: self.state(s)["state"] == "failed")
        self.assertEqual([n[0] for n in self.notices() if n[0] in ("done", "failed")], ["failed", "failed"])

    def testFiles(self):
        self.run_()
        raw = random.Random(1).randbytes(5_000_000)
        sent = []
        for name, data in (("a b.png", b"\x89PNG"), ("../../x\\big.bin", raw)):
            status, out = self.upload(data)
            self.assertEqual((status, out["sha"]), (200, hashlib.sha256(data).hexdigest()))
            sent.append({"name": name, **out})
        s = self.say("say ok", files=sent)
        self.ended(s)
        _, text, parts = json.loads((self.fake / f"{s}.txt").read_text("utf-8"))
        paths = [Path(p) for p in text.split("Attached files:\n")[1].split("\n")]
        self.assertEqual([p.read_bytes() for p in paths], [b"\x89PNG", raw])
        self.assertTrue(all(p.parent == journal.home(self.brain) / "files" / s for p in paths))
        self.assertEqual(parts, 2)  # the picture goes as a picture too
        self.assertEqual([(x["name"], x["sha"]) for x in self.seen(s)[0]["with"]], [(x["name"], x["sha"]) for x in sent])
        here = next((self.c.dir / "files" / s).glob(f"{sent[0]['sha'][:12]}-*"))
        good = here.read_bytes()
        here.write_bytes(bytes(len(good)))  # changed by the agent, as long as before: fetched again
        self.ended(self.say("say ok", s, files=sent[:1]), 2)
        self.assertEqual(here.read_bytes(), good)
        s = self.say("say no", files=[{"name": "x", "sha": "0" * 64, "size": 3}])
        self.assertEqual(self.ended(s)[-1]["error"], "noFile")

    def testABigPicture(self):
        """It speaks before it reads: both pipes are full, and nobody waits for the other."""
        self.run_()
        for agent in ("claude", "codex", "agy"):
            _, out = self.upload(random.Random(2).randbytes(1_000_000))
            self.assertEqual(self.ended(self.say("say ok", agent=agent, files=[{"name": "a.png", **out}]))[-1]["how"], "done", agent)

    def testNoSignOfIt(self):
        """An agent that says nothing: the session says so once, and the message can be given again. A tool that runs explains it."""
        self.run_()
        with mock.patch.object(job, "QUIET", 0.6):
            for agent in ("claude", "codex"):
                s = self.say("say a;wait 50", agent=agent)
                self.until(lambda: any(e["t"] == "quiet" for e in self.seen(s)))
                time.sleep(1.5)
                turn = self.seen(s)[0]["order"]
                self.assertEqual([e["t"] for e in self.seen(s)], ["user", "text", "quiet"])
                self.refused("again", "tooLate", session=s, turn=str(uuid.uuid4()))
                self.say("say later", s)
                again = self.give("again", session=s, turn=turn)
                found = self.until(lambda: self.seen(s) if any(e.get("order") == again for e in self.seen(s)) else None)
                self.assertEqual([(e["t"], e.get("text") or e.get("how")) for e in found if e["t"] in ("user", "end")], [("user", "say a;wait 50"), ("end", "stopped"), ("user", "say a;wait 50")])
                self.give("stop", session=s, turn=again)
        _, out = self.upload(b"words")
        s = self.say("say a;fail", files=[{"name": "a.txt", **out}])
        self.give("again", session=s, turn=self.ended(s)[0]["order"])
        self.assertEqual([e.get("files") for e in self.ended(s, 2) if e["t"] == "user"], [["a.txt"], ["a.txt"]])
        self.assertEqual(len([*(journal.home(self.brain) / "files" / s).glob("*")]), 1)
        with mock.patch.object(job, "QUIET", -1):  # a tool that runs, a question that waits
            j = job.Job(self.c.book, {"id": s, "cwd": ""}, "", [])
            j.proc = object()
            for wait, over in ((lambda: j.tool("t", "Bash"), lambda: j.toolEnd("t", True)), (lambda: j.open.update(q="plan"), lambda: j.open.clear())):
                before = len(self.c.book.read(s))
                wait(); j.silent()
                self.assertNotIn("quiet", [e["t"] for e in self.c.book.read(s)[before:]])
                over(); j.silent()
                self.assertEqual(self.c.book.read(s)[-1]["t"], "quiet")
                j.sound()

    def testNewsDoNotWaitForALongPause(self):
        """The connection was gone and is back: what waits goes at once, not when the pause of that loop is over."""
        with mock.patch.object(connector, "WAITS", (30,)):
            c = self.run_()
            real, broken = c.tellOnce, threading.Event()

            def tell(conn):
                if not broken.is_set():
                    broken.set()
                    raise connect.LinkError("offline")
                return real(conn)
            c.tellOnce = tell
            c.news.set()
            self.assertTrue(broken.wait(10))
            begun = time.monotonic()
            look = self.give("look", agent="codex", cwd=str(self.brain))
            self.until(lambda: self.ask("POST", "/api/agent/look", {"id": look})[1]["look"])
            self.assertLess(time.monotonic() - begun, 12)

    def testAPictureOfAMessage(self):
        """The page shows it again; what is no picture is not given out."""
        png, page = b"\x89PNG\r\n\x1a\nrest", b"<script>alert(1)</script>"
        shas = [self.upload(data)[1]["sha"] for data in (png, page)]
        self.assertEqual(self.ask("GET", f"/api/agent/file?sha={shas[0]}"), (200, png))
        for sha, status in ((shas[1], 404), ("0" * 64, 404), ("../server.json", 400), ("", 400)):
            self.assertEqual(self.ask("GET", f"/api/agent/file?sha={sha}")[0], status, sha)

    def testAFileForTheChat(self):
        """Each agent has the tool; the file is there as soon as the chat names it, and only from where agents may work."""
        self.run_()
        (self.brain / "out").mkdir()
        big = random.Random(3).randbytes(1_700_000)
        for name, data in (("Rapor \u0131\u015f.pdf", b"%PDF-1.4 x"), ("big.zip", big), ("page.html", b"<script>1</script>"), ("empty.txt", b"")):
            (self.brain / "out" / name).write_bytes(data)
        (self.brain / "private").mkdir(exist_ok=True)
        (self.brain / "trash").mkdir(exist_ok=True)
        for name in ("private/key.txt", "trash/old.txt"):
            (self.brain / name).write_text("secret", encoding="utf-8")
        for agent in ("claude", "codex", "agy"):
            with self.subTest(agent):
                report = self.brain / "out/Rapor \u0131\u015f.pdf"
                s = self.say(f"give {report};give out/big.zip;give out/page.html", agent=agent)
                found = [e for e in self.ended(s) if e["t"] == "file"]
                self.assertEqual([(e["name"], e["size"], e["sha"]) for e in found], [(n, len(d), hashlib.sha256(d).hexdigest()) for n, d in (("Rapor \u0131\u015f.pdf", b"%PDF-1.4 x"), ("big.zip", big), ("page.html", b"<script>1</script>"))])
                self.assertIn("is in the chat", self.text(self.seen(s)))
                self.assertFalse([e for e in self.seen(s) if e["t"] == "ask"])
                self.assertEqual(list((self.c.dir / "files" / s).glob("*")), [])
        self.assertEqual(self.ask("GET", f"/api/agent/file?sha={found[1]['sha']}&save=big.zip"), (200, big))
        self.assertEqual(self.ask("GET", f"/api/agent/file?sha={found[0]['sha']}"), (200, b"%PDF-1.4 x"))
        self.assertEqual(self.ask("GET", f"/api/agent/file?sha={found[2]['sha']}")[0], 404)  # never opened as a page
        _, kind, headers = panel.file(self.web.store, {"sha": found[2]["sha"], "save": "a\"\r\nb\u202e.html"})
        self.assertEqual((headers["Content-Disposition"], kind), ("attachment; filename*=UTF-8''a%22b.html", "application/octet-stream"))
        s = self.say(f"give Private/key.txt;give trash/old.txt;give {self.brain / 'out/../private/key.txt'};give {self.fake / 'calls.txt'};give out/empty.txt;give out;give no.txt")
        said = self.text(self.ended(s))
        self.assertEqual([said.count(x) for x in ("of a private", "Only files in these", "It is empty", "no such file", "[ok ")], [3, 1, 1, 2, 0])
        self.assertFalse([e for e in self.seen(s) if e["t"] == "file"])

    def testAFileWithoutAConnection(self):
        """The agent goes on; the file comes later, once, also when the program was ended meanwhile."""
        self.run_()
        s = self.say("say one")
        self.ended(s)
        (self.brain / "a.txt").write_text("words", encoding="utf-8")
        ask, off = connect.ask, threading.Event()
        off.set()

        def cut(conn, action, *more, **kw):
            if action == "agentGive" and off.is_set():
                raise connect.LinkError("offline")
            return ask(conn, action, *more, **kw)
        with mock.patch.object(connect, "ask", cut), mock.patch.object(connector, "GIVE_WAIT", 0.3):
            self.say("give a.txt", s)
            self.assertIn("by itself", self.text(self.ended(s, 2)))
            (self.brain / "a.txt").unlink()
            self.end()
            self.run_()
            off.clear()
            e = self.until(lambda: [e for e in self.seen(s) if e["t"] == "file"])
        self.assertEqual([(x["name"], self.ask("GET", f"/api/agent/file?sha={x['sha']}&save=a.txt")[1]) for x in e], [("a.txt", b"words")])

    def testPiecesOfAFile(self):
        data = b"abcdef"
        sha = hashlib.sha256(data).hexdigest()

        def give(at, part, more=None):
            return connect.ask(connect.read(self.brain), "agentGive", {"sha": sha, "size": 6, "at": at, "data": base64.b64encode(part).decode(), **(more or {})})["at"]
        self.assertEqual([give(0, b"abc"), give(0, b"abc"), give(5, b"f"), give(3, b"def")], [3, 3, 3, 6])
        files = hub.of(self.brain).dir / "files"
        self.assertEqual([f.name for f in files.iterdir()], [sha])
        for bad in ({"sha": "../x"}, {"size": 5}, {"size": 1 << 40}, {"at": -1, "size": 2}, {"data": "?"}, {"sha": "0" * 64}):
            with self.assertRaises(connect.LinkError):
                give(0, data, bad)
        with mock.patch.object(hub, "FILES_MAX", 10), self.assertRaises(connect.LinkError) as e:
            give(0, b"abcde", {"sha": "1" * 64})
        self.assertEqual(e.exception.code, "diskFull")
        self.assertEqual([f.name for f in files.iterdir()], [sha])

    def testASessionOfTheTerminal(self):
        config = Path(self.tmp.name) / "claudeHome"
        native = str(uuid.uuid4())
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(config)}):
            f = claude.folder(str(self.brain)) / f"{native}.jsonl"
            f.parent.mkdir(parents=True)
            f.write_text("".join(json.dumps(x) + "\n" for x in (
                {"type": "user", "message": {"content": "<command-name>/clear</command-name>"}}, {"type": "user", "message": {"content": "Fix the lamp"}},
                {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}, {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}]}},
                {"type": "assistant", "isSidechain": True, "message": {"content": [{"type": "text", "text": "inner"}]}})), encoding="utf-8")
            self.run_()
            look = self.give("look", agent="claude", cwd=str(self.brain))
            past = self.until(lambda: self.ask("POST", "/api/agent/look", {"id": look})[1]["look"])["past"]
            self.assertEqual([(x["native"], x["title"]) for x in past], [(native, "Fix the lamp")])
            s = str(uuid.uuid4())
            self.give("open", session=s, agent="claude", cwd=str(self.brain), native=native)
            self.until(lambda: self.state(s))
            self.assertEqual([e.get("text") or e.get("add") for e in self.until(lambda: self.seen(s)[2:] and self.seen(s))], ["Fix the lamp", "Done.", None])
            with mock.patch.object(claude, "openElsewhere", return_value=True):  # still open there: asked first
                self.say("say on", s)
                a = self.until(lambda: [e for e in self.seen(s) if e["t"] == "ask"])[0]
                self.assertEqual(a["what"], "elsewhere")
                self.give("answer", session=s, ask=a["id"], option="go")
                self.ended(s)
            self.assertIn(native, json.loads((self.fake / f"{native}.txt").read_text("utf-8"))[0])


class TestOutsideThePage(Base):
    """What was said in a session of the page in a terminal comes to the page by itself (runtime/agent/follow.py)."""

    def setUp(self):
        super().setUp()
        for name, value in (("EVERY", 0.1), ("QUIET", 0.3)):
            p = mock.patch.object(follow, name, value)
            p.start()
            self.addCleanup(p.stop)

    def said(self, s):
        """What the page shows, each message and each answer whole."""
        out, at = [], {}
        for e in self.seen(s):
            if e["t"] == "user":
                out.append(("there " if e.get("there") else "") + e["text"])
                at = {k: n for k, n in at.items() if k.startswith("there")}  # the stand-ins use their ids again
            elif e["t"] == "text" and e["id"] in at:
                out[at[e["id"]]] += e["add"]
            elif e["t"] == "text":
                at[e["id"]] = len(out)
                out.append(e["add"])
        return [x.strip() for x in out]

    def testClaude(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(Path(self.tmp.name) / "claudeHome")}):
            self.run_()
            s = self.say("say one")
            self.ended(s)
            native = self.until(lambda: self.c.book.meta[s]["native"])
            f = claude.record(str(self.brain), native)[0]
            f.parent.mkdir(parents=True, exist_ok=True)

            def write(program, kind, text, at=0, **more):
                line = {"type": kind, "entrypoint": program, "timestamp": datetime.fromtimestamp(at or time.time(), timezone.utc).isoformat(), "message": {"content": text}, **more}
                with open(f, "a", encoding="utf-8") as out:
                    out.write(json.dumps(line, separators=(",", ":")) + "\n")
            write("sdk-cli", "user", "say one")
            write("sdk-cli", "assistant", "one")
            write("cli", "user", "from the terminal")
            write("cli", "user", "a summary", isCompactSummary=True)
            write("cli", "attachment", "", attachment={"type": "queued_command", "commandMode": "prompt", "prompt": [{"type": "text", "text": "and this"}]})
            self.until(lambda: len(self.said(s)) >= 4)
            write("cli", "assistant", [{"type": "text", "text": "I did it"}])
            self.until(lambda: len(self.said(s)) >= 5)
            self.assertEqual(self.said(s), ["say one", "one", "there from the terminal", "there and this", "I did it"])
            write("cli", "user", "just before")  # a message of the page comes after it, however fast it is
            self.say("say two", s)
            self.ended(s, 2)
            self.assertEqual(self.said(s)[5:], ["there just before", "say two", "two"])
            write("sdk-cli", "user", "say two")
            time.sleep(0.6)
            self.assertEqual(len(self.said(s)), 8)
            self.assertEqual(self.state(s)["state"], "idle")
            self.end()  # what is said while the connector is off comes when it is on again, and nothing twice
            write("cli", "user", "while it was off")
            self.run_()
            self.until(lambda: len(self.said(s)) >= 9)
            self.assertEqual(self.said(s)[8:], ["there while it was off"])

    def testWhatWasMissed(self):
        """Said in the terminal before brain looked for that: it comes to its place, once, and the session stays where it was in the list."""
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(Path(self.tmp.name) / "claudeHome")}), mock.patch.object(follow, "EVERY", 1e9):
            self.run_()
            s = self.say("say one")
            self.ended(s)
            self.say("say two", s)
            self.ended(s, 2)
            self.end()
            b, m = self.c.book, self.c.book.meta[s]
            end = next(e["n"] for e in b.read(s) if e["t"] == "end")
            old = [{**e, "at": (1000 if e["n"] <= end else 3000) + e["n"]} for e in b.read(s)]
            b.file(s, "jsonl").write_text("".join(json.dumps(e) + "\n" for e in old), encoding="utf-8")
            f = claude.record(str(self.brain), m["native"])[0]
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("".join(json.dumps({"type": k, "entrypoint": p, "timestamp": datetime.fromtimestamp(at, timezone.utc).isoformat(), "message": {"content": t}}, separators=(",", ":")) + "\n"
                                 for k, p, at, t in (("user", "cli", 500, "before the page"), ("user", "sdk-cli", 1001, "say one"), ("user", "cli", 2000, "in between"), ("assistant", "cli", 2001, "yes"), ("user", "sdk-cli", 3001, "say two"),
                                                     ("user", "cli", 4000, "at the end"))), encoding="utf-8")
            b.set(s, at=3010, mark=f.stat().st_size, seen=self.c.follow.sign(m))  # 0.49.1 looked here already
            look = self.c.follow
            self.c.ending.clear()
            for _ in range(2):
                look.look()
            new = [(e.get("text") or e.get("add"), e.get("place"), e["at"]) for e in b.read(s, old[-1]["n"])]
            self.assertEqual(new, [("in between", end, 2000), ("yes", end, 2001), ("at the end", None, 4000)])
            self.assertEqual((m["at"], m["filled"]), (4000, 2))
            self.c.ending.set()

    def testStepsOfClaude(self):
        """What it did in the terminal comes too: as it happens, and into the parts that came without it before (0.49)."""
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(Path(self.tmp.name) / "claudeHome")}), mock.patch.object(follow, "EVERY", 1e9):
            self.run_()
            s = self.say("say one")
            self.ended(s)
            self.end()
            self.c.ending.clear()
            b, m = self.c.book, self.c.book.meta[s]
            f = claude.record(str(self.brain), m["native"])[0]
            f.parent.mkdir(parents=True, exist_ok=True)
            at = int(time.time()) + 10

            def write(kind, content, program="cli", **more):
                nonlocal at
                at += 1
                with open(f, "a", encoding="utf-8") as out:
                    out.write(json.dumps({"type": kind, "entrypoint": program, "timestamp": datetime.fromtimestamp(at, timezone.utc).isoformat(), "message": {"content": content}, **more}, separators=(",", ":")) + "\n")
                return at

            def step(ident, command, ok=True):
                write("assistant", [{"type": "thinking", "thinking": f"about {command}"}, {"type": "tool_use", "id": ident, "name": "Bash", "input": {"command": command}}])
                write("user", [{"type": "tool_result", "tool_use_id": ident, "content": [{"type": "text", "text": "out " + command}], "is_error": not ok}])
            asked = write("user", "do it")
            step("a", "ls")
            size = f.stat().st_size
            said = write("assistant", [{"type": "text", "text": "Half."}])
            step("b", "rm", ok=False)
            write("assistant", [{"type": "tool_use", "id": "x", "name": "Bash", "input": {"command": "inner"}}], isSidechain=True)
            n = b.add(s, "user", text="do it", old=True, there=True, at=asked)  # as 0.49 left it
            b.add(s, "text", id=f"there{size}", add="Half.", at=said)
            b.set(s, mark=f.stat().st_size, seen=self.c.follow.sign(m), filled=True)
            for _ in range(2):
                self.c.follow.look()
            new = [(e["t"], e.get("title") or e.get("add") or (e.get("ok"), e.get("out")), e.get("behind")) for e in b.read(s, n + 1)]
            self.assertEqual(new, [("think", "about ls", n), ("tool", "ls", n), ("toolEnd", (True, "out ls"), n), ("think", "about rm", n + 1), ("tool", "rm", n + 1), ("toolEnd", (False, "out rm"), n + 1)])
            step("c", "pwd")
            write("assistant", [{"type": "tool_use", "id": "d", "name": "Bash", "input": {"command": "own"}}], program="sdk-cli")
            for _ in range(2):
                self.c.follow.look()
            self.assertEqual([(e["t"], e.get("behind")) for e in b.read(s, n + 7)], [("think", None), ("tool", None), ("toolEnd", None)])
            self.c.ending.set()

    def testStepsOfTheOthers(self):
        """Counted, not told apart by an id: those of a turn of the page do not come again."""
        did = lambda ident: [("tool", {"name": "shell", "title": ident, "input": ""}, ident), ("toolEnd", {"ok": True, "out": ""}, ident)]  # noqa: E731
        page = [{"n": 5, "t": "user", "text": "say two", "at": 1}]
        whole = [("user", "say one", ""), *did("a"), ("text", "one", ""), ("user", "there", ""), *did("b"), ("text", "yes", ""), *did("c")]
        talk = [(k, w) for k, w, _ in whole if k in ("user", "text")]
        shown = lambda new: [x[1]["title"] if x[0] == "tool" else x[1] for x in new if x[0] != "toolEnd"]  # noqa: E731
        new, now = follow.beyond(talk, [], 2, 0)
        self.assertEqual((shown(follow.withSteps(new, whole, 2, True)[0]), now["mark"]), (["there", "b", "yes", "c"], 4))
        self.assertEqual(shown(follow.withSteps([], whole, 4, True)[0]), ["c"])  # it still works there: nothing is said after it yet
        self.assertEqual(shown(follow.withSteps([], whole, 6, True)[0]), [])
        self.assertEqual(shown(follow.withSteps([], whole, None, True)[0]), [])  # from a version that did not count
        whole += [("user", "say two", ""), *did("d"), ("text", "two", ""), *did("e"), ("user", "more", ""), *did("f")]
        new, _ = follow.beyond([(k, w) for k, w, _ in whole if k in ("user", "text")], page, 4, 0)
        self.assertEqual(shown(follow.withSteps(new, whole, 6, False)[0]), ["more", "f"])

    def testNotTooMuchAtOnce(self):
        many = [("user", "u", "", 0), *(("tool", {"name": "x", "title": "", "input": "y" * 5000}, str(n), 0) for n in range(3000)), ("text", "t", "", 0)]
        out = journal.newest(many)
        self.assertEqual((out[0][0], out[-1][0], out[-2][2]), ("user", "text", "2999"))
        self.assertTrue(300 < len(out) < 410)

    def testTheOthers(self):
        talk, f = [], Path(self.tmp.name) / "talk"

        def write(*more):
            talk.extend(more)
            f.write_text(str(talk), encoding="utf-8")
        for agent, d in (("codex", codex), ("agy", agy)):
            talk.clear()
            f.unlink(missing_ok=True)
            with self.subTest(agent), mock.patch.object(d, "record", lambda *_: [f]), mock.patch.object(d, "told", lambda c, n: [(*x, "") for x in talk]):
                self.run_()
                s = self.say("say one", agent=agent)
                self.ended(s)
                write(("user", "say one"), ("text", "one"))
                time.sleep(0.8)
                self.assertEqual(self.said(s), ["say one", "one"])
                write(("user", "go on"), ("text", "I be"))
                self.until(lambda: len(self.said(s)) >= 4)
                talk[-1] = ("text", "I began and ended")
                write()
                self.until(lambda: self.said(s)[-1] == "I began and ended")
                write(("user", "go on"), ("text", "again"))
                self.say("say two", s)
                self.ended(s, 2)
                write(("user", "say two"), ("text", "two"), ("user", "say two"), ("text", "that was there"))
                self.until(lambda: len(self.said(s)) >= 10)
                time.sleep(0.6)
                self.assertEqual(self.said(s), ["say one", "one", "there go on", "I began and ended", "there go on", "again", "say two", "two", "there say two", "that was there"])
                self.end()

    def testOneLookFails(self):
        """The agent's program does not answer once: at the next look the page's own messages do not come a second time."""
        talk, f, fail = [], Path(self.tmp.name) / "talk", []

        def write(*more):
            talk.extend(more)
            f.write_text(str(talk), encoding="utf-8")

        def told(cwd, native):
            if fail:
                raise TimeoutError("no answer")
            return [(*x, "") for x in talk]
        with mock.patch.object(codex, "record", lambda *_: [f]), mock.patch.object(codex, "told", told):
            self.run_()
            s = self.say("say one", agent="codex")
            self.ended(s)
            write(("user", "say one"), ("text", "one"))
            self.until(lambda: self.c.book.meta[s].get("mark") == 2)
            self.say("wait 1;say two", s)
            self.until(lambda: self.state(s)["state"] == "running")
            write(("user", "wait 1;say two"), ("text", "two"))
            self.ended(s, 2)
            fail.append(1)
            write(("user", "from the terminal"), ("text", "yes"))
            sign = self.c.follow.sign(self.c.book.meta[s])
            self.until(lambda: self.c.book.meta[s].get("seen") == sign)
            fail.clear()
            write(("user", "again"), ("text", "ok"))
            self.until(lambda: "ok" in self.said(s))
            self.assertEqual(self.said(s), ["say one", "one", "wait 1;say two", "two", "there from the terminal", "yes", "there again", "ok"])

    def testAMessageDoesNotWaitForEver(self):
        f = Path(self.tmp.name) / "talk"
        with mock.patch.object(codex, "record", lambda *_: [f]), mock.patch.object(codex, "told", side_effect=lambda *_: time.sleep(2) or []), mock.patch.object(follow, "PATIENCE", 0.5):
            self.run_()
            s = self.say("say one", agent="codex")
            self.ended(s)
            f.write_text("x", encoding="utf-8")
            self.say("say two", s)
            self.ended(s, 2)
        self.assertEqual(self.said(s), ["say one", "one", "say two", "two"])


class TestCodexAndAntigravity(Base):
    """The same over their own protocols (tests/fake/rpc.py)."""
    AGENTS = {"codex": ("accept", "decline", "read-only"), "agy": ("yes", "no", "plan")}

    def calls(self, method):
        return [p for m, p in map(json.loads, (self.fake / "calls.txt").read_text("utf-8").splitlines()) if m == method]

    def testWork(self):
        self.run_()
        offered = {a["id"]: a for a in self.until(lambda: next((m["agents"] for m in self.ask("GET", "/api/agent")[1]["machines"] if len(m["agents"]) == 3 and all(a.get("models") for a in m["agents"])), None))}
        self.assertEqual([[m["id"] for m in offered[a]["models"]] for a in self.AGENTS], [["gpt-x"], ["gem"]])
        for agent, (yes, no, mode) in self.AGENTS.items():
            with self.subTest(agent):
                s = self.say("say one two;tool;ask rm x;ask ls", agent=agent, model=offered[agent]["models"][0]["id"], effort="low", mode=mode)
                for n, option in enumerate((yes, no)):
                    q = self.until(lambda: [e for e in self.seen(s) if e["t"] == "ask"][n:])[0]
                    self.assertEqual((q["title"], [o["kind"] for o in q["options"]][0]), (("rm x", "ls")[n], "allow"))
                    self.give("answer", session=s, ask=q["id"], option=option)
                found = self.ended(s)
                self.assertEqual(self.text(found), f"one two [{yes}][{no}]")
                self.assertEqual([(e["ok"], e["out"]) for e in found if e["t"] == "toolEnd"], [(True, "words")])
                self.say("say more", s)
                self.assertEqual(self.text(self.ended(s, 2)[-2:]).strip(), "more")
                native = self.c.book.meta[s]["native"]
                self.assertIn(native, [p.get("threadId") or p.get("sessionId") for p in self.calls("thread/resume" if agent == "codex" else "session/resume")])
                for text, how, error in (("say a;crash", "failed", "it broke"), ("fail", "failed", "no more tokens")):
                    s = self.say(text, agent=agent)
                    self.assertEqual((self.ended(s)[-1]["how"], self.ended(s)[-1]["error"]), (how, error))
                for text in ("say begun;wait 50", "say begun;ask rm"):
                    s = self.say(text, agent=agent)
                    self.until(lambda: self.text(self.seen(s)))
                    self.give("stop", session=s)
                    self.assertEqual(self.ended(s)[-1]["how"], "stopped")
        self.assertEqual([(p.get("sandbox"), p.get("approvalPolicy")) for p in self.calls("thread/start")][:1], [("read-only", "on-request")])
        self.assertEqual([(p["configId"], p["value"]) for p in self.calls("session/set_config_option")][:3], [("model", "gem"), ("thought_level", "low"), ("mode", "plan")])

    def testSessionsOfTheTerminal(self):
        self.run_()
        for agent, said in (("codex", ["Fix the lamp", "Done."]), ("agy", ["Fix the lamp", "Please", "Done."])):
            look = self.give("look", agent=agent, cwd=str(self.brain))
            past = self.until(lambda: self.ask("POST", "/api/agent/look", {"id": look})[1]["look"])["past"]
            self.assertEqual([(x["native"], x["title"]) for x in past], [("abc", "Fix the lamp")])
            s = str(uuid.uuid4())
            self.give("open", session=s, agent=agent, cwd=str(self.brain), native="abc")
            self.assertEqual([e.get("text") or e.get("add") for e in self.until(lambda: self.seen(s)[len(said) - 1:] and self.seen(s))], said)


class TestWhoMay(Base):
    def testOnlyAnApprovedDevice(self):
        self.run_()
        other = p256.newKey()
        _, stranger = self.hello(other, "Other")
        new = {"agent": "claude", "cwd": str(self.brain)}
        send = lambda **k: self.order("send", **{"session": str(uuid.uuid4()), "text": "say x", "new": new, **k})  # noqa: E731
        for body in (send(key=other, device=stranger), send(key=other), {**send(), "order": send()["order"]}):
            self.assertEqual(self.ask("POST", "/api/agent/order", body)[0], 403)
        # A server that was taken over sends what it likes: the computer says no by itself.
        good = send()
        old = {**json.loads(good["order"]), "id": str(uuid.uuid4()), "at": int(time.time()) - orders.LIFE - 5}
        away = {**json.loads(good["order"]), "id": str(uuid.uuid4()), "machine": "cd" * 8}
        before = {**json.loads(good["order"]), "id": str(uuid.uuid4()), "since": "0" * 16}  # agents were off and on again since
        sign = lambda o: {"device": self.device, "order": json.dumps(o), "sig": p256.b64(p256.sign(self.key, f"brain-agent|{json.dumps(o)}".encode()))}  # noqa: E731
        for body, why in ((send(key=other), "notApproved"), (send(key=other, device=stranger), "notApproved"), (sign(old), "tooOld"), (sign(away), "badInput"), (sign(before), "tooOld")):
            with self.assertRaises(orders.Refused) as e:
                orders.check(self.brain, self.machine, self.c.since, body)
            self.assertEqual(str(e.exception), why)
        self.assertEqual(self.c.book.meta, {})
        for more, why in (({"new": {**new, "cwd": str(self.brain.parent)}}, "noFolder"), ({"mode": "--x"}, "badInput"), ({"mode": "godMode"}, "noMode"), ({"new": {**new, "agent": "os"}}, "noAgent"),
                          ({"model": "a b"}, "badInput"), ({"files": [{"name": "x", "sha": "../../x", "size": 1}]}, "badInput")):
            ident = self.give("send", **{"session": str(uuid.uuid4()), "text": "say x", "new": new, **more})
            self.until(lambda: any(o["id"] == ident and o["refused"] == why for o in self.ask("GET", "/api/agent")[1]["machines"][0]["orders"]))
            self.assertEqual(self.ask("POST", "/api/agent/drop", self.back(ident))[0], 200)
        self.assertEqual((self.c.book.meta, self.ask("GET", "/api/agent")[1]["machines"][0]["orders"]), ({}, []))

    def testOnlyAnApprovedDeviceSendsFiles(self):
        other = p256.newKey()
        _, stranger = self.hello(other, "Other")
        self.assertEqual([self.upload(b"x", other, stranger)[0], self.upload(b"x", other)[0], self.upload(b"x")[0]], [403, 403, 200])
        self.assertEqual(len(list((hub.of(self.brain).dir / "files").iterdir())), 1)

    def testWhatADeviceGaveEndsWithIt(self):
        """Its waiting messages too, and the work that is on."""
        self.run_()
        s = self.say("say one;wait 50")
        self.until(lambda: self.text(self.seen(s)))
        self.say("say two", s)
        self.until(lambda: self.state(s)["queue"])
        self.ask("POST", "/api/devices/remove", {"id": self.device})
        found = self.ended(s, 2)
        self.assertEqual([(e["how"], e.get("error")) for e in found if e["t"] == "end"], [("stopped", None), ("failed", "notApproved")])
        self.assertNotIn("two", self.text(found))

    def testARemovedDeviceIsNotPushedOutOfTheList(self):
        for n in range(devicesPanel.REVOKED + 20):  # a stolen login makes and removes others
            with store.edit(self.brain) as d:
                d["devices"][f"x{n}"] = {"pub": "", "seen": 1}
                if n == 50:
                    devicesPanel.forget(d, self.device)
                devicesPanel.forget(d, f"x{n}")
        self.hello(self.key)  # it opens the page again
        self.assertIn(self.device, connect.ask(connect.read(self.brain), "hello", {"approved": [self.device]})["revoked"])

    def testRemovedOnThePage(self):
        c = self.run_()
        self.ended(self.say("say x"))
        body = self.order("send", session=str(uuid.uuid4()), text="say x", new={"agent": "claude", "cwd": str(self.brain)})
        self.ask("POST", "/api/devices/remove", {"id": self.device})
        self.assertEqual(self.ask("POST", "/api/agent/order", body)[0], 404)
        c.news.set()
        self.until(lambda: not (connect.read(self.brain) or {}).get("approved"), 40)

    def testSkipAllIsLogged(self):
        self.run_()
        self.ended(self.say("say x", mode="bypassPermissions"))
        self.ended(self.say("say x"))
        self.assertEqual([x["what"] for x in store.logged(self.brain)][:2], ["agentWork", "agentSkip"])

    def testNotAsRoot(self):
        with mock.patch.object(service, "isRoot", return_value=True), mock.patch("sys.stderr"):
            settings.put(self.brain, "features", None)
            features.run(self.brain, "off", "agent")
            self.assertEqual(features.run(self.brain, "on", "agent"), 1)
            self.assertFalse(features.isOn(self.brain, "agent"))
            self.assertEqual(connector.main(self.brain), 1)


class TestCuts(Base):
    """The connection breaks, answers get lost, the server and the connector start again: every message is done once, every entry is on the
    phone once and in order."""

    def chaos(self, seed, level=0.25):
        r, real, lock = random.Random(seed), connect.ask, threading.Lock()

        def ask(conn, action, body=None, timeout=40):
            with lock:
                before, after, twice = r.random() < level, r.random() < level, r.random() < level
            if before:
                raise connect.LinkError("offline")
            out = real(conn, action, body, timeout)
            if twice and action == "agentNews":  # it arrives late a second time
                real(conn, action, body, timeout)
            if after:
                raise connect.LinkError("offline")
            return out
        return mock.patch.object(connect, "ask", ask)

    def phone(self, session, r):
        """Asks after the number it has; some answers do not arrive."""
        got, after = [], 0
        def look():
            nonlocal after
            _, out = self.ask("GET", f"/api/agent?session={session}&after={after}")
            if r.random() < 0.3:
                return False
            for e in out.get("entries", []):
                got.append(e)
                after = e["n"]
            return sum(e["t"] == "end" for e in got) >= 4 and self.state(session)["state"] == "idle"
        self.until(look, 120)
        return got

    def testNothingLostNothingTwice(self):
        self.nothingLost(0)

    def testNothingLostNothingTwiceSecond(self):
        self.nothingLost(1)

    def testNothingLostNothingTwiceThird(self):
        self.nothingLost(2)

    def nothingLost(self, seed):
        with self.chaos(seed), mock.patch.object(connector, "FULL_AGAIN", 1), mock.patch.object(connector, "PART", 2000), mock.patch("agent.link.WAIT", 0.3):
            self.run_()
            words = [" ".join(f"{seed}w{turn}n{n}" for n in range(60)) for turn in range(4)]
            s = self.say("say " + words[0])
            for w in words[1:]:
                body = self.order("send", session=s, text="say " + w)
                for _ in range(3):  # the phone sends it again: it does not know that it arrived
                    self.ask("POST", "/api/agent/order", body)
            stop = threading.Event()

            def restarts():
                while not stop.wait(0.7):
                    with hub.CHANGED:
                        hub._hubs.clear()  # the server starts again, with what is on its disk
            t = threading.Thread(target=restarts); t.start()
            try:
                got = self.phone(s, random.Random(seed))
            finally:
                stop.set(); t.join()
            self.assertEqual([e["text"] for e in got if e["t"] == "user"], ["say " + w for w in words])
            self.assertEqual(self.text(got).split(), " ".join(words).split())
            self.assertEqual(len((self.fake / f"{s}.txt").read_text("utf-8").splitlines()), 4)
            self.assertEqual(self.text(self.c.book.read(s)).split(), " ".join(words).split())
            self.end()

    def testTheServerLostEverything(self):
        with mock.patch("agent.link.WAIT", 0.3):
            self.run_()
            s = self.say("say one two")
            was = self.ended(s)
            shutil.rmtree(hub.of(self.brain).dir)
            self.assertEqual(self.until(lambda: self.state(s) and self.seen(s)[2:] and self.seen(s)), was)

    def testTheConnectorIsKilled(self):
        """In the middle of the work: it says so, what waited goes on; done orders are not done again."""
        with mock.patch("agent.link.WAIT", 0.3):
            c = self.run_()
            s = self.say("say begun;wait 50")
            self.until(lambda: self.text(self.seen(s)))
            self.say("say after", s)
            self.until(lambda: self.state(s)["queue"])
            c.book.set = c.book.add = lambda *a, **k: 0  # nothing is written any more, as after a power cut
            self.end()
            path = c.book.file(s, "jsonl")
            with open(path, "a", encoding="utf-8") as f:
                f.write('{"n": 99, "t": "te')  # a line cut off
            self.run_()
            found = self.ended(s, 2)
            self.assertEqual([(e["how"], e.get("error")) for e in found if e["t"] == "end"], [("failed", "connectorEnded"), ("done", None)])
            self.assertEqual(self.text(found).split(), ["begun", "after"])
            self.assertEqual([e["n"] for e in found], sorted({e["n"] for e in found}))

    def testLinesLostOnTheComputer(self):
        """The server has more than the computer after a power cut: new entries come after them, for a phone that has seen those too."""
        with mock.patch("agent.link.WAIT", 0.3):
            self.run_()
            s = self.say("say one two;tool")
            last = self.ended(s)[-1]["n"]
            self.end()
            path = self.c.book.file(s, "jsonl")
            path.write_text("".join(path.read_text("utf-8").splitlines(keepends=True)[:-2]), encoding="utf-8")
            self.run_()
            self.until(lambda: self.c.book.meta[s]["last"] == last)
            self.say("say more", s)
            self.until(lambda: any(e["t"] == "end" for e in self.seen(s, last)))
            self.assertEqual(self.text(self.seen(s, last)).strip(), "more")

    def testNewEntriesBeforeTheServerSaidItsNumbers(self):
        """As above, and a message that waited here ran before the server answered."""
        with mock.patch("agent.link.WAIT", 0.3):
            self.run_()
            s = self.say("say one two;tool")
            was = self.ended(s)
            self.end()
            path = self.c.book.file(s, "jsonl")
            path.write_text("".join(path.read_text("utf-8").splitlines(keepends=True)[:1] + ['{"n": 2, "at": 1, "t": "end", "how": "done"}\n']), encoding="utf-8")
            book = journal.Journal(self.brain)
            book.set(s, queue=[{"id": str(uuid.uuid4()), "text": "say more", "files": [], "by": "Phone", "device": self.device, "model": "", "effort": "", "mode": ""}])
            with mock.patch.object(connect, "ask", side_effect=connect.LinkError("offline")):
                c = connector.Connector(self.brain)
                threading.Thread(target=c.run, args=(0.05,), daemon=True).start()
                self.c = c
                self.addCleanup(c.ending.set)
                self.until(lambda: not c.jobs and c.book.read(s)[-1]["n"] > 3 and c.book.read(s)[-1]["t"] == "end")
            found = self.ended(s, 2)
            self.assertEqual((found[:len(was)], self.text(found[len(was):]).strip()), (was, "more"))
            self.assertEqual([e["n"] for e in c.book.read(s)][-1], found[-1]["n"])

    def testAFileThatIsHeld(self):
        self.held("json")

    def testAFullDisk(self):
        self.held("jsonl")

    def testTheDoneFileIsHeld(self):
        self.held("done.json")

    def held(self, what):
        """Another program holds a file for a while, or the disk is full: nothing is stuck, nothing is done twice, all of it is written later."""
        real = {"save": journal.save, "open": open}
        with mock.patch("agent.link.WAIT", 0.3):
            self.run_()
            held = threading.Event()
            held.set()

            def save(path, data):
                if held.is_set() and path.suffix == ".json" and (path.name == what or path.parent.name == "sessions" and what == "json"):
                    raise PermissionError(13, "held")
                real["save"](path, data)

            def write(path, mode="r", *a, **k):
                if held.is_set() and what == "jsonl" and "a" in mode:
                    raise OSError(28, "disk full")
                return real["open"](path, mode, *a, **k)
            with mock.patch.object(journal, "save", save), mock.patch.object(journal, "open", write, create=True):
                s = self.say("say one two three")
                self.until(lambda: self.c.book.meta.get(s) and self.c.book.meta[s]["state"] == "idle" and self.c.book.meta[s]["last"] > 2)
                time.sleep(0.3)
                self.assertEqual([o["id"] for o in hub.of(self.brain).machines[self.machine]["orders"]] != [], True)  # the server keeps it so long
                held.clear()
                self.say("say four", s)
                found = self.ended(s, 2)
            self.assertEqual([e["t"] for e in found if e["t"] in ("user", "end")], ["user", "end"] * 2)
            self.assertEqual(self.text(found).split(), ["one", "two", "three", "four"])
            self.until(lambda: not hub.of(self.brain).machines[self.machine]["orders"])
            self.end()
            self.assertEqual(journal.Journal(self.brain).read(s), self.c.book.read(s))

    def testHalfAnEmojiInAnOldSession(self):
        self.run_()
        s = str(uuid.uuid4())
        self.c.book.make(s, agent="claude", cwd=str(self.brain), title="a \ud83d", native="", model="", effort="", mode="")
        self.c.book.add(s, "user", text="b \ud83d", old=True)
        self.assertTrue(self.c.book.settle())
        self.ended(self.say("say more", s))

    def testANewVersionWaitsForTheDisk(self):
        """A session's file is held while brain is updated: the program ends when all is written."""
        c = self.run_()
        s = self.say("wait 1;say one")
        self.until(lambda: [e["t"] for e in self.seen(s)] == ["user"] and (self.fake / f"{s}.txt").exists())
        with mock.patch.object(journal.Journal, "_entries", side_effect=PermissionError):
            self.until(lambda: c.book.meta.get(s) and c.book.meta[s]["state"] == "idle")
            with mock.patch.object(connector, "version", return_value="new"):
                time.sleep(0.5)
                self.assertTrue(self.thread.is_alive())
        with mock.patch.object(connector, "version", return_value="new"):
            self.thread.join(20)
        self.assertFalse(self.thread.is_alive())
        self.assertEqual([e["t"] for e in journal.Journal(self.brain).read(s)], ["user", "text", "end"])

    def testTheDiskKnowsFirst(self):
        """The session's file is held: the agent gets no message that a crash would make it get twice, and nobody hears a number that could change."""
        self.run_()
        with mock.patch.object(journal.Journal, "_entries", side_effect=PermissionError):
            s = self.say("say one")
            self.until(lambda: s in self.c.jobs and self.state(s))
            time.sleep(0.5)
            self.assertEqual((self.seen(s), (self.fake / f"{s}.txt").exists()), ([], False))
            with mock.patch.object(journal, "HELD", 0):  # a full disk: what is known is shown all the same
                self.c.news.set()
                self.until(lambda: [e["t"] for e in self.seen(s)] == ["user"])
        self.assertEqual([e["t"] for e in self.ended(s)], ["user", "text", "end"])

    def testAWorkTheStateDoesNotKnow(self):
        """Killed when the message was written down and the session's state was not: the next one says that the work was cut off."""
        self.run_()
        s = self.say("say one")
        self.ended(s)
        self.end()
        with self.c.book.file(s, "jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"n": 99, "at": 1, "t": "user", "text": "say two", "order": str(uuid.uuid4())}) + "\n")
        again = connector.Connector(self.brain)
        self.assertEqual((again.book.read(s)[-1]["error"], again.book.meta[s]["state"]), ("connectorEnded", "failed"))

    def testAWorkWithoutItsSession(self):
        """The same, and not even the session was written: its message comes again and is not given to the agent a second time."""
        self.run_()
        s = str(uuid.uuid4())
        body = self.order("send", session=s, text="say one", new={"agent": "claude", "cwd": str(self.brain)})
        path = self.c.book.file(s, "jsonl")
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"n": 1, "at": 1, "t": "user", "text": "say one", "order": json.loads(body["order"])["id"]}) + "\n", "utf-8")
        self.assertEqual(self.ask("POST", "/api/agent/order", body)[0], 200)
        self.assertEqual([e["t"] for e in self.ended(s)], ["user", "end"])
        self.assertFalse((self.fake / f"{s}.txt").exists())

    def testEntriesWithoutTheirSession(self):
        """The file with what a session is was not written before a crash, its entries were: the next message goes on after them."""
        self.run_()
        s = self.say("say one")
        last = self.ended(s)[-1]["n"]
        self.end()
        self.c.book.file(s, "json").unlink()
        self.run_()
        self.give("send", session=s, text="say two", new={"agent": "claude", "cwd": str(self.brain)})
        self.until(lambda: self.text(self.c.book.read(s, last)).strip() == "two")

    def testARefusedOneStaysRefused(self):
        """Its answer was lost and the connector began again."""
        c = self.run_()
        body = self.order("send", session=str(uuid.uuid4()), text="say x", new={"agent": "claude", "cwd": str(self.brain.parent)})
        ident = body["id"] = json.loads(body["order"])["id"]
        c.take(connect.read(self.brain), body)
        self.end()
        again = connector.Connector(self.brain)
        again.take(connect.read(self.brain), body)
        self.assertEqual((again.done, c.book.taken(ident)), ({ident: "noFolder"}, "noFolder"))

    def testLongTextsInOtherLetters(self):
        with mock.patch("agent.link.WAIT", 0.3), mock.patch("web.app.MAX_BODY", 3_000_000):  # the test writes them as \\uXXXX, a browser does not
            self.run_()
            s = self.say("say " + "Ж" * 199_000)
            self.until(lambda: self.all(s, 1))
            self.end()
            with mock.patch.object(hub, "QUIET", 0):
                [self.say("say " + "x" * 199_000, s) for _ in range(30)]
            self.run_()
            self.until(lambda: self.all(s, 31), 240)

    def all(self, session, ends):
        got, after = [], 0
        while found := self.seen(session, after):
            got, after = got + found, found[-1]["n"]
        return got if sum(e["t"] == "end" for e in got) >= ends else None

    def testAnswersNobodyWaitsForDoNotFillTheLine(self):
        self.run_()
        s = self.say("say x")
        self.ended(s)
        for _ in range(3):
            self.give("answer", session=s, ask=str(uuid.uuid4()), option="allow")
        self.until(lambda: not hub.of(self.brain).machines[self.machine]["orders"])

    def testAWrongClockDeletesNothing(self):
        c = self.run_()
        s = self.say("say x")
        self.ended(s)
        self.end()
        again = connector.Connector(self.brain)
        again.clock = (int(time.time()), time.monotonic())
        real = time.time
        with mock.patch.object(connector.time, "time", lambda: real() + 200 * 86400), mock.patch.object(connect, "ask", side_effect=connect.LinkError("offline")):
            again.jobs = {}
            t = threading.Thread(target=again.run, args=(0.05,), daemon=True)
            t.start()
            time.sleep(0.6)
            self.assertIn(s, again.book.meta)
            self.assertIn(self.device, codes.approved(self.brain, again.now()))
            again.ending.set()
            t.join(20)
        entry = connect.read(self.brain)["approved"][self.device]
        with mock.patch.object(codes.time, "time", lambda: real() + 200 * 86400):
            codes.save(self.brain, lambda _: None)  # the last use is written down now and then
            self.assertEqual(connect.read(self.brain)["approved"], {self.device: entry})
            connect.told(self.brain, {"revoked": [self.device]})  # taken away on the page: also then
        self.assertEqual(connect.read(self.brain)["approved"], {})
        c.book.meta[s]["queue"] = [{"id": "x"}]
        c.book.tidy(time.time() + 1e9)
        self.assertIn(s, c.book.meta)

    def testALateStop(self):
        self.run_()
        s = self.say("say x;wait 1")
        self.give("stop", session=s, turn=str(uuid.uuid4()))  # meant for one that is over
        self.assertEqual(self.ended(s)[-1]["how"], "done")

    def testAnswersToOneQuestion(self):
        """The computer is off: a second answer is not taken, the first can be taken back."""
        self.run_()
        s = self.say("ask rm")
        ask = self.until(lambda: [e for e in self.seen(s) if e["t"] == "ask"])[0]["id"]
        with mock.patch.object(connector.Connector, "take", lambda *_: None):
            first = self.give("answer", session=s, ask=ask, option="allow")
            self.assertEqual(self.ask("POST", "/api/agent/order", self.order("answer", session=s, ask=ask, option="deny"))[0], 409)
            with mock.patch.object(hub.Hub, "online", return_value=False):
                self.ask("POST", "/api/agent/drop", self.back(first))
            self.give("answer", session=s, ask=ask, option="deny")
        self.assertIn("was rejected", self.text(self.ended(s)))

    def testTakenBackWhileItIsOnItsWay(self):
        self.run_()
        s = str(uuid.uuid4())
        body = self.order("send", session=s, text="say x", new={"agent": "claude", "cwd": str(self.brain)})
        ident = json.loads(body["order"])["id"]
        self.assertEqual(self.ask("POST", "/api/agent/drop", self.back(ident))[0], 200)
        self.assertEqual(self.ask("POST", "/api/agent/order", body)[0], 200)  # it arrives after that
        done = self.say("say y")
        self.ended(done)
        self.assertIsNone(self.state(s))
        self.until(lambda: hub.of(self.brain).past)
        self.assertEqual(self.ask("POST", "/api/agent/drop", self.back(hub.of(self.brain).past[0]))[1], {"error": "tooLate"})

    def testAnotherComputerHasTheSession(self):
        self.run_()
        s = str(uuid.uuid4())
        with hub.CHANGED:
            hub.of(self.brain).machine("cd" * 8)["orders"].append({"id": str(uuid.uuid4()), "session": s, "kind": "send", "order": "", "device": "", "sig": ""})
        self.assertEqual(self.ask("POST", "/api/agent/order", self.order("send", session=s, text="say x", new={"agent": "claude", "cwd": str(self.brain)}))[0], 409)

    def testOffAndDropped(self):
        """The computer is off: the message waits and can be taken back; what waits longer is done when it is on again."""
        self.run_()
        self.ended(self.say("say x"))
        self.end()
        for t in threading.enumerate():  # a last request may be on its way: it would still take the message
            if t.name.endswith("(loop)"):
                t.join(20)
        with mock.patch.object(hub, "QUIET", 0):
            self.until(lambda: not self.ask("GET", "/api/agent")[1]["machines"][0]["online"], 40)
        s, never = self.say("say later"), self.say("say never")
        waits = {o["session"]: o for o in self.ask("GET", "/api/agent")[1]["machines"][0]["orders"]}
        self.assertEqual((waits[s]["text"], waits[s]["given"]), ("say later", False))
        key, other = self.hello()  # a login alone, or somebody else's signature, takes nothing back
        for body in ({"id": waits[never]["id"]}, self.back(waits[never]["id"], key, other), self.back(waits[never]["id"], key), {**self.back(waits[s]["id"]), "id": waits[never]["id"]}):
            self.assertEqual(self.ask("POST", "/api/agent/drop", body), (403, {"error": "notApproved"}))
        self.assertEqual(self.ask("POST", "/api/agent/drop", self.back(waits[never]["id"]))[0], 200)
        self.run_()
        self.ended(s)
        self.assertIsNone(self.state(never))

    def testThePageWaits(self):
        """Its question is answered when something comes, not before."""
        self.run_()
        s = self.say("say one;wait 3;say two;wait 2")
        self.until(lambda: self.text(self.seen(s)).strip() == "one")
        time.sleep(1.2)
        rev, last, start = self.ask("GET", "/api/agent")[1]["rev"], self.seen(s)[-1]["n"], time.monotonic()
        out = {"rev": rev}
        while "entries" not in out:  # the lists may change in between: it asks again
            _, out = self.ask("GET", f"/api/agent?session={s}&after={last}&rev={out['rev']}&wait=1&device={self.device}")
        self.assertEqual(self.text(out["entries"]).strip(), "two")
        self.assertGreater(time.monotonic() - start, 0.3)
        self.ended(s)
        self.assertEqual([n["skip"] for n in store.read(self.brain)["notices"] if n["kind"] == "done"], [self.device])  # it is looking


class TestSwitch(Base):
    def testOffLeavesNothing(self):
        self.run_()
        self.ended(self.say("say x"))
        self.assertIn("agent", self.ask("GET", "/api/status")[1]["panels"])
        self.end()
        home = Path(self.tmp.name) / "home"
        noted, other = (home / ".gemini/antigravity-cli/mcp" / n for n in ("brainChat", "other"))
        for folder in (noted, other):  # what Antigravity writes down of a server
            folder.mkdir(parents=True)
            for name in ("giveFile.json", "instructions.md"):
                (folder / name).write_text("x", encoding="utf-8")
        with mock.patch.object(Path, "home", return_value=home):
            features.run(self.brain, "off", "agent")
        self.assertEqual((noted.exists(), other.exists()), (False, True))
        self.assertEqual((settings.read(self.brain), journal.home(self.brain).exists()), ({"features": {"notify": True}}, False))
        self.assertEqual(self.ask("GET", "/api/agent")[0], 404)
        features.dropUnused(self.brain)
        self.assertFalse((store.folder(self.brain) / "agent").exists())
        self.assertEqual(self.ask("POST", "/api/link/agent", {"machine": self.machine}, {"Origin": None, "X-User": None, "CF-Access-Client-Secret": "secret"})[0], 404)

    def testAChoiceThatCannotBeRead(self):
        """Held by another program: that is not "off", nothing is ended or deleted."""
        self.run_()
        self.ended(self.say("say x"))
        with mock.patch.object(features.fsUtil, "currentBytes", side_effect=PermissionError):
            self.assertEqual((features.isOn(self.brain, "agent"), features.isOff(self.brain, "agent"), features.follow(self.brain)), (False, False, []))
        (self.brain / "settings.json").write_text("{", encoding="utf-8")
        features.dropUnused(self.brain)
        self.assertTrue(hub.of(self.brain).machines and journal.home(self.brain).exists() and self.thread.is_alive())

    def testNotOnTheLocalPage(self):
        self.assertNotIn("agent", Web(self.web.store, "1").panels())

    def testOnAtAnotherComputer(self):
        features.run(self.brain, "off", "agent")
        settings.put(self.brain, feature.KEY, {"laptop": True})
        self.assertIn("agent", self.ask("GET", "/api/status")[1]["panels"])
        self.assertFalse(features.isOn(self.brain, "agent"))

    def testFolderDeleted(self):
        copy = Path(self.tmp.name) / "runtime"
        shutil.copytree(RUNTIME, copy, ignore=shutil.ignore_patterns("__pycache__", "static"))
        shutil.rmtree(copy / "agent")
        code = ("import sys; sys.path.insert(0, r'%s')\nfrom pathlib import Path\nfrom core import features\nfrom web.app import Web\nfrom install import remove\nfrom devices import link, codes\n"
                "b = Path(r'%s')\nprint(features.on(b), sorted(features.panels(b)), features.links(b))") % (copy, self.brain)
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "['notify', 'panel'] ['devices', 'notify', 'panel'] {}", out.stderr)
        for one in ("codex", "agy"):  # one agent less
            self.assertTrue((RUNTIME / "agent" / f"{one}.py").is_file())
        with self.assertRaises(orders.Refused):
            connector.driver("nope")

    def testFolders(self):
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        self.assertFalse(folders.allowed(self.brain, str(other)))
        with mock.patch("builtins.print"):
            self.assertEqual(folders.change(self.brain, "add", str(other)), 0)
            self.assertTrue(folders.allowed(self.brain, str(other)))
            self.assertFalse(folders.allowed(self.brain, str(other / "in")))
            self.assertEqual(folders.change(self.brain, "remove", str(other)), 0)
            self.assertEqual(folders.change(self.brain, "add", str(other / "nope")), 1)
        self.assertEqual([f["path"] for f in folders.all(self.brain)], [str(self.brain)])


if __name__ == "__main__":
    unittest.main()
