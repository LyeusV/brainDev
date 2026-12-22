"""brain web: security gate, panels on a test brain, task writes, a real server over HTTP."""

import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.message import Message
from pathlib import Path

from tests.helpers import DATA, RUNTIME, run

ROOT = RUNTIME.parent

from core import settings  # noqa: E402
from web import access, control, security  # noqa: E402
from web.panels import PANELS, files, graph, memory, notes, overview, review, search, sessions, tasks, usage  # noqa: E402
from web.panels import settings as settingsPanel  # noqa: E402
from web.panels.base import PanelError  # noqa: E402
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
    def testEmptyFoldersShow(self):
        (self.brain / "projects" / "empty" / "deep").mkdir(parents=True)
        (self.brain / ".obsidian").mkdir()
        (self.brain / "trash" / "x").mkdir(parents=True)
        (self.brain / "inbox" / ".raw").mkdir(parents=True, exist_ok=True)
        folders = notes.tree(self.store)["folders"]
        for f in ("notes", "plans", "tasks", "projects", "projects/empty", "projects/empty/deep", "private"):
            self.assertIn(f, folders)
        self.assertFalse([f for f in folders if f.startswith(".") or "trash" in f or ".raw" in f])
        self.assertNotIn("private", notes.tree(Store(self.brain, showPrivate=False))["folders"])

    def testListTitleAndPreview(self):
        self.write("notes/note-aaaaaaa1.md", "---\ntype: idea\n---\n# Tea plan\n\nBuy **green** tea.\n## Later\nmore\n")
        self.write("notes/note-aaaaaaa2.md", "---\ntitle: \"From front\"\n---\n# Other\ntext\n")
        self.write("notes/note-aaaaaaa3.md", "just text\n" + "x" * 5000)
        self.write("notes/tryMobile.md", "# try Mobile\nok\n")  # a name that says something is the title
        self.write("plans/plan-2026-12-16.md", "# 2026-12-16\n\n## Plan\n- [ ] a\n")
        self.write("memory/threads.md", "# Open Threads\n\ntext\n")
        got = {n["path"]: (n["title"], n["preview"]) for n in notes.tree(self.store)["notes"]}
        self.assertEqual(got["notes/note-aaaaaaa1.md"], ("Tea plan", "Buy green tea. Later more"))
        self.assertEqual(got["notes/note-aaaaaaa2.md"][0], "From front")
        self.assertEqual(got["notes/note-aaaaaaa3.md"][0], "note-aaaaaaa3")  # the first line is content, no title
        self.assertEqual(len(got["notes/note-aaaaaaa3.md"][1]), notes.PREVIEW)
        self.assertEqual(got["notes/tryMobile.md"], ("tryMobile", "ok"))
        self.assertEqual(got["plans/plan-2026-12-16.md"], ("plan-2026-12-16", "Plan a"))
        self.assertEqual(got["memory/threads.md"], ("threads", "Open Threads text"))

    def testSameTitleOnEveryScreen(self):
        from web.panels import files, graph  # noqa: PLC0415
        rel = "notes/note-aaaaaaa1.md"
        self.write(rel, "# Tea plan\n\nzebra\n")
        self.assertEqual(notes.data(self.store, {"path": rel})["title"], "Tea plan")
        self.assertEqual(next(n["name"] for n in graph.data(self.store, {})["nodes"] if n["id"] == rel), "Tea plan")
        self.assertEqual(next(e["title"] for e in files.data(self.store, {"path": "notes"})["entries"] if e["path"] == rel), "Tea plan")
        self.assertEqual([r["title"] for r in search.data(self.store, {"q": "zebra"})["results"]], ["Tea plan"])

    def testCreateWithoutTitle(self):
        got = notes.create(self.store, {"text": "buy tea\r\nand cups\n"})  # no folder: notes/
        self.assertRegex(got["path"], r"^notes/note-[a-z0-9]{8}\.md$")
        self.assertEqual((self.brain / got["path"]).read_bytes(), b"buy tea\nand cups\n")  # no heading added
        self.assertRegex(notes.create(self.store, {"folder": "tasks"})["path"], r"^tasks/task-[a-z0-9]{8}\.md$")

    def testCreateWithTitle(self):
        got = notes.create(self.store, {"folder": "notes", "title": "  Tea   plan ", "text": "green"})
        self.assertRegex(got["path"], r"^notes/note-[a-z0-9]{8}\.md$")
        self.assertEqual(got["text"], "# Tea plan\n\ngreen\n")
        again = notes.create(self.store, {"folder": "notes", "title": "Tea plan"})
        self.assertEqual(again["text"], "# Tea plan\n")
        self.assertNotEqual(again["path"], got["path"])

    def testCreatePrivate(self):
        for folder in ("private", "projects/web/private"):
            (self.brain / folder).mkdir(parents=True, exist_ok=True)
            got = notes.create(self.store, {"folder": folder, "title": "secret"})
            self.assertRegex(got["path"], rf"^{folder}/private-[a-z0-9]{{8}}\.md$")
            self.assertTrue(got["private"])

    def testListTitleFallback(self):
        self.write("notes/note-aaaaaaaa.md", "- [ ] call the bank\nmore words\n")
        self.write("notes/note-bbbbbbbb.md", "first line\n# Real title\nrest\n")
        self.write("notes/note-cccccccc.md", "")
        got = {n["path"]: n for n in notes.tree(self.store)["notes"]}
        a, b, c = (got[f"notes/note-{x * 8}.md"] for x in "abc")
        self.assertEqual((a["title"], a["preview"]), ("note-aaaaaaaa", "call the bank more words"))
        self.assertEqual((b["title"], b["preview"]), ("Real title", "first line rest"))
        self.assertEqual(c["title"], "note-cccccccc")  # empty: the file name

    def testHiddenPaths(self):
        self.write("private/secret.md", "x")
        self.write("projects/p/private/s.md", "x")
        self.write("trash/old.md", "x")
        self.write("inbox/.raw/r.md", "x")
        self.write("knowledge/ok.md", "fine")
        rels = [r for r, _ in self.store.notes()]
        self.assertIn("knowledge/ok.md", rels)
        self.assertIn("private/secret.md", rels)  # the web is the user's view: private/ is shown (agents never read it)
        self.assertFalse([r for r in rels if "trash" in r or ".raw" in r or r.startswith(".")])
        self.assertEqual(self.store.read("projects/p/private/s.md"), "x")
        for bad in ("../x.md", "C:/x.md", ".brain/brain.py", "trash/old.md", "inbox/.raw/r.md", "AGENTS", ""):
            with self.assertRaises(NotAllowed, msg=bad):
                self.store.read(bad)
        self.assertEqual(self.store.read("knowledge/ok.md"), "fine")
        hidden = Store(self.brain, showPrivate=False)
        self.assertFalse([r for r, _ in hidden.notes() if "private" in r])
        for bad in ("private/secret.md", "projects/p/private/s.md", "knowledge/../private/secret.md"):
            with self.assertRaises(NotAllowed, msg=bad):
                hidden.read(bad)


