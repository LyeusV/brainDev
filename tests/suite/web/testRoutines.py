"""Routines (runtime/agent/routines.py): when they begin, what they may do, what the phone hears. The server, connector and stand-ins of testAgent.py."""

import json
from datetime import datetime, timedelta
from unittest import mock

from tests.suite.web import testAgent as A
from agent import claude, codex, connector, reset, routinePanel, routines  # noqa: E402
from devices import store  # noqa: E402

R = {"key": "news", "name": "News", "text": "say hello there", "days": [], "time": "09:00", "agent": "claude", "model": "haiku", "effort": "", "folder": "", "writes": False, "may": [], "commands": []}
DAY = datetime(2026, 12, 28, 8, 0)  # a Monday


class Clock(datetime):
    at = DAY

    @classmethod
    def now(cls, tz=None):
        return cls.at


class TestTimes(A.unittest.TestCase):
    def testLatest(self):
        self.assertEqual(routines.latest(R, DAY), datetime(2026, 12, 27, 9))
        self.assertEqual(routines.latest(R, DAY + timedelta(hours=1)), datetime(2026, 12, 28, 9))
        self.assertEqual(routines.latest({**R, "days": [2]}, DAY), datetime(2026, 12, 23, 9))
        self.assertEqual(routines.latest({**R, "days": [0]}, DAY), datetime(2026, 12, 21, 9))

    def testWhatIsNotARoutine(self):
        self.assertEqual(routines.clean({**R, "days": [4, 0, 0], "more": 1}), {**R, "days": [0, 4]})
        self.assertEqual(routines.clean({**R, "text": "read\u200b my\u202e mail\U000e0041", "name": "a\u2066b"}), {**R, "text": "read my mail", "name": "ab"})  # nothing hidden from who approves it
        for bad in ({"key": "../x"}, {"key": ""}, {"name": " "}, {"text": ""}, {"time": "9:00"}, {"time": "24:00"}, {"agent": "sh"}, {"model": "--x"}, {"days": [7]}, {"days": [True]}, {"days": ["mon"]},
                    {"commands": ["gh; rm x"]}, {"commands": ["gh *"]}, {"commands": ["-x"]}, {"may": ["a,b"]}, {"may": "web"}, {"may": ["/x"]}, {"text": "x" * 8001}):
            with self.subTest(bad), self.assertRaises(ValueError):
                routines.clean({**R, **bad})

    def testCommandsAndTools(self):
        rule = {**R, "commands": ["gh run list"], "may": ["claude.ai Gmail", "Files/read", "web"]}
        for command, ok in (("gh run list", 1), ("gh run list --limit 5", 1), ("gh run listen", 0), ("gh run", 0), ("gh run list; rm x", 0), ("gh run list && x", 0), ("gh run list $(x)", 0),
                            ("gh run list `x`", 0), ("gh run list\nx", 0), ("gh run list > a", 0), ("x gh run list", 0), (None, 0), ("gh run list --jq '.[] | select(.x==\"a\") | \"\\(.b)\"'", 1),
                            ("gh run list 'a' ; rm 'b'", 0), ("gh run list \"a'b\" ; rm 'c\"", 0), ("gh run list \\' ; rm x '", 0), ("gh run list 'a", 0), ("gh run list 'a\u2019 ; rm x \u2018b'", 0),
                            ("gh run list \"a b\"", 1), ("gh run list 'a' \"$(x)\"", 0), ("gh run list '\n'", 0)):
            self.assertEqual(routines.runs(rule, command), bool(ok), command)
        with mock.patch.object(routines.os, "name", "nt"), mock.patch.object(routines.shutil, "which", lambda x: {"gh": "C:/gh/gh.EXE", "mvn": "C:/m/mvn.CMD"}.get(x)):
            for command, ok in (("gh run list --jq '.[] | .x'", 1), ("mvn test", 1), ("mvn test 'a b'", 1), ("mvn test 'x&whoami'", 0), ("mvn test x%PATH%", 0), ("mvn test 'x|y'", 0), ("own test 'x&y'", 0)):
                self.assertEqual(routines.runs({**rule, "commands": ["gh run list", "mvn test", "own test"]}, command), bool(ok), command)
        for server, tool, ok in (("claude_ai_Gmail", "search", 1), ("Files", "read", 1), ("Files", "delete", 0), ("web", "x", 0), ("Gmail", "search", 0)):
            self.assertEqual(routines.allows(rule, server, tool), bool(ok), (server, tool))

    def testWritingIsNotRunning(self):
        """Who may change files does not change what starts by itself: hooks, brain's own code."""
        job = mock.Mock(rule={**R, "writes": True}, cwd=str(A.Path(self.id()).absolute()), ask=lambda *_, **k: {"option": "deny"})
        for path, ok in (("notes/a.md", 1), (".github/x.yml", 1), (".brain/brain.py", 0), (".Brain./web/serve.py", 0), ("notes/../.claude/settings.json", 0), ("sub/.git/hooks/x", 0), (".brain::$INDEX_ALLOCATION/brain.py", 0)):
            for tool, key in (("Write", "file_path"), ("Edit", "file_path"), ("NotebookEdit", "notebook_path")):
                for full in (path, str(A.Path(job.cwd) / path)):
                    self.assertEqual(claude.ruled(job, tool, {key: full})["behavior"], "pass" if ok else "deny", full)

    def testNothing(self):
        self.assertTrue(routines.nothing(" **NOTHING**.\n"))
        self.assertFalse(routines.nothing("NOTHING new, but look"))
        self.assertFalse(routines.nothing(""))


