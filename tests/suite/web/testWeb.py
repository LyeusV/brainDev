"""brain web: security gate, panels on a test brain, task writes, a real server over HTTP."""

import http.client
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.message import Message
from pathlib import Path

from tests.helpers import run

from web import control, security  # noqa: E402
from web.panels import PANELS, files, memory, overview, review, search, sessions, tasks, usage  # noqa: E402
from web.panels.base import PanelError  # noqa: E402
from web.server import WebServer  # noqa: E402
from web.store import NotAllowed, Store  # noqa: E402

NOW = datetime(2026, 12, 16, 10, 30)


def headers(**pairs) -> Message:
    m = Message()
    for key, value in pairs.items():
        m[key.replace("_", "-")] = value
    return m


class Brain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        r = run("init", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.store = Store(self.brain, clock=lambda: NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = self.brain / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
        return p


class TestGate(unittest.TestCase):
    def setUp(self):
        self.now = [0.0]
        self.gate = security.Gate(7373, clock=lambda: self.now[0])

    def testHost(self):
        self.assertIsNone(self.gate.refuse(headers(Host="127.0.0.1:7373")))
        self.assertIsNone(self.gate.refuse(headers(Host="localhost:7373")))
        self.assertEqual(self.gate.refuse(headers(Host="evil.com:7373")), "wrongHost")
        self.assertEqual(self.gate.refuse(headers(Host="127.0.0.1:7374")), "wrongHost")
        self.assertEqual(self.gate.refuse(headers()), "wrongHost")

    def testOriginAndFetchSite(self):
        ok = {"Host": "127.0.0.1:7373"}
        self.assertIsNone(self.gate.refuse(headers(**ok, Origin="http://127.0.0.1:7373")))
        self.assertEqual(self.gate.refuse(headers(**ok, Origin="http://evil.com")), "otherSite")
        self.assertEqual(self.gate.refuse(headers(**ok, Sec_Fetch_Site="cross-site")), "otherSite")
        self.assertIsNone(self.gate.refuse(headers(**ok, Sec_Fetch_Site="cross-site"), launch=True))

    def testLaunchTokenOnce(self):
        token = self.gate.launchToken
        self.assertIsNone(self.gate.useLaunchToken("wrong"))
        cookie = self.gate.useLaunchToken(token)
        self.assertTrue(cookie)
        self.assertIsNone(self.gate.useLaunchToken(token))  # spent
        h = headers(Cookie=f"other=1; {self.gate.cookieName}={cookie}")
        self.assertEqual(self.gate.session(h), cookie)
        self.assertIsNone(self.gate.session(headers(Cookie=f"{self.gate.cookieName}=guess")))

    def testCsrf(self):
        cookie = self.gate.useLaunchToken(self.gate.launchToken)
        csrf = self.gate.sessions[cookie]
        self.assertTrue(self.gate.csrfOk(cookie, headers(X_Brain_CSRF=csrf)))
        self.assertFalse(self.gate.csrfOk(cookie, headers(X_Brain_CSRF="x")))
        self.assertFalse(self.gate.csrfOk(cookie, headers()))

    def testIdle(self):
        self.assertFalse(self.gate.idle())
        self.now[0] = security.IDLE_SECONDS + 1
        self.assertTrue(self.gate.idle())
        self.gate.touch()
        self.assertFalse(self.gate.idle())

    def testProof(self):
        self.assertNotEqual(security.proof("a", "n" * 20), security.proof("b", "n" * 20))
        self.assertEqual(security.proof("a", "n" * 20), security.proof("a", "n" * 20))


class TestStore(Brain):
    def testHiddenPaths(self):
        self.write("private/secret.md", "x")
        self.write("projects/p/private/s.md", "x")
        self.write("trash/old.md", "x")
        self.write("inbox/.raw/r.md", "x")
        self.write("knowledge/ok.md", "fine")
        rels = [r for r, _ in self.store.notes()]
        self.assertIn("knowledge/ok.md", rels)
        self.assertFalse([r for r in rels if "private" in r or "trash" in r or ".raw" in r or r.startswith(".")])
        for bad in ("private/secret.md", "projects/p/private/s.md", "../x.md", "C:/x.md", ".brain/brain.py",
                    "knowledge/../private/secret.md", "AGENTS", ""):
            with self.assertRaises(NotAllowed, msg=bad):
                self.store.read(bad)
        self.assertEqual(self.store.read("knowledge/ok.md"), "fine")


class TestTasks(Brain):
    def testListAddToggle(self):
        self.write("plans/2026-12-10.md", "# 2026-12-10\n\n## Plan\n- [ ] old open\n- [x] old done\n")
        self.write("plans/2026-11-01.md", "## Plan\n- [ ] too old\n")
        d = tasks.data(self.store, {})
        self.assertEqual(d["days"][0]["day"], "2026-12-16")
        self.assertEqual([i["text"] for day in d["days"] for i in day["items"]], ["old open"])
        d = tasks.add(self.store, {"text": "  new   task "})
        today = self.brain / "plans" / "2026-12-16.md"
        text = today.read_text(encoding="utf-8")
        self.assertIn("## Plan\n- [ ] new task\n", text)
        self.assertEqual(text.count("- [ ]"), 1)  # the template's empty item was replaced
        tasks.add(self.store, {"text": "second"})
        text = today.read_text(encoding="utf-8")
        self.assertLess(text.index("new task"), text.index("second"))
        self.assertLess(text.index("second"), text.index("## Notes"))
        item = next(i for i in tasks.data(self.store, {})["days"][0]["items"] if i["text"] == "second")
        tasks.setDone(self.store, {"day": "2026-12-16", "line": item["line"], "text": "second", "done": True})
        self.assertIn("- [x] second", today.read_text(encoding="utf-8"))
        tasks.setDone(self.store, {"day": "2026-12-16", "line": item["line"], "text": "second", "done": False})
        self.assertIn("- [ ] second", today.read_text(encoding="utf-8"))

    def testRefusals(self):
        for body in ({"text": ""}, {"text": "x" * 501}, {"text": 5}, {}):
            with self.assertRaises(PanelError):
                tasks.add(self.store, body)
        self.write("plans/2026-12-16.md", "## Plan\n- [ ] a\n")
        with self.assertRaises(PanelError) as e:
            tasks.setDone(self.store, {"day": "2026-12-16", "line": 1, "text": "changed", "done": True})
        self.assertEqual(e.exception.code, "changedMeanwhile")
        for body in ({"day": "../x", "line": 1, "text": "a", "done": True},
                     {"day": "2026-12-16", "line": "1", "text": "a", "done": True},
                     {"day": "2026-12-01", "line": 0, "text": "a", "done": True}):
            with self.assertRaises(PanelError):
                tasks.setDone(self.store, body)

    def testCrlfKept(self):
        self.write("plans/2026-12-16.md", "## Plan\r\n- [ ] a\r\n")
        tasks.setDone(self.store, {"day": "2026-12-16", "line": 1, "text": "a", "done": True})
        self.assertEqual((self.brain / "plans/2026-12-16.md").read_bytes(), b"## Plan\r\n- [x] a\r\n")

    def testParallelAdds(self):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda n: tasks.add(self.store, {"text": f"task {n}"}), range(16)))
        text = (self.brain / "plans" / "2026-12-16.md").read_text(encoding="utf-8")
        self.assertEqual(sorted(l for l in text.splitlines() if l.startswith("- [ ] task")),
                         sorted(f"- [ ] task {n}" for n in range(16)))