class TestTasks(Brain):
    def testListAddToggle(self):
        self.write("plans/plan-2026-12-10.md", "# 2026-12-10\n\n## Plan\n- [ ] old open\n- [x] old done\n")
        self.write("plans/plan-2026-11-01.md", "## Plan\n- [ ] too old\n")
        d = tasks.data(self.store, {})
        self.assertEqual(d["days"][0]["day"], "2026-12-16")
        self.assertEqual([i["text"] for day in d["days"] for i in day["items"]], ["old open", "old done"])
        self.assertEqual((d["days"][1]["open"], d["openCount"]), (1, 1))
        tasks.add(self.store, {"text": "later", "day": "2026-12-20"})
        tasks.add(self.store, {"text": "tomorrow", "day": "2026-12-17"})
        d = tasks.data(self.store, {})
        self.assertEqual([x["day"] for x in d["days"]], ["2026-12-16", "2026-12-17", "2026-12-20", "2026-12-10"])
        self.assertTrue(d["days"][1]["later"])
        self.assertIn("- [ ] later", (self.brain / "plans/plan-2026-12-20.md").read_text(encoding="utf-8"))
        tasks.add(self.store, {"text": "big one", "day": "2026-12-18", "doneWhen": "shipped"})
        self.assertEqual([(x["title"], x["due"]) for x in tasks.data(self.store, {})["board"]["tasks"]], [("big one", "2026-12-18")])
        for p in ("plans/plan-2026-12-20.md", "plans/plan-2026-12-17.md"):
            (self.brain / p).unlink()
        d = tasks.add(self.store, {"text": "  new   task "})
        today = self.brain / "plans" / "plan-2026-12-16.md"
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
        for body in ({"text": ""}, {"text": "x" * 501}, {"text": 5}, {}, {"text": "a", "day": "../x"}, {"text": "a", "day": "2026-13-01"}):
            with self.assertRaises(PanelError):
                tasks.add(self.store, body)
        self.write("plans/plan-2026-12-16.md", "## Plan\n- [ ] a\n")
        with self.assertRaises(PanelError) as e:
            tasks.setDone(self.store, {"day": "2026-12-16", "line": 1, "text": "changed", "done": True})
        self.assertEqual(e.exception.code, "changedMeanwhile")
        for body in ({"day": "../x", "line": 1, "text": "a", "done": True},
                     {"day": "2026-12-16", "line": "1", "text": "a", "done": True},
                     {"day": "2026-12-01", "line": 0, "text": "a", "done": True}):
            with self.assertRaises(PanelError):
                tasks.setDone(self.store, body)

    def itemAt(self, day, text):
        d = next(x for x in tasks.data(self.store, {})["days"] if x["day"] == day)
        return next(i for i in d["items"] if i["text"] == text)

    def testEditMoveDeleteRestoreItem(self):
        self.write("plans/plan-2026-12-16.md", "# 2026-12-16\n\n## Plan\n- [ ] a\n- [ ] b\n- [x] c\n\n## Notes\nkeep\n")
        plan = self.brain / "plans/plan-2026-12-16.md"
        i = self.itemAt("2026-12-16", "a")
        tasks.editItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "a", "newText": "  a  better "})
        self.assertIn("- [ ] a better\n", plan.read_text(encoding="utf-8"))
        with self.assertRaises(PanelError) as e:  # the page's old text: refused, nothing written
            tasks.editItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "a", "newText": "x"})
        self.assertEqual(e.exception.code, "changedMeanwhile")
        i = self.itemAt("2026-12-16", "c")
        tasks.editItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "c", "newDay": "2026-12-18"})
        self.assertNotIn("- [x] c", plan.read_text(encoding="utf-8"))
        self.assertIn("- [x] c", (self.brain / "plans/plan-2026-12-18.md").read_text(encoding="utf-8"))  # done mark kept
        i = self.itemAt("2026-12-16", "b")
        tasks.editItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "b", "done": True})
        self.assertIn("- [x] b", plan.read_text(encoding="utf-8"))
        before = plan.read_bytes()
        out = tasks.deleteItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "b"})
        self.assertEqual(out["removed"]["raw"], "- [x] b")
        self.assertNotIn("b", [x["text"] for x in out["days"][0]["items"]])
        tasks.restoreItem(self.store, out["removed"])
        self.assertEqual(plan.read_bytes(), before)  # back on its own line
        self.assertIn("keep", plan.read_text(encoding="utf-8"))
        for bad in ({"day": "2026-12-16", "line": 3, "raw": "not an item"},
                    {"day": "2026-12-16", "line": 3, "raw": "- [ ] a\n- [ ] injected"},
                    {"day": "../x", "line": 3, "raw": "- [ ] a"}):
            with self.assertRaises(PanelError):
                tasks.restoreItem(self.store, bad)
        tasks.restoreItem(self.store, {"day": "2026-12-20", "line": 99, "raw": "- [ ] new day"})  # no file: made
        self.assertIn("- [ ] new day", (self.brain / "plans/plan-2026-12-20.md").read_text(encoding="utf-8"))

    def testBoardEditAndTrash(self):
        (self.brain / "projects" / "web").mkdir(parents=True)
        tasks.addTask(self.store, {"title": "Ship it", "due": "2026-12-20"})
        t = tasks.data(self.store, {})["board"]["tasks"][0]
        self.assertIn("web", tasks.data(self.store, {})["board"]["projects"])
        d = tasks.editTask(self.store, {"path": t["path"], "hash": t["hash"], "title": "Ship it now", "due": "2026-12-22",
                                        "status": "active", "doneWhen": "tests pass"})
        t2 = d["board"]["tasks"][0]
        self.assertEqual((t2["title"], t2["due"], t2["status"], t2["doneWhen"]), ("Ship it now", "2026-12-22", "active", "tests pass"))
        with self.assertRaises(PanelError) as e:
            tasks.editTask(self.store, {"path": t["path"], "hash": t["hash"], "title": "x"})  # old version
        self.assertEqual(e.exception.code, "changedMeanwhile")
        with self.assertRaises(PanelError) as e:
            tasks.editTask(self.store, {"path": t2["path"], "hash": t2["hash"], "status": "done"})
        self.assertEqual(e.exception.code, "needProof")
        d = tasks.editTask(self.store, {"path": t2["path"], "hash": t2["hash"], "project": "web"})
        t3 = d["board"]["tasks"][0]
        name = Path(t["path"]).name
        self.assertRegex(name, r"^task-[a-z0-9]{8}\.md$")
        self.assertEqual((t3["path"], t3["project"]), (f"projects/web/{name}", "web"))
        self.assertFalse((self.brain / "tasks" / name).exists())
        self.assertFalse((self.brain / "trash").exists())  # a move is a rename, not a delete
        self.assertIn("Project: [[web]]", (self.brain / t3["path"]).read_text(encoding="utf-8"))
        with self.assertRaises(PanelError):
            tasks.editTask(self.store, {"path": t3["path"], "hash": t3["hash"], "project": "nope"})
        d = tasks.editTask(self.store, {"path": t3["path"], "hash": t3["hash"], "status": "done", "proof": "CI green"})
        t4 = next(x for x in d["board"]["tasks"] if x["path"] == t3["path"])
        self.assertEqual(t4["status"], "done")
        self.assertIn("CI green", (self.brain / t4["path"]).read_text(encoding="utf-8"))
        with self.assertRaises(PanelError):
            tasks.trashTask(self.store, {"path": t4["path"], "hash": "old"})
        d = tasks.trashTask(self.store, {"path": t4["path"], "hash": t4["hash"]})
        self.assertEqual(d["board"]["tasks"], [])
        self.assertTrue(list((self.brain / "trash").rglob(name)))

    def testWebWritesAreUndoable(self):
        from undo import journal  # noqa: PLC0415
        old = journal.WRITER
        journal.WRITER = "web"
        try:
            self.write("plans/plan-2026-12-16.md", "## Plan\n- [ ] a\n")
            tasks.add(self.store, {"text": "b"})
            s = journal.find(self.brain, f"{datetime.now():%Y%m%d}")
            self.assertEqual((s["agent"], list(s["files"])), ("web", ["plans/plan-2026-12-16.md"]))
            journal.apply(self.brain, s, journal.plan(self.brain, s))
            self.assertEqual((self.brain / "plans/plan-2026-12-16.md").read_text(encoding="utf-8"), "## Plan\n- [ ] a\n")
        finally:
            journal.WRITER = old

    def testCrlfKept(self):
        self.write("plans/plan-2026-12-16.md", "## Plan\r\n- [ ] a\r\n")
        tasks.setDone(self.store, {"day": "2026-12-16", "line": 1, "text": "a", "done": True})
        self.assertEqual((self.brain / "plans/plan-2026-12-16.md").read_bytes(), b"## Plan\r\n- [x] a\r\n")

    def testParallelAdds(self):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda n: tasks.add(self.store, {"text": f"task {n}"}), range(16)))
        text = (self.brain / "plans" / "plan-2026-12-16.md").read_text(encoding="utf-8")
        self.assertEqual(sorted(l for l in text.splitlines() if l.startswith("- [ ] task")),
                         sorted(f"- [ ] task {n}" for n in range(16)))