class Base(A.Base):
    def setUp(self):
        super().setUp()
        Clock.at = DAY
        p = mock.patch.object(connector, "datetime", Clock)
        p.start()
        self.addCleanup(p.stop)

    def there(self, key="news"):
        return next((r for m in self.ask("GET", "/api/agent")[1]["machines"] for r in m["routines"] if r["key"] == key), {})

    def on(self, **more):
        r = {**R, **more}
        self.give("routine", text=r["key"], routine=r)
        self.until(lambda: self.there(r["key"]).get("on"))
        return r

    def ran(self, key="news", times=1):
        """The sessions it made, when they are over."""
        return self.until(lambda: len(found := [m for m in self.c.runs(key) if m["state"] in ("idle", "failed", "stopped") and not m.get("queue") and m["id"] not in self.c.jobs]) >= times and found)

    def call(self, session):
        return json.loads((self.fake / f"{session}.txt").read_text("utf-8").splitlines()[0])


class TestRoutines(Base):
    def testAtItsTimeOnce(self):
        self.run_()
        self.on(text="say hello there " + "and on " * 40)
        A.time.sleep(0.4)
        self.assertEqual(self.c.runs("news"), [])  # yesterday's is past
        Clock.at = DAY + timedelta(hours=1, seconds=5)
        s = self.ran()[0]
        A.time.sleep(0.4)
        self.assertEqual(len(self.c.runs("news")), 1)
        args, text, _ = self.call(s["id"])
        self.assertTrue(text.startswith("say hello there and on"))
        self.assertIn('the routine "News"', text)
        self.assertEqual([args[args.index(k) + 1] for k in ("--model", "--permission-mode", "--tools")], ["haiku", "dontAsk", "Read,Glob,Grep,ToolSearch,Skill"])
        found = self.until(lambda: self.state(s["id"]))
        self.assertEqual((found["routine"], found["title"]), ("news", "News"))
        self.until(lambda: ("routine", "News") in self.notices())
        said = store.read(self.brain)["notices"][-1]
        self.assertEqual((said["to"], said["text"][:18]), (f"agent/{s['id']}", "hello there and on"))
        self.until(lambda: self.there()["last"]["session"] == s["id"])
        Clock.at += timedelta(days=1)  # the next day it knows what it said
        second = self.ran(times=2)[1]
        self.assertIn("\nhello there and on", self.call(second["id"])[1])

    def testAfterARestartNotTwice(self):
        self.run_()
        self.on()
        Clock.at = DAY + timedelta(hours=1)
        self.ran()
        self.end()
        self.run_()
        A.time.sleep(0.4)
        self.assertEqual(len(self.c.runs("news")), 1)

    def testTheComputerWasOff(self):
        self.run_()
        self.on()
        self.end()
        Clock.at = DAY + timedelta(hours=2, minutes=30)  # an hour and a half late: done
        self.run_()
        self.ran()
        self.end()
        Clock.at = datetime.now().replace(hour=23, minute=0)  # days later, eleven at night
        self.run_()
        skipped = self.until(lambda: self.there().get("skipped"))
        self.assertEqual((skipped["why"], len(self.c.runs("news"))), ("late", 1))

    def testASkippedOneIsTold(self):
        from agent import link  # noqa: PLC0415
        now = int(A.time.time())
        r = {"key": "news", "name": "News", "skipped": {"at": now - 9000, "why": "late"}}
        self.assertTrue(link.missed(r, []))
        self.assertFalse(link.missed(r, [r]))
        self.assertFalse(link.missed({**r, "skipped": {"at": now - 9000, "why": "works"}}, []))
        self.assertFalse(link.missed({**r, "skipped": {"at": now - 90000, "why": "late"}}, []))

    def testTheOneBeforeStillWorks(self):
        self.run_()
        self.on(text="say a;wait 30")
        Clock.at = DAY + timedelta(hours=1)
        s = self.until(lambda: self.c.runs("news") and self.c.jobs and self.c.runs("news"))[0]
        self.refused("routineNow", "works", text="news", routine={**R})
        Clock.at += timedelta(days=1)
        self.assertEqual(self.until(lambda: self.there().get("skipped"))["why"], "works")
        with mock.patch.object(routines, "LONGEST", 0):  # and what never ends is ended
            self.assertEqual((self.ended(s["id"])[-1]["how"], self.ended(s["id"])[-1]["error"]), ("failed", "tooLong"))
        self.until(lambda: ("failed", "News") in self.notices())

    def testTheClockWasWrong(self):
        self.run_()
        self.on()
        self.c.routines.set("news", seen="2031-01-01T09:00")
        self.until(lambda: self.c.routines.all["news"]["seen"] == "2026-12-27T09:00")
        self.assertEqual(self.c.runs("news"), [])
        Clock.at = DAY + timedelta(hours=1)
        self.ran()

    def testNothingToTell(self):
        self.run_()
        self.give("routineNow", text="news", routine={**R, "text": "say NOTHING"})  # never switched on: this once
        s = self.ran()[0]
        self.assertTrue(self.ended(s["id"])[-1]["quiet"])
        self.until(lambda: self.state(s["id"])["state"] == "idle")
        self.assertEqual(([n for n in self.notices() if n[0] != "machine"], self.there()), ([], {}))

    def testWhatItMay(self):
        self.run_()
        steps = "use Bash gh run list;use Bash rm x;use Read x;use WebFetch x;use Write x;use mcp__Mail__search x;use mcp__Mail__send x;use Agent x;ask rm x;question;env BRAIN_ROUTINE"
        self.on(text=steps, commands=["gh run list"], may=["Mail/search"])
        self.give("routineNow", text="news", routine={**R, "text": steps, "commands": ["gh run list"], "may": ["Mail/search"]})
        s = self.ran()[0]
        found = self.ended(s["id"])
        self.assertEqual([e["t"] for e in found if e["t"] == "ask"], [])
        said = self.text(found)
        self.assertTrue(said.startswith("[allow][deny][pass][deny][deny][allow][deny][deny][deny:"), said)
        self.assertTrue(said.endswith('["deny", null]1'), said)
        self.assertIn("Not allowed in this routine: Write", [e.get("text") for e in found if e["t"] == "note"])
        self.assertIn("Bash,PowerShell", self.call(s["id"])[0][self.call(s["id"])[0].index("--tools") + 1])
        # the user writes on: a session as any other, that asks again
        self.say("ask ls;env BRAIN_ROUTINE", s["id"])
        q = self.until(lambda: [e for e in self.seen(s["id"]) if e["t"] == "ask"])[0]
        self.give("answer", session=s["id"], ask=q["id"], option="allow")
        self.assertTrue(self.text(self.ended(s["id"], 2)).endswith("[allow:]-"))
        self.until(lambda: self.state(s["id"])["routine"] == "")

    def testThePrivateFolderIsClosed(self):
        self.run_()
        self.give("routineNow", text="news", routine={**R, "text": "closed"})
        self.assertIn("/**/private/**)", self.text(self.ended(self.ran()[0]["id"])))
        self.assertEqual(self.text(self.ended(self.say("closed"))), "[]")  # in a session the user is there
        for path, rule in (("C:\\a b\\c", "//c/a b/c"), ("/home/a/", "//home/a")):
            self.assertEqual(claude.asRule(path), rule)

    def testWritesAndTheWeb(self):
        self.run_()
        self.give("routineNow", text="news", routine={**R, "text": "use Write x;use WebSearch x", "writes": True, "may": ["web"]})
        s = self.ran()[0]
        args = self.call(s["id"])[0]
        self.assertEqual((self.text(self.ended(s["id"])), args[args.index("--permission-mode") + 1]), ("[pass][allow]", "acceptEdits"))

    def testOffAndWithoutItsDevice(self):
        self.run_()
        self.on()
        self.give("routineOff", text="news")
        self.until(lambda: self.there()["on"] is False)
        self.on()
        self.ask("POST", "/api/devices/remove", {"id": self.device})
        self.until(lambda: not self.c.routines.all["news"]["on"])
        self.assertEqual(self.c.routines.all["news"]["why"], "notApproved")
        Clock.at = DAY + timedelta(hours=1)
        A.time.sleep(0.4)
        self.assertEqual(self.c.runs("news"), [])

    def testGone(self):
        self.run_()
        self.on()
        self.give("routineOff", text="news", gone=True)
        self.until(lambda: not self.there())

    def testRefused(self):
        self.run_()
        self.refused("routine", "badInput", text="news", routine={**R, "time": "x"})
        self.refused("routine", "noFolder", text="news", routine={**R, "folder": str(self.fake)})
        with mock.patch.object(routines, "MOST", 0):
            self.refused("routine", "tooMany", text="news", routine=R)

    def testOnlySomeAreKept(self):
        self.run_()
        with mock.patch.object(routines, "KEEP", 2):
            for n in range(3):
                self.give("routineNow", text="news", routine=R)
                self.until(lambda: len(self.ran()) >= min(n + 1, 2) and len(self.c.book.meta) == min(n + 1, 2) and not self.c.jobs)
        self.assertEqual(len(self.c.runs("news")), 2)

    def testAFileThatCannotBeRead(self):
        folder = A.journal.home(self.brain)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "routines.json").write_text('{"news": {"key": "news", "on": true}, "x": 5}', "utf-8")
        self.run_()
        self.assertEqual(self.c.routines.all, {})

    def testServersOfClaude(self):
        self.run_()
        start = A.subprocess.Popen
        with mock.patch.object(claude.subprocess, "Popen", lambda c, **k: start(A.fake(c), **k)):
            look = self.give("look", agent="claude", cwd=str(self.brain), what="servers")
            found = self.until(lambda: self.ask("POST", "/api/agent/look", {"id": look})[1]["look"])["servers"]
        self.assertEqual(found, [{"name": "claude.ai Mail", "ok": True, "tools": ["search", "send"]}, {"name": "Drive", "ok": False, "tools": []}])