class TestReadPanels(Brain):
    def testReview(self):
        self.write("inbox/link.md", "---\ncaptured: 2026-12-01\n---\n# A link\n")
        self.write("inbox/.raw/x.md", "raw")
        self.write("memory/threads.md", "# Open Threads\n\n### web\nStatus: going (2026-11-01)\nNext step: code\n\n"
                   "### fresh\nStatus: ok (2026-12-15)\n\n## Closed\n### done one\n")
        self.write("knowledge/due.md", "---\nreviewAt: 2026-12-10\n---\n# Due note\n")
        self.write("knowledge/later.md", "---\nreviewAt: 2027-01-10\n---\n")
        self.write("private/due.md", "---\nreviewAt: 2026-12-10\n---\n")
        p = self.write("projects/old/README.md", "---\nstatus: active\n---\n# Old\n")
        import os
        os.utime(p, (0, datetime(2026, 11, 1).timestamp()))
        d = review.data(self.store, {})
        self.assertEqual([(i["title"], i["captured"]) for i in d["inbox"]], [("A link", "2026-12-01")])
        self.assertEqual([(t["topic"], t["stale"], t["next"]) for t in d["threads"]],
                         [("web", True, "code"), ("fresh", False, "")])
        self.assertEqual([n["path"] for n in d["due"]], ["knowledge/due.md"])
        self.assertEqual([p["title"] for p in d["stale"]], ["Old"])

    def testSearch(self):
        self.write("knowledge/python.md", "# Python\nLists and Dicts in Python.\n")
        self.write("private/python.md", "python secret")
        d = search.data(self.store, {"q": "python dicts"})
        self.assertEqual([r["path"] for r in d["results"]], ["knowledge/python.md"])
        self.assertEqual(search.data(self.store, {"q": "p"})["results"], [])
        self.assertIn("Lists", search.data(self.store, {"path": "knowledge/python.md"})["text"])
        with self.assertRaises(PanelError):
            search.data(self.store, {"path": "private/python.md"})

    def testSessions(self):
        self.write("lastSessions/2026-12-15-0900-claude-abcd1234.md",
                   "## 2026-12-15 09:00 · web work · abcd1234\n- Done: panels\n")
        self.write("diary/2026-12-14.md", "# 2026-12-14\n\n## Sessions\n### 10:00 · old · 11112222\n- Done: x\n")
        d = sessions.data(self.store, {})
        self.assertEqual([(c["topic"], c["agent"]) for c in d["live"]], [("web work", "claude")])
        self.assertIn("panels", d["live"][0]["text"])
        self.assertEqual([e["heading"] for e in d["diary"]], ["10:00 · old · 11112222"])

    def testOverviewMemoryFilesUsage(self):
        d = overview.data(self.store, {})
        self.assertEqual(d["brain"], "brain")
        self.assertIn("needYou", d["doctor"])
        m = memory.data(self.store, {})
        self.assertEqual([f["key"] for f in m["files"]], ["profile", "soul", "rules", "threads", "journal"])
        self.write("knowledge/a.md", "[[missingNote]]\n")
        f = files.data(self.store, {})
        self.assertIn("knowledge", [x["folder"] for x in f["folders"]])
        self.assertTrue(any("missingNote" in m for m in f["brokenLinks"]))
        u = usage.data(self.store, {"days": "7"})
        self.assertGreater(u["sessionStart"]["chars"], 0)
        self.assertNotIn("logDir", u["real"])

    def testRegistry(self):
        self.assertEqual(list(PANELS), ["overview", "tasks", "review", "search", "sessions", "usage", "files", "memory"])
        for m in PANELS.values():
            self.assertTrue(callable(m.data))
            self.assertIsInstance(m.ACTIONS, dict)
        i18n = json.loads((Path(control.__file__).parent / "static" / "i18n.json").read_text(encoding="utf-8"))
        self.assertEqual(set(i18n["tr"]), set(i18n["en"]))
        for name in PANELS:
            self.assertIn(f"panel.{name}", i18n["tr"])