class TestTrashPanel(Brain):
    def testRestoreAndDeleteForever(self):
        from web.panels import trash as trashPanel  # noqa: PLC0415
        self.write("notes/a.md", "A")
        self.write("notes/b.md", "B")
        self.write("private/p.md", "P")
        for rel in ("notes/a.md", "notes/b.md", "private/p.md"):
            self.store.trash(rel, "notes")
        self.write("notes/a.md", "A2")  # same path, same minute: a second trash folder, nothing overwritten
        self.store.trash("notes/a.md", "notes")
        d = trashPanel.data(self.store, {})
        self.assertEqual(sorted(e["path"] for e in d["items"]), ["notes/a.md", "notes/a.md", "notes/b.md", "private/p.md"])
        hidden = trashPanel.data(Store(self.brain, clock=lambda: NOW, showPrivate=False), {})
        self.assertNotIn("private/p.md", [e["path"] for e in hidden["items"]])
        with self.assertRaises(PanelError):
            trashPanel.restore(Store(self.brain, showPrivate=False),
                               {"id": next(e["id"] for e in d["items"] if e["path"] == "private/p.md")})
        b = next(e for e in d["items"] if e["path"] == "notes/b.md")
        out = trashPanel.restore(self.store, {"id": b["id"]})
        self.assertEqual((out["restored"], (self.brain / "notes/b.md").read_text(encoding="utf-8")), ("notes/b.md", "B"))
        firstA = next(e for e in out["items"] if e["path"] == "notes/a.md")
        trashPanel.restore(self.store, {"id": firstA["id"]})
        other = next(e for e in trashPanel.data(self.store, {})["items"] if e["path"] == "notes/a.md")
        with self.assertRaises(PanelError) as e:  # a file is there: never overwritten
            trashPanel.restore(self.store, {"id": other["id"]})
        self.assertEqual(e.exception.code, "exists")
        for bad in ("../notes/b.md", "x", "2026/../../AGENTS.md", other["id"] + "/../../..", ""):
            with self.assertRaises(PanelError, msg=bad):
                trashPanel.deleteForever(self.store, {"id": bad, "confirm": True})
        with self.assertRaises(PanelError) as e:
            trashPanel.deleteForever(self.store, {"id": other["id"]})
        self.assertEqual(e.exception.code, "needConfirm")
        trashPanel.deleteForever(self.store, {"id": other["id"], "confirm": True})
        self.assertEqual([e["path"] for e in trashPanel.data(self.store, {})["items"]], ["private/p.md"])
        with self.assertRaises(PanelError) as e:
            trashPanel.emptyAll(self.store, {"confirm": True, "count": 5})
        self.assertEqual(e.exception.code, "changedMeanwhile")
        self.assertEqual(trashPanel.emptyAll(self.store, {"confirm": True, "count": 1})["count"], 0)
        self.assertFalse((self.brain / "trash").exists())
        self.assertTrue((self.brain / "AGENTS.md").is_file())
        self.assertEqual(sorted(p.name for p in (self.brain / "notes").iterdir()), [".gitkeep", "a.md", "b.md"])

    def testNotesTrashRefusals(self):
        with self.assertRaises(PanelError) as e:
            notes.trashNote(self.store, {"path": "memory/profile.md"})
        self.assertEqual(e.exception.code, "cannotTrash")
        with self.assertRaises(PanelError) as e:
            notes.trashNote(self.store, {"path": "notes/none.md"})
        self.assertEqual(e.exception.code, "notFound")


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
        self.assertEqual([(i["title"], i["captured"]) for i in d["inbox"]], [("link", "2026-12-01")])
        self.assertEqual([(t["topic"], t["stale"], t["next"]) for t in d["threads"]],
                         [("web", True, "code"), ("fresh", False, "")])
        self.assertEqual([n["path"] for n in d["due"]], ["knowledge/due.md", "private/due.md"])
        self.assertEqual([p["title"] for p in d["stale"]], ["README"])

    def testSearch(self):
        self.write("knowledge/python.md", "# Python\nLists and Dicts in Python.\n")
        self.write("private/python.md", "python zebrasecret")
        self.write("trash/python.md", "python dicts old")
        d = search.data(self.store, {"q": "python dicts"})
        self.assertEqual([r["path"] for r in d["results"]], ["knowledge/python.md"])
        self.assertEqual([r["path"] for r in search.data(self.store, {"q": "python zebrasecret"})["results"]],
                         ["private/python.md"])
        self.assertEqual(search.data(self.store, {"q": "p"})["results"], [])
        self.assertIn("Lists", search.data(self.store, {"path": "knowledge/python.md"})["text"])
        with self.assertRaises(PanelError):
            search.data(self.store, {"path": "trash/python.md"})

    def testSessions(self):
        self.write("lastSessions/session-2026-12-15-0900-claude-abcd1234.md",
                   "## 2026-12-15 09:00 · web work · abcd1234\n- Done: panels\n")
        self.write("diary/diary-2026-12-14.md", "# 2026-12-14\n\n## Sessions\n### 10:00 · old · 11112222\n- Done: x\n")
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

    def testSettingsPanel(self):
        d = settingsPanel.data(self.store, {})
        self.assertEqual((d["title"], d["titleSet"]), ("Brain", False))
        d = settingsPanel.setTitle(self.store, {"title": "  My   Brain "})
        self.assertEqual((d["title"], d["titleSet"]), ("My Brain", True))
        self.assertEqual(json.loads((self.brain / "settings.json").read_text(encoding="utf-8")), {"title": "My Brain"})
        for bad in ({"title": "x" * 61}, {"title": 5}):
            with self.assertRaises(PanelError) as e:
                settingsPanel.setTitle(self.store, bad)
            self.assertEqual(e.exception.code, "badTitle")
        self.assertEqual(settingsPanel.setTitle(self.store, {"title": ""})["title"], "Brain")

    def testGraph(self):
        self.write("knowledge/a.md", "[[b]] [[Plans/Road|road]] [[a#h]] [[later]] [[pic.png]] `[[inCode]]`\n"
                   "[c](../projects/c.md) [web](https://x.y/z.md)\n")
        self.write("knowledge/b.md", "back to [[a]]\n")
        self.write("plans/road.md", "# Road\n")
        self.write("projects/c.md", "[[private/s]]\n")
        self.write("private/s.md", "secret\n")
        d = graph.data(self.store, {})
        nodes = {n["id"]: n for n in d["nodes"]}
        edges = {(e["source"], e["target"]) for e in d["edges"]}
        self.assertEqual(edges, {("knowledge/a.md", "knowledge/b.md"), ("knowledge/a.md", "plans/road.md"),
                                 ("?later", "knowledge/a.md"), ("knowledge/a.md", "projects/c.md"),
                                 ("private/s.md", "projects/c.md")})  # a<->b once, no self link, no code/web/png
        self.assertEqual(nodes["knowledge/a.md"]["links"], 4)
        self.assertTrue(nodes["?later"]["ghost"])
        self.assertEqual((nodes["private/s.md"]["private"], nodes["plans/road.md"]["folder"]), (True, "plans"))
        hidden = graph.data(Store(self.brain, clock=lambda: NOW, showPrivate=False), {})
        self.assertNotIn("private/s.md", {n["id"] for n in hidden["nodes"]})

    def testRegistry(self):
        self.assertEqual(list(PANELS), ["overview", "tasks", "notes", "capture", "review", "search", "sessions", "sync", "usage",
                                       "files", "memory", "graph", "trash", "settings"])
        for m in PANELS.values():
            self.assertTrue(callable(m.data))
            self.assertIsInstance(m.ACTIONS, dict)
        source = ROOT / "web" / "src" / "lib" / "i18n.ts"
        if not source.is_file():
            self.skipTest("no frontend source (a deployed copy)")
        text = source.read_text(encoding="utf-8")
        blocks = {}
        for lang in ("en", "tr"):
            body = re.search(r"^const " + lang + r"\b[^{]*\{(.*?)^\};", text, re.S | re.M).group(1)
            blocks[lang] = set(re.findall(r'(?:^|[{,])\s*(?:"([\w.]+)"|(\w+)):\s', body, re.M))
            blocks[lang] = {a or b for a, b in blocks[lang]}
        self.assertEqual(blocks["tr"], blocks["en"])
        for name in PANELS:
            self.assertIn(f"panel.{name}", blocks["en"])
        web = Path(control.__file__).parent
        codes = set()
        for f in [web / "app.py", *(web / "panels").glob("*.py")]:
            codes |= set(re.findall(r'(?:PanelError|fail)\(\d+, "(\w+)"\)', f.read_text(encoding="utf-8")))
        self.assertTrue(codes)
        self.assertEqual({c for c in codes if f"error.{c}" not in blocks["en"]}, set())