class TestOthers(Base):
    """Codex and Antigravity (tests/fake/rpc.py)."""

    def calls(self, method):
        return [p for m, p in map(json.loads, (self.fake / "calls.txt").read_text("utf-8").splitlines()) if m == method]

    def testRefusedWithoutAQuestion(self):
        self.run_()
        for agent, no in (("codex", "decline"), ("agy", "no")):
            with self.subTest(agent):
                self.give("routineNow", text=agent, routine={**R, "key": agent, "agent": agent, "model": "", "text": "say hi;ask rm x"})
                found = self.ended(self.ran(agent)[0]["id"])
                self.assertEqual(self.text(found), f"hi [{no}]")
                self.assertEqual([e["t"] for e in found if e["t"] == "ask"], [])

    def testCodexHasOnlyWhatWasChosen(self):
        self.run_()
        self.give("routineNow", text="news", routine={**R, "agent": "codex", "model": "", "may": ["mail/search"]})
        self.ended(self.ran()[0]["id"])
        p = self.calls("thread/start")[-1]
        self.assertEqual((p["sandbox"], p["approvalsReviewer"]), ("read-only", "user"))
        self.assertEqual({k: v for k, v in p["config"].items() if "brainChat" not in k}, {"web_search": "disabled", "mcp_servers.disk.enabled": False,
                         "mcp_servers.mail.enabled": True, "mcp_servers.mail.enabled_tools": ["search"], "mcp_servers.mail.default_tools_approval_mode": "approve"})