class TestServer(Brain):
    """A real server on a free port, in a thread."""

    def setUp(self):
        super().setUp()
        self.server = WebServer(0, self.store, readOnly=False, version="0.0.0")
        self.port = self.server.port
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def call(self, method, path, body=None, **extra):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": f"127.0.0.1:{self.port}", **extra}
        data = None
        if method == "POST":
            data = json.dumps(body or {}).encode()
            h.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        out = r.status, dict(r.getheaders()), r.read()
        conn.close()
        return out

    def login(self):
        status, h, _ = self.call("GET", "/?token=" + self.server.gate.launchToken)
        self.assertEqual(status, 303)
        cookie = h["Set-Cookie"].split(";")[0]
        status, _, body = self.call("GET", "/api/status", Cookie=cookie)
        return cookie, json.loads(body)["csrf"]

    def testLockedWithoutSession(self):
        status, h, _ = self.call("GET", "/")
        self.assertEqual(status, 401)
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])
        self.assertEqual(self.call("GET", "/api/tasks")[0], 401)
        self.assertEqual(self.call("GET", "/?token=wrong")[0], 401)
        self.assertEqual(self.call("GET", "/api/tasks", Host="evil.com")[0], 403)

    def testFlow(self):
        cookie, csrf = self.login()
        self.assertEqual(self.call("GET", "/?token=" + "x")[0], 401)  # launch token spent
        status, _, body = self.call("GET", "/", Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn(b"LyeusV", body)
        self.assertNotIn(b"reference", body.lower())
        for name in PANELS:
            if name == "usage":
                continue  # reads ~/.claude logs; tested in-process with fixed data
            status, _, body = self.call("GET", f"/api/{name}", Cookie=cookie)
            self.assertEqual(status, 200, (name, body))
        origin = f"http://127.0.0.1:{self.port}"
        ok = {"Cookie": cookie, "Origin": origin, "X-Brain-CSRF": csrf}
        status, _, body = self.call("POST", "/api/tasks/add", {"text": "from web"}, **ok)
        self.assertEqual(status, 200, body)
        self.assertIn("from web", (self.brain / "plans" / "2026-12-16.md").read_text(encoding="utf-8"))
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, **{**ok, "X-Brain-CSRF": "bad"})[0], 403)
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, Cookie=cookie, X_Brain_CSRF=csrf)[0], 403)
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, **{**ok, "Origin": "http://evil.com"})[0], 403)
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, **{**ok, "Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.call("POST", "/api/review/nothing", {}, **ok)[0], 404)
        self.assertEqual(self.call("GET", "/api/search?path=private/x.md", Cookie=cookie)[0], 403)
        self.server.readOnly = True
        status, _, body = self.call("POST", "/api/tasks/add", {"text": "x"}, **ok)
        self.assertEqual((status, json.loads(body)["error"]), (403, "readOnly"))

    def testCliProofLaunchStop(self):
        running = {"port": self.port, "token": self.server.gate.token}
        self.assertEqual(control.state(running), "running")
        self.assertEqual(control.state({"port": self.port, "token": "other"}), "dead")
        url = control.launchUrl(running)
        self.assertIn("?token=", url)
        status, _, _ = self.call("POST", "/api/stop", Authorization="Bearer wrong")
        self.assertEqual(status, 401)
        status, _, _ = self.call("POST", "/api/stop", Authorization="Bearer " + self.server.gate.token)
        self.assertEqual(status, 200)
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())


class TestControlFiles(unittest.TestCase):
    def testLaunchFileAndRunning(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "web" / "k"
            uri = control.writeLaunchFile(folder, "http://127.0.0.1:7373/?token=a&b=<c>")
            files = list(folder.glob("open-*.html"))
            self.assertEqual(len(files), 1)
            self.assertTrue(uri.startswith("file:"))
            self.assertIn("&amp;b=&lt;c&gt;", files[0].read_text(encoding="utf-8"))
            control.writeLaunchFile(folder, "http://127.0.0.1:7373/?token=b")
            self.assertEqual(len(list(folder.glob("open-*.html"))), 1)  # older one removed
            control.clearLaunchFiles(folder)
            control.removeEmpty(folder)
            self.assertFalse((Path(tmp) / "web").exists())
            self.assertIsNone(control.readRunning(folder))


class TestCli(Brain):
    def testStatusStopWhenNotRunning(self):
        r = run("web", "--status", "--brain", str(self.brain))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "not running"))
        r = run("web", "--stop", "--brain", str(self.brain))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "not running"))
        r = run("web", "--port", "80", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