class TestServer(Brain):
    """The real app (serve.py, standard library) in its own process, as `brain web --noBrowser` runs it."""

    def setUp(self):
        super().setUp()
        env = {**os.environ, "LOCALAPPDATA": DATA.name}
        self.proc = subprocess.Popen([sys.executable, "-I", str(RUNTIME / "web" / "serve.py"), "--brain", str(self.brain),
                                      "--noBrowser"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", env=env)
        self.launch = None
        for line in self.proc.stdout:
            if "?token=" in line:
                self.launch = line.strip()
                break
        self.assertTrue(self.launch, "no launch link printed")
        self.port = int(self.launch.split(":")[2].split("/")[0])
        self.running = control.readRunning(control.stateDir(self.brain.resolve()))

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(10)
        self.proc.stdout.close()
        super().tearDown()

    def call(self, method, path, body=None, **extra):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}", **{k.replace("_", "-"): v for k, v in extra.items()}}
        data = None
        if method == "POST":
            data = json.dumps(body or {}).encode()
            h.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        out = r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        conn.close()
        return out

    def login(self):
        status, h, _ = self.call("GET", "/?" + self.launch.split("?", 1)[1])
        self.assertEqual(status, 303)
        cookie = h["set-cookie"].split(";")[0]
        status, _, body = self.call("GET", "/api/status", Cookie=cookie)
        return cookie, json.loads(body)["csrf"]

    def testLockedWithoutSession(self):
        status, h, _ = self.call("GET", "/")
        self.assertEqual(status, 401)
        self.assertIn("default-src 'none'", h["content-security-policy"])
        self.assertEqual(self.call("GET", "/api/tasks")[0], 401)
        self.assertEqual(self.call("GET", "/?token=wrong")[0], 401)
        self.assertEqual(self.call("GET", "/api/tasks", Host="evil.com")[0], 403)
        self.assertEqual(self.call("GET", "/../runtime/brain.py")[0], 404)

    def testFlow(self):
        cookie, csrf = self.login()
        self.assertEqual(self.call("GET", "/?token=x")[0], 401)  # launch token spent
        status, _, body = self.call("GET", "/", Cookie=cookie)
        self.assertEqual(status, 200)
        self.assertIn(b"<title>Brain</title>", body)  # no title set: the default
        settings.setTitle(self.brain, "Ali's <b>Brain</b>")
        body = self.call("GET", "/", Cookie=cookie)[2]
        self.assertIn(b"<title>Ali&#x27;s &lt;b&gt;Brain&lt;/b&gt;</title>", body)
        manifest = json.loads(self.call("GET", "/manifest.webmanifest")[2])  # the browser asks without the cookie
        self.assertEqual((manifest["name"], manifest["short_name"]), ("Ali's <b>Brain</b>",) * 2)
        self.assertIn(b"<title>Ali&#x27;s &lt;b&gt;Brain&lt;/b&gt;</title>", self.call("GET", "/")[2])  # lock page
        self.assertEqual(json.loads(self.call("GET", "/api/status", Cookie=cookie)[2])["title"], "Ali's <b>Brain</b>")
        for name in PANELS:
            if name == "usage":
                continue  # reads ~/.claude logs; tested in-process with fixed data
            status, _, body = self.call("GET", f"/api/{name}", Cookie=cookie)
            self.assertEqual(status, 200, (name, body))
        origin = f"http://127.0.0.1:{self.port}"
        ok = {"Cookie": cookie, "Origin": origin, "X-Brain-CSRF": csrf}
        status, _, body = self.call("POST", "/api/tasks/add", {"text": "from web"}, **ok)
        self.assertEqual(status, 200, body)
        today = f"{datetime.now():%Y-%m-%d}"
        self.assertIn("from web", (self.brain / "plans" / f"plan-{today}.md").read_text(encoding="utf-8"))
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, **{**ok, "X-Brain-CSRF": "bad"})[0], 403)
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, Cookie=cookie, X_Brain_CSRF=csrf)[0], 403)
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, **{**ok, "Origin": "http://evil.com"})[0], 403)
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, **{**ok, "Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.call("POST", "/api/review/nothing", {}, **ok)[0], 404)
        status, _, body = self.call("POST", "/api/notes/create", {"folder": "private"}, **ok)
        self.assertEqual(status, 200, body)
        note = json.loads(body)
        status, _, body = self.call("POST", "/api/notes/save", {"path": note["path"], "text": "new", "hash": note["hash"]}, **ok)
        self.assertEqual(status, 200, body)
        status, _, body = self.call("POST", "/api/notes/save", {"path": note["path"], "text": "x", "hash": note["hash"]}, **ok)
        self.assertEqual((status, json.loads(body)["error"]), (409, "changedMeanwhile"))
        self.assertEqual((self.brain / note["path"]).read_text(encoding="utf-8"), "new")
        self.assertRegex(note["path"], r"^private/private-[a-z0-9]{8}\.md$")
        status, _, body = self.call("POST", "/api/notes/create", {"folder": "inbox", "title": "phone  test", "text": "hi"}, **ok)
        path = json.loads(body)["path"]
        self.assertEqual(status, 200, body)
        self.assertRegex(path, r"^inbox/note-[a-z0-9]{8}\.md$")
        self.assertEqual((self.brain / path).read_text(encoding="utf-8"), "# phone test\n\nhi\n")
        self.assertEqual(self.call("POST", "/api/notes/create", {"folder": "inbox", "title": "x" * 121}, **ok)[0], 400)
        self.assertEqual(self.call("POST", "/api/notes/create", {"folder": "../x", "title": "a"}, **ok)[0], 403)

    def testHttpDetails(self):
        """The stdlib server: keep-alive, HEAD, body limits, no Server/Date header, a bad request does not kill it."""
        cookie, csrf = self.login()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        base = {"Host": f"127.0.0.1:{self.port}", "Cookie": cookie}
        for _ in range(3):  # one connection, many requests
            conn.request("GET", "/api/status", headers=base)
            r = conn.getresponse()
            self.assertEqual(r.status, 200)
            self.assertEqual(json.loads(r.read())["csrf"], csrf)
            self.assertIsNone(r.getheader("Server"))
            self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
        conn.request("HEAD", "/", headers=base)
        r = conn.getresponse()
        self.assertEqual((r.status, r.read()), (200, b""))
        self.assertGreater(int(r.getheader("Content-Length")), 100)
        conn.close()
        post = {**base, "Origin": f"http://127.0.0.1:{self.port}", "X-Brain-CSRF": csrf, "Content-Type": "application/json"}
        too = b"{" + b" " * 1_200_000 + b"}"
        status, _, body = self.call("POST", "/api/ping", **{**post, "Content-Length": str(len(too))})
        self.assertEqual((status, json.loads(body)["error"]), (413, "bodyTooBig"))
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest("POST", "/api/ping", skip_host=True)
        for k, v in {**post, "Transfer-Encoding": "chunked"}.items():
            conn.putheader(k, v)
        conn.endheaders(b"2\r\n{}\r\n0\r\n\r\n")
        self.assertEqual(conn.getresponse().status, 411)
        conn.close()
        sock = __import__("socket").create_connection(("127.0.0.1", self.port), timeout=10)
        sock.sendall(b"NONSENSE\r\n\r\n")
        sock.recv(1000)
        sock.close()
        self.assertEqual(self.call("POST", "/api/ping", {}, **post)[0], 200)  # still serving

    def testCliProofLaunchStop(self):
        self.assertEqual(control.state(self.running), "running")
        self.assertEqual(control.state({"port": self.port, "token": "other"}), "dead")
        self.assertIn("?token=", control.launchUrl(self.running))
        self.assertEqual(self.call("POST", "/api/stop", Authorization="Bearer wrong")[0], 401)
        self.assertEqual(self.call("POST", "/api/stop", Authorization="Bearer " + self.running["token"])[0], 200)
        self.assertEqual(self.proc.wait(10), 0)


class FakeAccess:
    host = "brain.example.com"

    def identity(self, headers, cookies):
        return "me@example.com" if access.Access.token(headers, cookies) == "good" else None


def rsaKey(bits: int = 2048) -> tuple[int, int, int]:
    """A fresh RSA key (n, e, d) in pure Python, for signing test tokens (Miller-Rabin primes)."""
    import secrets as s  # noqa: PLC0415

    def prime(size):
        while True:
            p = s.randbits(size) | (1 << (size - 1)) | (1 << (size - 2)) | 1
            if all(p % q for q in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)) and all(
                    millerRabin(p, s.randbelow(p - 3) + 2) for _ in range(24)):
                return p

    def millerRabin(n, a):
        d, r = n - 1, 0
        while d % 2 == 0:
            d, r = d // 2, r + 1
        x = pow(a, d, n)
        if x in (1, n - 1):
            return True
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                return True
        return False
    e = 65537
    while True:
        p, q = prime(bits // 2), prime(bits // 2)
        phi = (p - 1) * (q - 1)
        if p != q and phi % e and (p * q).bit_length() == bits:
            return p * q, e, pow(e, -1, phi)


def b64url(data: bytes) -> str:
    import base64  # noqa: PLC0415
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def signRs256(key, header: dict, claims: dict) -> str:
    import hashlib  # noqa: PLC0415
    n, _, d = key
    head = b64url(json.dumps(header).encode()) + "." + b64url(json.dumps(claims).encode())
    k = (n.bit_length() + 7) // 8
    t = access.SHA256_PREFIX + hashlib.sha256(head.encode()).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return head + "." + b64url(pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big"))


KEY = None  # made once: key generation takes a moment


class TestServerMode(Brain):
    """brain web --server: Cloudflare Access identity on every request, public Host/Origin, user-bound CSRF."""

    def call(self, method, path, body=None, **h):
        from web.app import Request, Web  # noqa: PLC0415
        self.web = getattr(self, "web", None) or Web(self.store, "0.0.0", access=FakeAccess(), port=7373)
        data = json.dumps(body or {}).encode() if method == "POST" else b""
        pairs = {"Host": "brain.example.com", **({"Content-Type": "application/json", "Content-Length": str(len(data))}
                                                 if method == "POST" else {}), **h}
        r = self.web.handle(Request(method, path, headers(**pairs), lambda n: data[:n]))
        return r.status, json.loads(r.body) if r.body.startswith(b"{") else r.body

    def testAccessRequired(self):
        self.assertEqual(self.call("GET", "/api/tasks")[0], 401)
        self.assertEqual(self.call("GET", "/api/tasks", Cf_Access_Jwt_Assertion="bad")[0], 401)
        self.assertEqual(self.call("GET", "/api/tasks", Cf_Access_Jwt_Assertion="good")[0], 200)
        self.assertEqual(self.call("GET", "/api/tasks", Cookie="a=b; CF_Authorization=good")[0], 200)
        self.assertEqual(self.call("GET", "/api/tasks", Cf_Access_Jwt_Assertion="good", Host="evil.com")[0], 403)
        status, body = self.call("GET", "/api/status", Cf_Access_Jwt_Assertion="good")
        self.assertEqual((status, body["mode"], body["user"]), (200, "server", "me@example.com"))

    def testLoginRedirectLoadsPage(self):
        nav = {"Cf_Access_Jwt_Assertion": "good", "Sec_Fetch_Site": "cross-site", "Sec_Fetch_Mode": "navigate"}
        self.assertEqual(self.call("GET", "/", **nav)[0], 200)  # back from the Access login page
        fetch = {**nav, "Sec_Fetch_Mode": "cors"}
        self.assertEqual(self.call("GET", "/api/tasks", **fetch)[0], 403)  # another site's script
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, **nav)[0], 403)  # cross-site form post

    def testPostNeedsOriginAndUserCsrf(self):
        csrf = self.call("GET", "/api/status", Cf_Access_Jwt_Assertion="good")[1]["csrf"]
        ok = {"Cf_Access_Jwt_Assertion": "good", "Origin": "https://brain.example.com", "X_Brain_CSRF": csrf}
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "phone"}, **ok)[0], 200)
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, **{**ok, "Origin": "https://evil.com"})[0], 403)
        self.assertEqual(self.call("POST", "/api/tasks/add", {"text": "x"}, **{**ok, "X_Brain_CSRF": "no"})[0], 403)
        self.assertEqual(self.call("POST", "/api/stop", {}, **ok)[0], 404)  # docker stops the container