class TestReset(Base):
    """An agent whose limit was used up goes on when it begins anew (runtime/agent/reset.py)."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(reset, "AFTER", 0)
        p.start()
        self.addCleanup(p.stop)
        self.run_()

    def switch(self, on=True):
        self.assertEqual(self.ask("POST", "/api/agent/goOnAtReset", {"on": on})[1], {"goOn": on})

    def waits(self, s):
        return self.until(lambda: (x := self.state(s)) and x["state"] == "failed" and x["queue"])

    def testGoesOnOnce(self):
        self.switch()
        with mock.patch.object(reset, "SAY", f"say again;limit {int(A.time.time()) + 3}"):  # and it is used up once more, before it did anything
            s = self.say(f"say a;limit {int(A.time.time()) + 3}")
            found = self.ended(s, 2)
        self.assertEqual([(e.get("auto"), e.get("by")) for e in found if e["t"] == "user"], [(None, "Phone"), (True, "")])
        self.assertEqual([e["how"] for e in found if e["t"] == "end"], ["failed", "failed"])
        self.until(lambda: self.state(s)["state"] == "failed")
        A.time.sleep(0.5)
        self.assertEqual(self.state(s)["queue"], [])

    def testWaitsForItsTime(self):
        self.switch()
        at = int(A.time.time()) + 5000
        s = self.say(f"say a;limit {at}")
        q = self.waits(s)[0]
        self.assertEqual((q["from"], q["auto"], q["text"]), (at, True, reset.SAY))
        self.say("say b", s)  # the user goes on: nothing waits any more
        self.assertIn("b", self.text(self.ended(s, 2)))
        self.assertEqual(self.state(s)["queue"], [])

    def testTriedAgainBefore(self):
        """The user says "try again" while it waits for its time: it begins, and what waited does not come a second time."""
        self.switch()
        s = self.say(f"say a;limit {int(A.time.time()) + 5000}")
        self.waits(s)
        self.give("again", session=s, turn=self.seen(s)[0]["order"])
        found = self.ended(s, 2)
        self.assertEqual([e.get("auto") for e in found if e["t"] == "user"], [None, None])
        self.assertEqual(len(self.waits(s)), 1)

    def testSwitchedOffMeanwhile(self):
        self.switch()
        s = self.say(f"limit {int(A.time.time()) + 3}")
        self.waits(s)
        self.switch(False)
        self.until(lambda: not self.state(s)["queue"])
        self.assertEqual(sum(e["t"] == "user" for e in self.seen(s)), 1)

    def testOffAndNoTime(self):
        s = self.say(f"limit {int(A.time.time()) + 1}")
        self.ended(s)
        self.switch()
        t = self.say(f"limit {int(A.time.time()) + 90 * 86400}")
        self.ended(t)
        A.time.sleep(1.5)
        for x in (s, t):
            self.assertEqual((self.state(x)["queue"], len(self.seen(x))), ([], 3 if "text" in [e["t"] for e in self.seen(x)] else 2))

    def testTheOthersSayItInTheirWay(self):
        self.switch()
        now = int(A.time.time())
        with mock.patch.object(codex, "limits", lambda cwd: [{"of": "session", "model": "", "used": 40, "resets": now + 50}, {"of": "week", "model": "", "used": 100, "resets": now + 7000}]):
            s = self.say("tool;limit", agent="codex")
            self.assertEqual(self.waits(s)[0]["from"], now + 7000)
        s = self.say("tool;limit", agent="agy")
        self.assertAlmostEqual(self.waits(s)[0]["from"], now + 2 * 3600 + 51 * 60 + 52, delta=30)

    def testItsWords(self):
        for text, n in (("Resets in 2h51m52s.: RESOURCE", 10312), ("resets in 3d 4h", 273600), ("Resets in 45s", 45), ("resets at 5", 0), ("", 0)):
            self.assertEqual(reset.seconds(text), n, text)
        self.switch()
        s = self.say("limit 5:40am")
        self.assertEqual(datetime.fromtimestamp(self.waits(s)[0]["from"]).strftime("%H:%M"), "05:40")

    def testARoutineSwitchedOffDoesNotGoOn(self):
        self.switch()
        self.on(text=f"limit {int(A.time.time()) + 5000}")
        self.give("routineNow", text="news", routine={**R, "text": f"limit {int(A.time.time()) + 5000}"})
        s = self.until(lambda: self.c.runs("news"))[0]["id"]
        self.assertTrue(self.waits(s)[0]["auto"])
        self.give("routineOff", text="news")
        self.until(lambda: not self.there().get("on"))
        self.assertEqual(self.c.book.meta[s]["queue"], [])

    def testARoutineKeepsItsLimits(self):
        self.switch()
        with mock.patch.object(reset, "SAY", "use Write x"):
            self.give("routineNow", text="news", routine={**R, "text": f"limit {int(A.time.time()) + 2}"})
            s = self.until(lambda: self.c.runs("news"))[0]
            self.assertIn("[deny]", self.text(self.ended(s["id"], 2)))
            self.assertIn("[deny]", self.c.answer(s["id"]))


class TestPanel(Base):
    def testNotes(self):
        status, out = self.ask("POST", "/api/routines/save", {"routine": {**R, "days": [0, 2], "may": ["web", "Mail/search"], "commands": ["gh run list"]}, "computer": "Pc", "new": True})
        self.assertEqual(status, 200, out)
        text = (self.brain / "routines/news.md").read_text("utf-8")
        self.assertTrue(text.startswith("---\ntype: routine\ndays: mon, wed\ntime: 09:00\nagent: claude\nmodel: haiku\neffort:\nfolder:\ncomputer: Pc\nwrites: no\nmay: web, Mail/search\ncommands: gh run list\n---\n\n# News\n\nsay hello"), text)
        self.assertEqual(out["routines"], [{**R, "days": [0, 2], "may": ["web", "Mail/search"], "commands": ["gh run list"], "computer": "Pc", "bad": False, "path": "routines/news.md"}])
        self.assertEqual(self.ask("POST", "/api/routines/save", {"routine": {**R, "text": "other"}, "computer": "Pc", "new": True})[0], 409)
        self.assertEqual(self.ask("POST", "/api/routines/save", {"routine": {**R, "key": "../x"}, "computer": "Pc"})[0], 400)
        self.assertEqual(self.ask("POST", "/api/routines/save", {"routine": R, "computer": "a\nb"})[0], 400)
        kept = lambda: [f.read_text("utf-8") for f in (self.brain / "trash").glob("*/routines/news*.md")]  # noqa: E731
        shown = {k: out["routines"][0][k] for k in R}
        self.assertEqual(self.ask("POST", "/api/routines/save", {"routine": R, "computer": "Pc", "was": shown})[0], 200)
        self.assertEqual(kept(), [])
        note = self.brain / "routines/news.md"  # an agent writes into it while the form is open
        note.write_text(note.read_text("utf-8").replace("say hello there", "words of an agent"), encoding="utf-8")
        self.assertEqual(self.ask("POST", "/api/routines/save", {"routine": {**R, "time": "10:00"}, "computer": "Pc", "was": R})[0], 200)
        self.assertEqual(["words of an agent" in x for x in kept()], [True])
        status, out = self.ask("POST", "/api/routines/delete", {"key": "news"})
        self.assertEqual((status, out["routines"]), (200, []))
        self.assertEqual(self.ask("POST", "/api/trash/restore", {"id": out["trashed"]})[1]["restored"], "routines/news.md")

    def testWrittenByHand(self):
        r = routinePanel.parse("x", "---\ntype: routine\ndays: Monday, fri\ntime: 8:30\n---\n# Mails\n\nLook at them.\n")
        self.assertEqual((r["name"], r["text"], r["days"], r["time"], r["agent"], r["bad"]), ("Mails", "Look at them.", [0, 4], "08:30", "claude", False))
        for bad in ("days: someday\ntime: 08:30", "time: 25:00", "days: mon"):
            self.assertTrue(routinePanel.parse("x", f"---\ntype: routine\n{bad}\n---\n# A\n\nB\n")["bad"], bad)
        self.assertEqual(routinePanel.parse("x", routinePanel.write({**R, "key": "x"}, "")), {**R, "key": "x", "computer": "", "bad": False})


if __name__ == "__main__":
    A.unittest.main()