class TestAccessToken(unittest.TestCase):
    """The stdlib RS256 check of Cloudflare Access tokens (web/access.py): only a real, fresh, ours token passes."""

    @classmethod
    def setUpClass(cls):
        global KEY
        KEY = KEY or rsaKey()
        cls.key, cls.other = KEY, rsaKey()

    def setUp(self):
        self.now = [1_800_000_000.0]
        self.fetches = []
        n, e, _ = self.key

        def fetch(url):
            self.fetches.append(url)
            return {"k1": (n, e)}
        self.access = access.Access("team", "aud1", ["Me@Example.com"], "brain.example.com", fetch=fetch,
                                    clock=lambda: self.now[0])

    def token(self, key=None, header=None, **claims):
        now = int(self.now[0])
        base = {"iss": "https://team.cloudflareaccess.com", "aud": ["aud1"], "email": "me@example.com",
                "iat": now, "exp": now + 600}
        return signRs256(key or self.key, header or {"alg": "RS256", "kid": "k1"}, {**base, **claims})

    def who(self, token):
        return self.access.identity({"cf-access-jwt-assertion": token}, {})

    def testGood(self):
        self.assertEqual(self.who(self.token()), "me@example.com")
        self.assertEqual(self.who(self.token(aud="aud1")), "me@example.com")  # aud as one string
        self.assertEqual(self.access.identity({}, {"CF_Authorization": self.token()}), "me@example.com")
        self.assertEqual(self.fetches, ["https://team.cloudflareaccess.com/cdn-cgi/access/certs"])

    def testRefused(self):
        now = int(self.now[0])
        bad = {
            "otherKey": self.token(key=self.other),
            "otherEmail": self.token(email="x@y.z"),
            "otherAud": self.token(aud="other"),
            "otherIss": self.token(iss="https://evil.cloudflareaccess.com"),
            "expired": self.token(exp=now - 1),
            "future": self.token(iat=now + 3600),
            "notYet": self.token(nbf=now + 3600),
            "noExp": self.token(exp=None),
            "boolExp": self.token(exp=True),
            "algNone": self.token(header={"alg": "none", "kid": "k1"}),
            "algHs": self.token(header={"alg": "HS256", "kid": "k1"}),
            "unknownKid": self.token(header={"alg": "RS256", "kid": "k2"}),
            "empty": "",
            "twoParts": "a.b",
            "junk": "a.b.c",
            "nonAscii": "é.é.é",
        }
        for name, token in bad.items():
            self.assertIsNone(self.who(token), name)
        head, body, sig = self.token().split(".")
        forged = json.loads(access.b64(body))
        forged["email"] = "me@example.com"
        forged["aud"] = "aud1"
        self.assertIsNone(self.who(f"{head}.{b64url(json.dumps(forged).encode())}.{sig}"), "changed body")
        self.assertIsNone(self.who(f"{head}.{body}.{sig[:-4]}AAAA"), "changed signature")
        self.assertIsNone(self.who(f"{head}.{body}."), "no signature")

    def testShortKeyRefused(self):
        small = rsaKey(1024)
        self.access.fetch = lambda url: {"k1": small[:2]}
        self.access.fetched = None
        self.assertIsNone(self.who(self.token(key=small)))

    def testKeyFetching(self):
        self.who(self.token())
        self.who(self.token(header={"alg": "RS256", "kid": "k2"}))  # unknown kid right away: no new fetch
        self.assertEqual(len(self.fetches), 1)
        self.now[0] += access.KEYS_RETRY + 1
        self.who(self.token(header={"alg": "RS256", "kid": "k2"}))  # later: fetched again (a new Cloudflare key)
        self.assertEqual(len(self.fetches), 2)
        self.now[0] += access.KEYS_LIFESPAN + 1

        def down(url):
            raise OSError("offline")
        self.access.fetch = down
        self.assertEqual(self.who(self.token()), "me@example.com")  # keys unreachable: the known ones still count
        fresh = access.Access("team", "aud1", ["me@example.com"], "h", fetch=down)
        self.assertIsNone(fresh.identity({"cf-access-jwt-assertion": self.token()}, {}))

    def testSettings(self):
        with self.assertRaises(access.AccessError):
            access.Access("team", "", ["a@b.c"], "h")
        self.assertTrue(access.rs256Ok(b"x", b"", 0, 3) is False)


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


    def testTimeoutWithDeadPidIsDead(self):
        """Windows times out on a refused localhost port: a record whose process is gone must read dead, not busy."""
        import host
        real = control.request
        try:
            def slow(*a, **k):
                raise TimeoutError
            control.request = slow
            record = {"port": 7399, "token": "t", "pid": os.getpid()}
            self.assertTrue(host.alive(os.getpid()))
            self.assertEqual(control.state(record), "busy")
            done = subprocess.run([__import__("sys").executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
            self.assertFalse(host.alive(int(done.stdout)))
            self.assertEqual(control.state({**record, "pid": int(done.stdout)}), "dead")
        finally:
            control.request = real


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
