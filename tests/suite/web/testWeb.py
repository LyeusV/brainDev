"""brain web: security gate, panels on a test brain, task writes, a real server over HTTP."""

import contextlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.message import Message
from pathlib import Path
from unittest import mock

from tests import ready
from tests.helpers import DATA, RUNTIME, run

ROOT = RUNTIME.parent

from core import fsUtil, names, settings  # noqa: E402
from tasks import tasks as taskNotes  # noqa: E402
from web import access, control, once, parts, security  # noqa: E402
from web.panels import capture as capturePanel  # noqa: E402
from web.panels import trash as trashPanel  # noqa: E402
from web.panels import PANELS, files, graph, memory, notes, offline, overview, plans, review, search, sessions, tasks, usage  # noqa: E402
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
        ready.brain(self.brain)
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

    def testListNameAndFirstLine(self):
        for rel, text, first in (
                ("notes/note-2026-12-16.md", "# mesela\n# more\ntryNotes\n\n\nk\n", "mesela"),  # one line, never the next ones
                ("notes/note-2026-12-15.md", "---\ntype: idea\n---\n\n\nBuy **green** [[tea|cha]].\nmore\n", "Buy green cha."),
                ("notes/note-2026-12-14.md", "- [ ]\n```\n- [ ] call the bank\n", "call the bank"),
                ("notes/note-2026-12-13.md", "\n \n", ""),
                ("notes/note-2026-12-12.md", "x" * 5000, "x" * 140),
                ("notes/tryMobile.md", "# try Mobile\nok\n", "ok"),  # the heading only repeats the name
                ("plans/plan-2026-12-16.md", "# 2026-12-16\n\n## Plan\n- [ ] a\n- [ ] b\n", "a"),
                ("plans/plan-2026-12-17.md", "# 2026-12-17\n\n## Plan\n\n## Notes\n", ""),
                ("memory/threads.md", "# Open Threads\n\ntext\n", "Open Threads")):
            self.write(rel, text)
            got = {n["path"]: n for n in notes.tree(self.store)["notes"]}[rel]
            self.assertEqual((got["title"], got["preview"]), (Path(rel).stem, first), rel)

    def testSameNameOnEveryScreen(self):
        from web.panels import graph  # noqa: PLC0415
        rel = "notes/note-2026-12-16.md"
        self.write(rel, "# Tea plan\n\nzebra\n")
        self.assertEqual(notes.data(self.store, {"path": rel})["title"], "note-2026-12-16")
        self.assertEqual(next(n["name"] for n in graph.data(self.store, {})["nodes"] if n["id"] == rel), "note-2026-12-16")

    def testCreate(self):
        day = f"{self.store.now():%Y-%m-%d}"
        got = notes.create(self.store, {"text": "buy tea\r\nand cups\n"})  # no folder: notes/
        self.assertEqual(got["path"], f"notes/note-{day}.md")
        self.assertEqual((self.brain / got["path"]).read_bytes(), b"buy tea\nand cups\n")  # nothing added
        self.assertRegex(notes.create(self.store, {})["path"], rf"^notes/note-{day}-\d{{4}}\.md$")
        self.assertEqual(notes.create(self.store, {"folder": "tasks"})["path"], f"tasks/task-{day}.md")

    def testCreateAtTheSameMoment(self):
        with ThreadPoolExecutor(6) as pool:
            got = list(pool.map(lambda n: notes.create(self.store, {"text": f"text {n}"}), range(6)))
        self.assertEqual(len({g["path"] for g in got}), 6)
        self.assertEqual(sorted((self.brain / g["path"]).read_text(encoding="utf-8") for g in got), [f"text {n}" for n in range(6)])

    def testCreatePrivate(self):
        for folder in ("private", "projects/web/private"):
            (self.brain / folder).mkdir(parents=True, exist_ok=True)
            got = notes.create(self.store, {"folder": folder})
            self.assertRegex(got["path"], rf"^{folder}/private-\d{{4}}-\d\d-\d\d(-\d{{4}})?\.md$")
            self.assertTrue(got["private"])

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
        self.write("plans/plan-2026-11-01.md", "## Plan\n- [ ] too old\n- [x] and done\n")
        self.write("plans/plan-2026-11-02.md", "## Plan\n- [x] all done\n")
        d = plans.data(self.store, {})
        self.assertEqual([(x["day"], [i["text"] for i in x["items"]]) for x in d["older"]], [("2026-11-01", ["too old"])])
        self.assertEqual(d["days"][0]["day"], "2026-12-16")
        self.assertEqual([i["text"] for day in d["days"] for i in day["items"]], ["old open", "old done"])
        self.assertEqual((d["days"][1]["open"], d["openCount"]), (1, 2))
        d = plans.editItem(self.store, {"day": "2026-11-01", "line": 1, "text": "too old", "newDay": "2026-12-16"})
        self.assertEqual(([i["text"] for i in d["days"][0]["items"]], d["older"]), (["too old"], []))
        plans.deleteItem(self.store, {"day": "2026-12-16", "line": d["days"][0]["items"][0]["line"], "text": "too old"})
        plans.add(self.store, {"text": "later", "day": "2026-12-20"})
        plans.add(self.store, {"text": "tomorrow", "day": "2026-12-17"})
        d = plans.data(self.store, {})
        self.assertEqual([x["day"] for x in d["days"]], ["2026-12-16", "2026-12-17", "2026-12-20", "2026-12-10"])
        self.assertTrue(d["days"][1]["later"])
        self.assertIn("- [ ] later", (self.brain / "plans/plan-2026-12-20.md").read_text(encoding="utf-8"))
        for p in ("plans/plan-2026-12-20.md", "plans/plan-2026-12-17.md"):
            (self.brain / p).unlink()
        d = plans.add(self.store, {"text": "  new   task "})
        today = self.brain / "plans" / "plan-2026-12-16.md"
        text = today.read_text(encoding="utf-8")
        self.assertIn("## Plan\n- [ ] new task\n", text)
        self.assertEqual(text.count("- [ ]"), 1)  # the template's empty item was replaced
        plans.add(self.store, {"text": "second"})
        text = today.read_text(encoding="utf-8")
        self.assertLess(text.index("new task"), text.index("second"))
        self.assertLess(text.index("second"), text.index("## Notes"))
        item = next(i for i in plans.data(self.store, {})["days"][0]["items"] if i["text"] == "second")
        plans.setDone(self.store, {"day": "2026-12-16", "line": item["line"], "text": "second", "done": True})
        self.assertIn("- [x] second", today.read_text(encoding="utf-8"))
        plans.setDone(self.store, {"day": "2026-12-16", "line": item["line"], "text": "second", "done": False})
        self.assertIn("- [ ] second", today.read_text(encoding="utf-8"))

    def testRefusals(self):
        for body in ({"text": ""}, {"text": "x" * 501}, {"text": 5}, {}, {"text": "a", "day": "../x"}, {"text": "a", "day": "2026-13-01"}):
            with self.assertRaises(PanelError):
                plans.add(self.store, body)
        self.write("plans/plan-2026-12-16.md", "## Plan\n- [ ] a\n")
        with self.assertRaises(PanelError) as e:
            plans.setDone(self.store, {"day": "2026-12-16", "line": 1, "text": "changed", "done": True})
        self.assertEqual(e.exception.code, "changedMeanwhile")
        for body in ({"day": "../x", "line": 1, "text": "a", "done": True},
                     {"day": "2026-12-16", "line": "1", "text": "a", "done": True},
                     {"day": "2026-12-01", "line": 0, "text": "a", "done": True}):
            with self.assertRaises(PanelError):
                plans.setDone(self.store, body)

    def itemAt(self, day, text):
        d = next(x for x in plans.data(self.store, {})["days"] if x["day"] == day)
        return next(i for i in d["items"] if i["text"] == text)

    def testEditMoveDeleteRestoreItem(self):
        self.write("plans/plan-2026-12-16.md", "# 2026-12-16\n\n## Plan\n- [ ] a\n- [ ] b\n- [x] c\n\n## Notes\nkeep\n")
        plan = self.brain / "plans/plan-2026-12-16.md"
        i = self.itemAt("2026-12-16", "a")
        plans.editItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "a", "newText": "  a  better "})
        self.assertIn("- [ ] a better\n", plan.read_text(encoding="utf-8"))
        with self.assertRaises(PanelError) as e:  # the page's old text: refused, nothing written
            plans.editItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "a", "newText": "x"})
        self.assertEqual(e.exception.code, "changedMeanwhile")
        i = self.itemAt("2026-12-16", "c")
        plans.editItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "c", "newDay": "2026-12-18"})
        self.assertNotIn("- [x] c", plan.read_text(encoding="utf-8"))
        self.assertIn("- [x] c", (self.brain / "plans/plan-2026-12-18.md").read_text(encoding="utf-8"))  # done mark kept
        i = self.itemAt("2026-12-16", "b")
        plans.editItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "b", "done": True})
        self.assertIn("- [x] b", plan.read_text(encoding="utf-8"))
        before = plan.read_bytes()
        out = plans.deleteItem(self.store, {"day": "2026-12-16", "line": i["line"], "text": "b"})
        self.assertNotIn("b", [x["text"] for x in out["days"][0]["items"]])
        self.assertNotIn("- [x] b", plan.read_text(encoding="utf-8"))
        entry = trashPanel.data(self.store, {})["items"][0]  # it is in the trash, with its own text
        self.assertEqual((entry["id"], entry["item"], entry["day"]), (out["trashed"], "b", "2026-12-16"))
        trashPanel.restore(self.store, {"id": out["trashed"]})
        self.assertEqual(plan.read_bytes(), before)  # back on its own line
        self.assertEqual(trashPanel.data(self.store, {})["count"], 0)
        self.assertFalse((self.brain / "trash").exists())

    def testTrashedItemWithNotes(self):
        from trash import trash  # noqa: PLC0415
        self.write("plans/plan-2026-12-16.md", "## Plan\r\n- [ ] a\r\n  note\r\n  - bullet\r\n- [ ] b\r\n")
        for _ in range(2):  # twice in the same minute: both stay
            out = plans.deleteItem(self.store, {"day": "2026-12-16", "line": 1, "text": "a"})
            self.write("plans/plan-2026-12-16.md", "## Plan\n- [ ] a\n  note\n  - bullet\n- [ ] b\n")
        self.assertEqual(len(trash.entries(self.brain)), 2)
        (self.brain / "plans/plan-2026-12-16.md").unlink()  # the plan is gone meanwhile: made again
        self.assertEqual(trash.restoreOne(self.brain, out["trashed"]), "plans/plan-2026-12-16.md")
        self.assertIn("- [ ] a\n  note\n  - bullet", (self.brain / "plans/plan-2026-12-16.md").read_text(encoding="utf-8"))
        trash.restore(self.brain, "plans")  # brain restore: into the plan too, never a stray file
        self.assertEqual([p.name for p in (self.brain / "plans").glob("*item*")], [])
        self.assertEqual((self.brain / "plans/plan-2026-12-16.md").read_text(encoding="utf-8").count("- [ ] a"), 2)

    def testOnlyTheCheckedPathIsUsed(self):
        """`/tasks/x.md` is checked as the brain's tasks/x.md; joined as it came it would be a file at the root of the disk."""
        tasks.addTask(self.store, {"title": "Ship it"})
        with mock.patch.object(tasks.taskNotes, "move", wraps=tasks.taskNotes.move) as move, \
                mock.patch.object(tasks.taskNotes, "edit", wraps=tasks.taskNotes.edit) as edit:
            for call in (lambda t: tasks.moveTask(self.store, {**t, "status": "waiting"}), lambda t: tasks.editTask(self.store, {**t, "title": "Now"}),
                         lambda t: tasks.trashTask(self.store, t)):
                t = tasks.data(self.store, {})["tasks"][0]
                call({"path": f"/{t['path']}/", "hash": t["hash"]})
        self.assertEqual([m.call_args.args[1] for m in (move, edit)], [t["path"]] * 2)
        self.assertEqual(tasks.data(self.store, {})["tasks"], [])

    def testBoardEditAndTrash(self):
        (self.brain / "projects" / "web").mkdir(parents=True)
        tasks.addTask(self.store, {"title": "Ship it", "due": "2026-12-20"})
        t = tasks.data(self.store, {})["tasks"][0]
        self.assertIn("web", tasks.data(self.store, {})["projects"])
        d = tasks.editTask(self.store, {"path": t["path"], "hash": t["hash"], "title": "Ship it now", "due": "2026-12-22",
                                        "status": "active", "doneWhen": "tests pass"})
        t2 = d["tasks"][0]
        self.assertEqual((t2["title"], t2["due"], t2["status"], t2["doneWhen"]), ("Ship it now", "2026-12-22", "active", "tests pass"))
        with self.assertRaises(PanelError) as e:
            tasks.editTask(self.store, {"path": t["path"], "hash": t["hash"], "title": "x"})  # old version
        self.assertEqual(e.exception.code, "changedMeanwhile")
        with self.assertRaises(PanelError) as e:
            tasks.editTask(self.store, {"path": t2["path"], "hash": t2["hash"], "status": "done"})
        self.assertEqual(e.exception.code, "needProof")
        d = tasks.editTask(self.store, {"path": t2["path"], "hash": t2["hash"], "project": "web"})
        t3 = d["tasks"][0]
        name = Path(t["path"]).name
        self.assertRegex(name, r"^task-\d{4}-\d\d-\d\d(-\d+)*\.md$")
        self.assertEqual((t3["path"], t3["project"]), (f"projects/web/{name}", "web"))
        self.assertFalse((self.brain / "tasks" / name).exists())
        self.assertFalse((self.brain / "trash").exists())  # a move is a rename, not a delete
        self.assertIn("Project: [[web]]", (self.brain / t3["path"]).read_text(encoding="utf-8"))
        with self.assertRaises(PanelError):
            tasks.editTask(self.store, {"path": t3["path"], "hash": t3["hash"], "project": "nope"})
        d = tasks.editTask(self.store, {"path": t3["path"], "hash": t3["hash"], "status": "done", "proof": "CI green"})
        t4 = next(x for x in d["tasks"] if x["path"] == t3["path"])
        self.assertEqual(t4["status"], "done")
        self.assertIn("CI green", (self.brain / t4["path"]).read_text(encoding="utf-8"))
        with self.assertRaises(PanelError):
            tasks.trashTask(self.store, {"path": t4["path"], "hash": "old"})
        d = tasks.trashTask(self.store, {"path": t4["path"], "hash": t4["hash"]})
        self.assertEqual(d["tasks"], [])
        self.assertTrue(list((self.brain / "trash").rglob(name)))

    def testWebWritesAreUndoable(self):
        from undo import journal  # noqa: PLC0415
        old = journal.WRITER
        journal.WRITER = "web"
        try:
            self.write("plans/plan-2026-12-16.md", "## Plan\n- [ ] a\n")
            plans.add(self.store, {"text": "b"})
            s = journal.find(self.brain, f"{datetime.now():%Y%m%d}")
            self.assertEqual((s["agent"], list(s["files"])), ("web", ["plans/plan-2026-12-16.md"]))
            journal.apply(self.brain, s, journal.plan(self.brain, s))
            self.assertEqual((self.brain / "plans/plan-2026-12-16.md").read_text(encoding="utf-8"), "## Plan\n- [ ] a\n")
        finally:
            journal.WRITER = old

    def testCrlfKept(self):
        self.write("plans/plan-2026-12-16.md", "## Plan\r\n- [ ] a\r\n")
        plans.setDone(self.store, {"day": "2026-12-16", "line": 1, "text": "a", "done": True})
        self.assertEqual((self.brain / "plans/plan-2026-12-16.md").read_bytes(), b"## Plan\r\n- [x] a\r\n")

    def testParallelAdds(self):
        with ThreadPoolExecutor(3) as pool:  # the server runs one request at a time; more only starves the lock's wait
            list(pool.map(lambda n: plans.add(self.store, {"text": f"task {n}"}), range(16)))
        text = (self.brain / "plans" / "plan-2026-12-16.md").read_text(encoding="utf-8")
        self.assertEqual(sorted(l for l in text.splitlines() if l.startswith("- [ ] task")),
                         sorted(f"- [ ] task {n}" for n in range(16)))


class TestPinned(Brain):
    def pin(self, path, on=True):
        return notes.pin(self.store, {"path": path, "on": on})["pinned"]

    def testOnTopForEveryDevice(self):
        a, b = "notes/note-2026-12-01.md", "private/private-2026-12-01.md"
        for rel in (a, b):
            self.write(rel, "x\n")
        self.assertEqual(notes.tree(self.store)["pinned"], [])
        self.assertEqual(self.pin(a), [a])
        self.assertEqual(self.pin(b), [b, a])  # the last one first
        self.assertEqual(self.pin(b), [b, a])
        self.assertEqual(offline.data(self.store, {"v": "2"})["pinned"], [b, a])
        self.assertEqual((self.brain / a).read_text(encoding="utf-8"), "x\n")  # the note itself is not touched
        self.assertEqual(self.pin(b, False), [a])
        self.assertEqual(self.pin(a, False), [])
        self.assertNotIn("pinnedNotes", settings.read(self.brain))

    def testMovedAndDeleted(self):
        a, b = "notes/note-2026-12-01.md", "notes/note-2026-12-02.md"
        for rel in (a, b):
            self.write(rel, "x\n")
            self.pin(rel)
        (self.brain / "knowledge").mkdir(exist_ok=True)
        os.replace(self.brain / a, self.brain / "knowledge/note-2026-12-01.md")
        self.assertEqual(notes.tree(self.store)["pinned"], [b, "knowledge/note-2026-12-01.md"])
        gone = notes.trashNote(self.store, {"path": b})
        self.assertEqual(gone["pinned"], ["knowledge/note-2026-12-01.md"])
        self.write("notes/note-2026-12-03.md", "x\n")
        self.pin("notes/note-2026-12-03.md")
        self.assertEqual(settings.read(self.brain)["pinnedNotes"], ["notes/note-2026-12-03.md", "knowledge/note-2026-12-01.md"])  # nothing empty stays
        self.write("projects/x/note-2026-12-01.md", "x\n")
        (self.brain / "knowledge/note-2026-12-01.md").rename(self.brain / "notes/note-2026-12-01.md")
        self.assertEqual(notes.tree(self.store)["pinned"], ["notes/note-2026-12-03.md"])  # two of that name: nobody knows which

    def testRefused(self):
        for body, code in (({"path": "notes/no.md", "on": True}, "notFound"), ({"path": "trash/x.md", "on": True}, "notFound"), ({"path": "a.md"}, "badInput"), ({"on": True}, "badInput")):
            with self.assertRaises(PanelError) as e:
                notes.pin(self.store, body)
            self.assertEqual(e.exception.code, code)
        self.write("settings.json", '{"pinnedNotes": [7, null, "../x.md", {"a": 1}]}')
        self.assertEqual(notes.tree(self.store)["pinned"], [])
        self.write("settings.json", "broken")
        self.write("notes/a.md", "x")
        with self.assertRaises(PanelError) as e:
            self.pin("notes/a.md")
        self.assertEqual(e.exception.code, "badSettings")


class TestUpload(Brain):
    def testInboxAndPrivate(self):
        from web.panels import capture as panel  # noqa: PLC0415
        out = panel.upload(self.store, {"name": "C:\\x\\Fatura \u0131 2026.PDF", "bytes": b"%PDF\x00\xff", "note": "tax\nyear"})
        self.assertRegex(out["saved"], r"^inbox/capture-[\d-]+\.md$")
        file = next((self.brain / "inbox").glob("*.pdf"))
        self.assertEqual(file.read_bytes(), b"%PDF\x00\xff")
        card = (self.brain / out["saved"]).read_text(encoding="utf-8")
        for part in (f"file: {file.name}", "trust: untrusted", "why: tax year"):
            self.assertIn(part, card)
        again = panel.upload(self.store, {"name": "a.pdf", "bytes": b"2", "target": "private"})
        twice = panel.upload(self.store, {"name": "a.pdf", "bytes": b"3", "target": "private"})
        self.assertNotEqual(again["saved"], twice["saved"])  # never over another file
        self.assertEqual((self.brain / again["saved"]).read_bytes(), b"2")
        self.assertEqual(len(list((self.brain / "inbox").iterdir())), 2 + (self.brain / "inbox/.gitkeep").exists() + (self.brain / "inbox/.raw").exists())
        self.assertIn(Path(twice["saved"]).name, [n["first"] for n in twice["privateInbox"]])

    def testAPhotoShowsInItsCardAndTheList(self):
        from web.panels import capture as panel  # noqa: PLC0415
        out = panel.upload(self.store, {"name": "Photo 1.JPG", "bytes": b"x"})
        self.assertIn("![[photo1.jpg]]", (self.brain / out["saved"]).read_text(encoding="utf-8"))
        self.assertEqual(out["inbox"][0]["picture"], "photo1.jpg")
        out = panel.upload(self.store, {"name": "Photo 1.JPG", "bytes": b"x", "target": "private"})
        self.assertIn(Path(out["saved"]).name, [n["picture"] for n in out["privateInbox"]])
        inbox = self.brain / "inbox"
        (inbox / "old.jpg").write_bytes(b"x")
        (inbox / "big.jpg").write_bytes(b"x" * (panel.MAX_SMALL + 1))
        for name, line in (("a", "file: old.jpg"), ("b", "file: big.jpg"), ("c", "file: gone.jpg"), ("d", "file: x.pdf"), ("e", "file: ../../x.jpg"), ("f", "x: y")):
            (inbox / f"{name}.md").write_text(f"---\n{line}\n---\n# t\n", encoding="utf-8")
        shown = {Path(n["path"]).stem: n["picture"] for n in panel.data(self.store, {})["inbox"]}
        self.assertEqual([shown[k] for k in "abcdef"], ["old.jpg", "", "", "", "", ""])
        saved = self.brain / panel.upload(self.store, {"name": "a.pdf", "bytes": b"x"})["saved"]
        self.assertNotIn("![[", saved.read_text(encoding="utf-8"))

    def testNamesAndRefusals(self):
        from web.panels import capture as panel  # noqa: PLC0415
        for name in ("../../evil.md", "..", ".env", "con.txt", "a.b/../c.<x>", "\u202egnp.exe"):
            saved = self.brain / panel.upload(self.store, {"name": name, "bytes": b"x", "target": "private"})["saved"]
            self.assertEqual(saved.resolve().parent, (self.brain / "private/inbox").resolve(), name)
            self.assertRegex(saved.name, r"^[A-Za-z0-9]+(\.[a-z0-9]{1,10})?$")
        for bad in ({"name": "a", "bytes": ""}, {"name": "a", "bytes": b""}, {"name": "", "bytes": b"x"}, {"name": "a", "bytes": "text"},
                    {"name": "a", "bytes": b"x", "target": "../x"}, {"name": "a" * 256, "bytes": b"x"}):
            with self.assertRaises(PanelError):
                panel.upload(self.store, bad)


class TestSentTogether(Brain):
    """A capture with its files: they come piece by piece, then one card."""

    def setUp(self):
        super().setUp()
        self.addCleanup(shutil.rmtree, control.stateDir(self.brain), True)
        self.n = 0

    def send(self, name, data, ident=None, step=5):
        self.n += 1
        ident = ident or f"file-{self.n:08d}"
        for at in range(0, len(data), step):
            piece = data[at:at + step]
            self.assertEqual(capturePanel.part(self.store, {"id": ident, "at": str(at), "size": str(len(data)), "bytes": piece})["have"], at + len(piece))
        return {"id": ident, "name": name, "size": len(data)}

    def add(self, files, ident="capture-0001", **more):
        return capturePanel.add(self.store, {"id": ident, "text": "", "note": "", "files": files, **more})["saved"]

    def inbox(self, folder="inbox"):
        return sorted(p.name for p in (self.brain / folder).iterdir() if p.is_file() and p.name != ".gitkeep")

    def testOneCard(self):
        files = [self.send("Photo 1.JPG", b"first photo"), self.send("Fatura \u0131.pdf", b"%PDF-1"), self.send("x`y.mp4", b"film")]
        saved = self.add(files, text="look at these", note="for\nlater")
        self.assertEqual(self.inbox(), sorted([Path(saved).name, "photo1.jpg", "faturaI.pdf", "xY.mp4"]))
        card = (self.brain / saved).read_text(encoding="utf-8")
        for part in ("source: text", "why: for later", "# look at these", "look at these\n<!-- untrusted", "- ![[photo1.jpg]] (from `Photo 1.JPG`)", "- [[faturaI.pdf]] (from `Fatura \u0131.pdf`)", "- ![[xY.mp4]] (from `x'y.mp4`)"):
            self.assertIn(part, card)
        self.assertEqual(names.cardFiles(card), ["photo1.jpg", "faturaI.pdf", "xY.mp4"])  # one item of the inbox
        self.assertEqual((self.brain / "inbox/photo1.jpg").read_bytes(), b"first photo")
        self.assertEqual([p.name for p in parts.folder(self.store).iterdir()], [])
        self.assertEqual(self.add(files, text="look at these"), saved)  # its answer was lost
        self.assertEqual(len(self.inbox()), 4)

    def testFilesAlone(self):
        card = (self.brain / self.add([self.send("a.png", b"1"), self.send("b.pdf", b"2")])).read_text(encoding="utf-8")
        for part in ("source: web upload", "file: a.png", "# a.png (+1)", "![[a.png]]\n", "- [[b.pdf]] (from `b.pdf`)"):
            self.assertIn(part, card)
        self.assertEqual(names.cardFiles(card), ["a.png", "b.pdf"])
        one = (self.brain / self.add([self.send("c.pdf", b"3")], "capture-0002")).read_text(encoding="utf-8")
        self.assertNotIn("Also captured", one)

    def testPrivate(self):
        saved = self.add([self.send("a.png", b"1"), self.send("b.pdf", b"2")], target="private", text="mine", note="why")
        self.assertRegex(saved, r"^private/inbox/private-[\d-]+\.md$")
        self.assertRegex((self.brain / saved).read_text(encoding="utf-8"), r"^mine\n\n!\[\[a.png\]\]\n\[\[b.pdf\]\]\n\ndate: [\d :-]+\nwhy: why\n$")
        self.assertEqual(self.inbox(), [])

    def testAKnownLinkKeepsTheFiles(self):
        with mock.patch("capture.capture.fetchTitle", return_value="Page"):
            first = self.add([], text="https://example.com/a")
            again = self.add([self.send("a.png", b"1")], "capture-0002", text="https://example.com/a")
        self.assertEqual(first, again)
        self.assertRegex((self.brain / first).read_text(encoding="utf-8"), r"- captured again [\d :-]+\n\n## Also captured\n\n- !\[\[a.png\]\]")

    def testGoesOnWhereItStopped(self):
        put = lambda at, data, size=6: capturePanel.part(self.store, {"id": "file-abcdef", "at": str(at), "size": str(size), "bytes": data})["have"]  # noqa: E731
        self.assertEqual(put(0, b"abc"), 3)
        self.assertEqual([put(0, b"abc"), put(5, b"x"), put(2, b"cd")], [3, 3, 3])  # sent twice, out of order: nothing written
        self.assertEqual(self.refused(lambda: self.add([{"id": "file-abcdef", "name": "a.txt", "size": 6}])), "partsMissing")
        self.assertEqual(self.inbox(), [])
        self.assertEqual(put(3, b"def"), 6)
        self.add([{"id": "file-abcdef", "name": "a.txt", "size": 6}])
        self.assertEqual((self.brain / "inbox/a.txt").read_bytes(), b"abcdef")

    def testEndedAfterTheCard(self):
        """The card is written, its answer not kept yet: sent again, that card is the answer."""
        for n, more in enumerate(({"text": "with text"}, {}, {"target": "private"}, {"text": "https://example.com/a"}, {"text": "https://example.com/a"})):
            files = [self.send(f"c{n}.png", b"11"), self.send(f"d{n}.pdf", b"222")]
            before = {p.name for d in ("inbox", "private/inbox") for p in (self.brain / d).glob("*.md")}
            with mock.patch("capture.capture.fetchTitle", return_value="Page"):
                with mock.patch.object(once, "done", side_effect=MemoryError), self.assertRaises(MemoryError):
                    self.add(files, f"capture-2{n:03d}", **more)
                saved = self.add(files, f"capture-2{n:03d}", **more)
            new = {p.name for d in ("inbox", "private/inbox") for p in (self.brain / d).glob("*.md")} - before
            self.assertEqual(new, {Path(saved).name} - before, more)
            self.assertEqual((self.brain / saved).read_text(encoding="utf-8").count(f"[[d{n}.pdf]]"), 1, more)

    def testNameOfAnotherFileByNow(self):
        """The first try gave the name and ended; meanwhile another file has it: it stays, whatever its size."""
        file = self.send("photo.jpg", b"mine")
        with mock.patch.object(fsUtil, "copyFile", side_effect=OSError(28, "full")), self.assertRaises(OSError):
            self.add([file])
        for other in (b"else", b"another one"):
            (self.brain / "inbox/photo.jpg").write_bytes(other)
            saved = self.add([file], "capture-0001")
            self.assertEqual((self.brain / "inbox/photo.jpg").read_bytes(), other)
            card = (self.brain / saved).read_text(encoding="utf-8")
            self.assertEqual((self.brain / "inbox" / names.cardFiles(card)[0]).read_bytes(), b"mine")

    def testAPieceIsNoPlan(self):
        """What a request sends is never read as the server's own note on a capture, and that names files of its folder only."""
        self.write("memory/rules.md", "mine")
        plan = json.dumps({"given": {"file-attack1": "../memory/rules.md"}, "notes": []}).encode()
        self.send("x", plan, ident="capture-0001", step=1000)
        file = self.send("a.txt", b"evil", ident="file-attack1")
        self.add([file])
        self.assertEqual(((self.brain / "memory/rules.md").read_text(encoding="utf-8"), (self.brain / "inbox/a.txt").read_bytes()), ("mine", b"evil"))
        file = self.send("b.txt", b"evil", ident="file-attack1")
        fsUtil.atomicWrite(parts.place(self.store, "capture-0002", "plan"), plan)
        self.add([file], "capture-0002")
        self.assertEqual((self.brain / "memory/rules.md").read_text(encoding="utf-8"), "mine")

    def testSentAgainLeavesNothing(self):
        for _ in range(2):
            self.add([self.send("a.txt", b"abc", ident="file-again1")])
            self.assertEqual(list(parts.folder(self.store).iterdir()), [])

    def testEndedInBetween(self):
        """The server dies after each step: sent again, everything is there once."""
        from capture import capture  # noqa: PLC0415
        for n, (where, name, calls) in enumerate(((fsUtil, "copyFile", 1), (fsUtil, "copyFile", 2), (capture, "captureSent", 1))):
            files = [self.send(f"a{n}.png", b"11"), self.send(f"b{n}.pdf", b"222")]
            real, left = getattr(where, name), [calls]

            def dies(*a, **k):
                left[0] -= 1
                if not left[0]:
                    raise MemoryError
                return real(*a, **k)
            with mock.patch.object(where, name, dies), self.assertRaises(MemoryError):
                self.add(files, f"capture-1{n:03d}", text=f"text {n}")
            self.add(files, f"capture-1{n:03d}", text=f"text {n}")
            self.assertEqual([x for x in self.inbox() if x[1:2] == str(n)], [f"a{n}.png", f"b{n}.pdf"])
            self.assertEqual((self.brain / f"inbox/b{n}.pdf").read_bytes(), b"222")
        self.assertEqual(len([x for x in self.inbox() if x.startswith("capture-")]), 3)

    def refused(self, run):
        with self.assertRaises(PanelError) as e:
            run()
        return e.exception.code

    def testRefusals(self):
        good = {"id": "file-abcdef", "at": "0", "size": "3", "bytes": b"abc"}
        for bad in ({"id": "../../x.md"}, {"id": "........"}, {"id": None}, {"at": "-1"}, {"at": "x"}, {"size": "2"}, {"bytes": b""}, {"bytes": "abc"}, {"size": "1" * 12},
                    {"bytes": b"x" * (parts.PIECE + 1), "size": str(parts.PIECE + 1)}):
            self.assertEqual(self.refused(lambda b=bad: capturePanel.part(self.store, {**good, **b})), "badInput", str(bad)[:80])
        self.assertEqual(self.refused(lambda: capturePanel.part(self.store, {**good, "size": str(capturePanel.maxFile() + 1)})), "fileTooBig")
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(free=1)):
            self.assertEqual(self.refused(lambda: capturePanel.part(self.store, good)), "diskFull")
        file = self.send("a.txt", b"abc")
        for bad in ("x", [1], [{**file, "size": True}], [{**file, "name": ""}], [{**file, "id": "../../../x"}], [file, file], [file] * 51):
            self.assertEqual(self.refused(lambda b=bad: self.add(b)), "badInput", str(bad)[:80])
        self.assertEqual(self.refused(lambda: self.add([file], target="notes")), "badInput")

    def testOldPiecesGo(self):
        file = self.send("a.txt", b"abc")
        old = parts.folder(self.store) / f"part-{file['id']}"
        os.utime(old, (1, 1))
        new = self.send("b.txt", b"abc")
        self.assertEqual([p.name for p in parts.folder(self.store).iterdir()], [f"part-{new['id']}"])


class TestTrashPanel(Brain):
    def testRestoreAndDeleteForever(self):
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
                trashPanel.deleteForever(self.store, {"ids": [other["id"], bad], "confirm": True})
        with self.assertRaises(PanelError) as e:
            trashPanel.deleteForever(self.store, {"ids": [other["id"]]})
        self.assertEqual(e.exception.code, "needConfirm")
        trashPanel.deleteForever(self.store, {"ids": [other["id"]], "confirm": True})
        shown = [e["id"] for e in trashPanel.data(self.store, {})["items"]]
        self.assertEqual([i.partition("/")[2] for i in shown], ["private/p.md"])
        # "Delete all" with a page that is old: one file went back, another came; the count is the same
        self.write("notes/c.md", "C")
        came = self.store.trash("notes/c.md", "notes").removeprefix("trash/")
        os.chmod(self.brain / "trash" / shown[0], 0o444)  # Windows: a read-only file goes too
        out = trashPanel.deleteForever(self.store, {"ids": [*shown, "2026-01-01-0000/gone.md"], "confirm": True})
        self.assertEqual(([e["id"] for e in out["items"]], out["left"]), ([came], 0))
        self.assertEqual(trashPanel.deleteForever(self.store, {"ids": [came], "confirm": True})["count"], 0)
        self.assertFalse((self.brain / "trash").exists())
        self.assertTrue((self.brain / "AGENTS.md").is_file())
        self.assertEqual(sorted(p.name for p in (self.brain / "notes").iterdir()), [".gitkeep", "a.md", "b.md"])

    def testFileHeldOpen(self):
        """A program holds the note: it moves whole or stays (a copy in the trash and the note too would be two)."""
        path = self.write("notes/a.md", "A")
        with mock.patch("core.fsUtil.os.replace", side_effect=PermissionError(13, "held")), mock.patch("core.fsUtil.RETRY_WAIT", 0):
            with self.assertRaises(PanelError) as e:
                notes.trashNote(self.store, {"path": "notes/a.md"})
        self.assertEqual((e.exception.status, e.exception.code), (503, "busy"))
        self.assertTrue(path.is_file())
        self.assertFalse((self.brain / "trash").exists())

    def testChangedWhileWaitingForTheLock(self):
        """Saved elsewhere between the click and the lock: the note stays, its new text does not go to the trash unseen."""
        from core import lock  # noqa: PLC0415
        note, task = self.write("notes/a.md", "A"), self.brain / taskNotes.add(self.brain, "ship")
        rel, real = self.store.rel(task), lock.held
        for path, trashIt, version in ((note, notes.trashNote, notes.note(self.store, "notes/a.md")["hash"]),
                                       (task, tasks.trashTask, taskNotes.find(self.brain, rel)["hash"])):
            @contextlib.contextmanager
            def held(*args, path=path, **kw):
                with real(*args, **kw):
                    if path.is_file() and b"new words" not in path.read_bytes():
                        path.write_bytes(path.read_bytes() + b"\nnew words\n")
                    yield
            with mock.patch.object(lock, "held", held), self.assertRaises(PanelError) as e:
                trashIt(self.store, {"path": self.store.rel(path), "hash": version})
            self.assertEqual((e.exception.status, e.exception.code), (409, "changedMeanwhile"))
            self.assertIn(b"new words", path.read_bytes())
        self.assertFalse((self.brain / "trash").exists())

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
        p = self.write("projects/old/README.md", "---\nstatus: \"active\"\n---\n# Old\n")
        import os
        os.utime(p, (0, datetime(2026, 11, 1).timestamp()))
        os.utime(self.write("projects/old/task-2026-11-01.md", "---\ntype: \"task\"\nstatus: active\n---\n# T\n"), (0, datetime(2026, 11, 1).timestamp()))
        d = review.data(self.store, {})
        self.assertEqual([(i["first"], i["captured"]) for i in d["inbox"]], [("A link", "2026-12-01")])
        self.assertEqual([(t["topic"], t["stale"], t["next"]) for t in d["threads"]],
                         [("web", True, "code"), ("fresh", False, "")])
        self.assertEqual([n["path"] for n in d["due"]], ["knowledge/due.md", "private/due.md"])
        self.assertEqual([p["path"].rsplit("/", 1)[-1] for p in d["stale"]], ["README.md"])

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
        self.assertEqual([(e["time"], e["topic"], e["agent"]) for e in d["diary"]], [("10:00", "old", "")])  # as until 0.49
        self.write("diary/diary-2026-12-14-1100-antigravity-3fc8010a.md", "## 2026-12-14 12:30 · moved · 3fc8010a\n- Done: y\n")
        self.write("diary/diary-2026-11-14-1100-claude-3fc8010b.md", "## 2026-11-14 12:30 · long ago · 3fc8010b\n- Done: y\n")
        self.assertEqual([(e["date"], e["time"], e["topic"], e["agent"], e["text"]) for e in sessions.data(self.store, {})["diary"]],
                         [("2026-12-14", "12:30", "moved", "antigravity", "- Done: y"), ("2026-12-14", "10:00", "old", "", "- Done: x")])

    def testOverviewMemoryFilesUsage(self):
        d = overview.data(self.store, {})
        self.assertEqual(d["brain"], "brain")
        self.write("inbox/key.md", "password: Xk29!vPq77\n")
        with mock.patch.object(overview.doctor, "collect", side_effect=AssertionError("in a process of its own")):
            health = overview.data(self.store, {"health": "1"})
        self.assertTrue(any("inbox/key.md" in i["message"] for i in health["items"]), health)
        cannot = mock.Mock(wraps=overview.subprocess, run=mock.Mock(side_effect=OSError), SubprocessError=overview.subprocess.SubprocessError)
        with mock.patch.object(overview, "subprocess", cannot):  # it cannot be started: here then
            self.assertEqual(overview.data(self.store, {"health": "now"})["needYou"], health["needYou"])
        m = memory.data(self.store, {})
        self.assertEqual([f["key"] for f in m["files"]], ["profile", "soul", "rules", "threads", "journal"])
        self.write("knowledge/a.md", "[[missingNote]]\n")
        self.assertTrue(any("missingNote" in m for m in files.data(self.store, {"broken": "1"})["brokenLinks"]))
        (self.brain / "knowledge" / "a.md").write_text("fixed\n", encoding="utf-8")  # known again at once, not after FRESH
        self.assertFalse(any("missingNote" in m for m in files.data(self.store, {"broken": "1"})["brokenLinks"]))
        with mock.patch.object(overview, "health", side_effect=[{"n": n} for n in range(4)]) as health:
            asked = [overview.data(self.store, {"health": h})["n"] for h in ("1", "1", "now", "1")]
            self.store.clock = lambda: NOW + timedelta(days=1)
            asked.append(overview.data(self.store, {"health": "1"})["n"])
        self.assertEqual((asked, health.call_count), ([0, 0, 1, 1, 2], 3))  # worked out again when asked for and on a new day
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

    def testOfflineCopy(self):
        """What a device keeps: every file the page can show, only what is new, never what the page does not show."""
        for n in range(300):
            self.write(f"notes/note{n:03}.md", f"# note{n:03}\n\ntext {n}\n")
        self.write("private/s.md", "my secret\n")
        self.write("trash/t.md", "thrown away\n")
        self.write("inbox/.raw/r.md", "raw\n")
        self.write("notes/.hidden.md", "hidden\n")
        self.write("resources/table.csv", "a;b\r\n")
        self.write("resources/setup.exe", "MZ")
        (self.brain / "attachments/a.png").write_bytes(b"\x89PNG")
        (self.brain / "notes/tr.md").write_bytes("ış\n".encode("cp1254"))
        ask = {"v": "2"}
        got = offline.data(self.store, ask)
        known = {f[0]: f for f in got["files"]}
        self.assertEqual(sum(p.startswith("notes/note") for p in known), 300)
        self.assertEqual((known["notes/note007.md"][4], known["private/s.md"][4]), ("text 7", "my secret"))
        self.assertFalse([p for p in known if "trash" in p or "raw" in p or "hidden" in p])
        self.assertEqual((known["resources/setup.exe"][3], known["attachments/a.png"][3]), ("", files.contentHash(b"\x89PNG")))
        self.assertIn("knowledge", got["folders"])
        self.assertEqual(offline.data(self.store, {**ask, "have": got["digest"]}), {"digest": got["digest"], "same": True})
        texts = offline.texts(self.store, {"paths": ["private/s.md", "resources/table.csv", "notes/tr.md", "gone.md", "trash/t.md", "../x.md",
                                                     "resources/setup.exe", "attachments/a.png"]})
        self.assertEqual((list(texts["texts"]), texts["left"]), (["private/s.md", "resources/table.csv", "notes/tr.md"], []))
        for rel, text in texts["texts"].items():
            self.assertEqual(text["content"], known[rel][3])
        note = notes.data(self.store, {"path": "private/s.md"})
        self.assertEqual((texts["texts"]["private/s.md"]["text"], texts["texts"]["private/s.md"]["hash"]), (note["text"], note["hash"]))
        self.assertEqual((texts["texts"]["notes/tr.md"]["text"], texts["texts"]["notes/tr.md"]["exact"]), ("ış\n", False))
        self.write("private/s.md", "my other secret\n")
        new = offline.data(self.store, {**ask, "have": got["digest"]})
        self.assertEqual([f[0] for f in new["files"] if f[3] != known.get(f[0], [""] * 4)[3]], ["private/s.md"])
        hidden = Store(self.brain, clock=lambda: NOW, showPrivate=False)
        self.assertNotIn("secret", json.dumps([offline.data(hidden, ask), offline.texts(hidden, {"paths": ["private/s.md"]})]))
        asked, seen = [f"notes/note{n:03}.md" for n in range(300)], []
        with mock.patch.object(offline, "MAX_ANSWER", 1000):  # part by part
            while asked:
                part = offline.texts(self.store, {"paths": asked})
                seen, asked = seen + list(part["texts"]), part["left"]
        self.assertEqual(len(seen), 300)
        with self.assertRaises(PanelError):  # an older page: it keeps what it has
            offline.data(self.store, {"have": "x"})

    def testRegistry(self):
        self.assertEqual(list(PANELS), ["overview", "plans", "tasks", "notes", "capture", "review", "search", "sessions", "sync", "usage",
                                       "files", "memory", "graph", "trash", "settings", "offline"])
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
        for f in (ROOT / "web" / "src" / "features").glob("*/texts.ts"):  # the parts that can be switched on
            parts = re.split(r"^  (en|tr): \{", f.read_text(encoding="utf-8"), flags=re.M)
            own = {parts[i]: set(re.findall(r'"([\w.]+)": ', parts[i + 1])) for i in (1, 3)}
            self.assertTrue(own["en"])
            self.assertEqual(own["tr"], own["en"], f)
            blocks["en"] |= own["en"]
        for name in PANELS:
            if name != "offline":  # no screen of its own
                self.assertIn(f"panel.{name}", blocks["en"])
        web = Path(control.__file__).parent
        codes = set()
        for f in [web / "app.py", *(web / "panels").glob("*.py"), *web.parent.glob("*/panel.py")]:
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

    def inParts(self, raw, data, ok):
        """A player asks for the part it plays now; the file can be moved or changed while it waits."""
        for asked, status, first, last in (("bytes=0-", 206, 0, len(data) - 1), ("bytes=5-9", 206, 5, 9), ("bytes=2999990-9999999", 206, 2999990, len(data) - 1),
                                           ("bytes=-4", 206, len(data) - 4, len(data) - 1), ("bytes=9-5", 200, 0, len(data) - 1), ("bytes=0-1,5-6", 200, 0, len(data) - 1),
                                           ("bytes=-", 200, 0, len(data) - 1), ("pages=1-2", 200, 0, len(data) - 1)):
            got, headers, body = self.call("GET", raw, Cookie=ok["Cookie"], Range=asked)
            self.assertEqual((got, headers["accept-ranges"], int(headers["content-length"])), (status, "bytes", last - first + 1), asked)
            self.assertTrue(body == data[first:last + 1], asked)
            self.assertEqual(headers.get("content-range"), f"bytes {first}-{last}/{len(data)}" if status == 206 else None)
        for asked in ("bytes=3000000-", "bytes=-0"):
            got, headers, _ = self.call("GET", raw, Cookie=ok["Cookie"], Range=asked)
            self.assertEqual((got, headers["content-range"]), (416, "bytes */3000000"))
        self.assertEqual(self.call("GET", raw, Cookie=ok["Cookie"], Range="bytes=5-9", If_Range='"x"')[0], 200)
        status, headers, body = self.call("HEAD", raw, Cookie=ok["Cookie"], Range="bytes=5-9")
        self.assertEqual((status, headers["content-length"], body), (206, "5", b""))

    def upload(self, ok):
        """A file as the raw body: bigger than a JSON body may be, with the same checks; only on its own address."""
        def post(path, data, **extra):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
            conn.request("POST", path, body=data, headers={"Host": f"127.0.0.1:{self.port}", **{k.replace("_", "-"): v for k, v in ok.items()},
                                                           "Content-Type": "application/octet-stream", **extra})
            r = conn.getresponse()
            out = r.status, r.read()
            conn.close()
            return out
        data = os.urandom(3_000_000)
        status, body = post("/api/capture/upload?name=pic%20%C4%B1.JPG&target=private", data)
        self.assertEqual(status, 200, body[:200])
        self.assertEqual((self.brain / json.loads(body)["saved"]).read_bytes(), data)
        raw = "/api/files/raw?path=" + json.loads(body)["saved"]
        status, headers, got = self.call("GET", raw, Cookie=ok["Cookie"])  # and it opens on the web, as it was sent
        self.assertEqual((status, headers["content-type"], headers["x-content-type-options"], got), (200, "image/jpeg", "nosniff", data))
        gone = "/api/files/raw?name=notes/%C3%B6dev%20%232.pdf&from=notes/a.md"  # a link in a note to a file that is not there
        self.assertEqual(self.call("GET", gone, Cookie=ok["Cookie"])[0], 404)
        status, headers, _ = self.call("GET", gone, Cookie=ok["Cookie"], Sec_Fetch_Mode="navigate")  # opened in a tab: the page says so
        self.assertEqual((status, headers["location"]), (303, "/#files/notes/%C3%B6dev%20%232.pdf"))
        self.assertEqual(self.call("GET", raw)[0], 401)
        self.inParts(raw, data, ok)
        self.assertEqual(self.call("GET", raw, Cookie=ok["Cookie"], Sec_Fetch_Site="cross-site")[0], 403)
        self.assertEqual(post("/api/capture/upload?name=a.jpg", b"x", **{"X-Brain-CSRF": "bad"})[0], 403)
        self.assertEqual(post("/api/capture/upload?name=a.jpg", b"x", **{"Content-Type": "application/json"})[0], 415)
        self.assertEqual(post("/api/plans/add", b"x")[0], 415)
        piece = data[:parts.PIECE]
        status, body = post(f"/api/capture/part?id=file-from-page&at=0&size={len(data)}", piece)
        self.assertEqual((status, json.loads(body)), (200, {"have": len(piece)}))
        self.assertEqual(post("/api/capture/part?id=file-from-page&at=0&size=9", b"x", **{"X-Brain-CSRF": "bad"})[0], 403)
        self.assertEqual(post("/api/capture/part?id=file-from-page&at=0&size=9999999", b"x" * (parts.PIECE + 1))[0], 413)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)  # too big: refused before it is read
        conn.putrequest("POST", "/api/capture/upload?name=a", skip_host=True)
        for k, v in {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/octet-stream", "Content-Length": str(21 * 1024 * 1024)}.items():
            conn.putheader(k, v)
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 413)
        conn.close()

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
        self.assertEqual((manifest["name"], manifest["short_name"], "share_target" in manifest), ("Ali's <b>Brain</b>",) * 2 + (False,))  # the Share menu: only a server's page
        self.assertIn(b"<title>Ali&#x27;s &lt;b&gt;Brain&lt;/b&gt;</title>", self.call("GET", "/")[2])  # lock page
        self.assertEqual(json.loads(self.call("GET", "/api/status", Cookie=cookie)[2])["title"], "Ali's <b>Brain</b>")
        for name in PANELS:
            if name == "usage":
                continue  # reads ~/.claude logs; tested in-process with fixed data
            status, _, body = self.call("GET", f"/api/{name}?v=2", Cookie=cookie)
            self.assertEqual(status, 200, (name, body))
        origin = f"http://127.0.0.1:{self.port}"
        ok = {"Cookie": cookie, "Origin": origin, "X-Brain-CSRF": csrf}
        status, _, body = self.call("POST", "/api/plans/add", {"text": "from web"}, **ok)
        self.assertEqual(status, 200, body)
        today = f"{datetime.now():%Y-%m-%d}"
        self.assertIn("from web", (self.brain / "plans" / f"plan-{today}.md").read_text(encoding="utf-8"))
        self.assertEqual(self.call("POST", "/api/plans/add", {"text": "x"}, **{**ok, "X-Brain-CSRF": "bad"})[0], 403)
        self.upload(ok)
        self.assertEqual(self.call("POST", "/api/plans/add", {"text": "x"}, Cookie=cookie, X_Brain_CSRF=csrf)[0], 403)
        self.assertEqual(self.call("POST", "/api/plans/add", {"text": "x"}, **{**ok, "Origin": "http://evil.com"})[0], 403)
        self.assertEqual(self.call("POST", "/api/plans/add", {"text": "x"}, **{**ok, "Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.call("POST", "/api/review/nothing", {}, **ok)[0], 404)
        status, _, body = self.call("POST", "/api/notes/create", {"folder": "private"}, **ok)
        self.assertEqual(status, 200, body)
        note = json.loads(body)
        status, _, body = self.call("POST", "/api/notes/save", {"path": note["path"], "text": "new", "hash": note["hash"]}, **ok)
        self.assertEqual(status, 200, body)
        status, _, body = self.call("POST", "/api/notes/save", {"path": note["path"], "text": "x", "hash": note["hash"]}, **ok)
        self.assertEqual((status, json.loads(body)["error"]), (409, "changedMeanwhile"))
        self.assertEqual((self.brain / note["path"]).read_text(encoding="utf-8"), "new")
        self.assertRegex(note["path"], r"^private/private-\d{4}-\d\d-\d\d(-\d{4})?\.md$")
        status, _, body = self.call("POST", "/api/notes/create", {"folder": "inbox", "text": "hi"}, **ok)
        path = json.loads(body)["path"]
        self.assertEqual(status, 200, body)
        self.assertRegex(path, r"^inbox/note-\d{4}-\d\d-\d\d\.md$")
        self.assertEqual((self.brain / path).read_text(encoding="utf-8"), "hi")
        self.assertEqual(self.call("POST", "/api/notes/create", {"folder": "../x"}, **ok)[0], 403)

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
        for more in ("Content-Length: 30", "Transfer-Encoding: chunked"):  # a body nobody reads is not the next request
            sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
            sock.sendall(f"GET / HTTP/1.1\r\nHost: x\r\n{more}\r\n\r\nGET /hidden HTTP/1.1\r\nHost: x\r\n\r\n".encode())
            said = b""
            while piece := sock.recv(65536):
                said += piece
            sock.close()
            self.assertEqual((said.count(b"HTTP/1.1 "), said.count(b"Connection: close")), (1, 1), more)
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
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
        self.assertIn(b'"share_target"', self.web.manifest().body)

    def testLoginRedirectLoadsPage(self):
        nav = {"Cf_Access_Jwt_Assertion": "good", "Sec_Fetch_Site": "cross-site", "Sec_Fetch_Mode": "navigate"}
        status, page = self.call("GET", "/", **nav)
        self.assertEqual(status, 200)  # back from the Access login page
        self.assertRegex(page.decode(), r'<link rel="manifest"[^>]* crossorigin="use-credentials"')  # else the login answers it: no "Install app"
        fetch = {**nav, "Sec_Fetch_Mode": "cors"}
        self.assertEqual(self.call("GET", "/api/tasks", **fetch)[0], 403)  # another site's script
        self.assertEqual(self.call("POST", "/api/plans/add", {"text": "x"}, **nav)[0], 403)  # cross-site form post

    def testPostNeedsOriginAndUserCsrf(self):
        csrf = self.call("GET", "/api/status", Cf_Access_Jwt_Assertion="good")[1]["csrf"]
        ok = {"Cf_Access_Jwt_Assertion": "good", "Origin": "https://brain.example.com", "X_Brain_CSRF": csrf}
        self.assertEqual(self.call("POST", "/api/plans/add", {"text": "phone"}, **ok)[0], 200)
        self.assertEqual(self.call("POST", "/api/plans/add", {"text": "x"}, **{**ok, "Origin": "https://evil.com"})[0], 403)
        self.assertEqual(self.call("POST", "/api/plans/add", {"text": "x"}, **{**ok, "X_Brain_CSRF": "no"})[0], 403)
        self.assertEqual(self.call("POST", "/api/stop", {}, **ok)[0], 404)  # docker stops the container

    def testOddInputIsNoServerError(self):
        csrf = self.call("GET", "/api/status", Cf_Access_Jwt_Assertion="good")[1]["csrf"]
        ok = {"Cf_Access_Jwt_Assertion": "good", "Origin": "https://brain.example.com", "X_Brain_CSRF": csrf}
        for folder in ("nul", "a\nb" if os.name == "nt" else "CON", "x" * 300, "AGENTS.md"):
            status, body = self.call("POST", "/api/notes/create", {"folder": folder, "text": "x"}, **ok)
            self.assertIn(status, (400, 403, 404), (folder, body))
        status, body = self.call("POST", "/api/notes/create", {"text": "cut \ud83d emoji, whole \U0001f600"}, **ok)
        self.assertEqual(status, 200, body)
        self.assertEqual((self.brain / body["path"]).read_text(encoding="utf-8"), "cut \ufffd emoji, whole \U0001f600")
        if sys.platform == "linux":  # a name that is no UTF-8 must not take the whole list away
            (self.brain / "notes" / os.fsdecode(b"\xfd.md")).write_text("x")
            self.assertEqual(self.call("GET", "/api/files?path=notes", Cf_Access_Jwt_Assertion="good")[0], 200)

    def testReadOnlyWritesNothing(self):
        from web.app import UPLOAD, Web  # noqa: PLC0415
        from web.panels import PANELS  # noqa: PLC0415
        self.web = Web(self.store, "0", readOnly=True, access=FakeAccess(), port=7373)
        self.assertTrue(self.call("GET", "/api/status", Cf_Access_Jwt_Assertion="good")[1]["readOnly"])
        ok = {"Cf_Access_Jwt_Assertion": "good", "Origin": "https://brain.example.com", "X_Brain_CSRF": self.web.csrfFor("me@example.com")}
        for name, panel in PANELS.items():
            for action in set(panel.ACTIONS) - getattr(panel, "READS", set()):
                with mock.patch.dict(panel.ACTIONS, {action: lambda store, body: self.fail("it ran")}):
                    raw = {"Content-Type": "application/octet-stream"} if UPLOAD.match(f"/api/{name}/{action}") else {}
                    status, body = self.call("POST", f"/api/{name}/{action}", {}, **ok, **raw)
                self.assertEqual((status, body.get("error")), (403, "readOnly"), f"{name}/{action}")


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

    def testBracketsThousandsDeep(self):
        self.assertIsNone(self.who(b64url(b"[" * 100000 + b"]" * 100000) + ".e30.AA"))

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

class TestSentTwice(Brain):
    """A phone that lost the answer sends again, with the same id: one note, one item."""

    def testIdsWrittenAtOnce(self):
        ids = [f"{n:08d}" for n in range(24)]
        jobs = [threading.Thread(target=once.done, args=(self.store, i, "x")) for i in ids]
        [j.start() for j in jobs], [j.join() for j in jobs]
        self.assertEqual(sorted(once.read(self.store)), ids)

    def testKeptForWeeks(self):
        """A device away for days, while the others write: its last id is still known; so are the ids of an older version."""
        folder = control.stateDir(self.brain)
        folder.mkdir(parents=True)
        (folder / once.OLD).write_text(json.dumps({"00000000-old": "notes/a.md"}), encoding="utf-8")
        self.assertEqual(once.before(self.store, "00000000-old"), "notes/a.md")
        once.done(self.store, "00000000-new", "x")
        self.assertFalse((folder / once.OLD).exists())
        with open(folder / once.FILE, "a", encoding="utf-8") as f:
            f.write('["11111111", "cut sho')  # the power went
        for n in range(1500):
            once.done(self.store, f"{n:08d}-more", "")
        once.KNOWN.clear()  # the server started again
        self.assertEqual([once.before(self.store, i) for i in ("00000000-old", "00000000-new", "00001499-more", "11111111")], ["notes/a.md", "x", "", None])
        with mock.patch.object(once, "KEEP", 100):
            once.done(self.store, "00000000-last", "y")
            once.KNOWN.clear()
            self.assertEqual((len(once.read(self.store)), once.before(self.store, "00000000-last")), (100, "y"))

    def setUp(self):
        super().setUp()
        self.addCleanup(shutil.rmtree, control.stateDir(self.brain.resolve()), True)

    def testCapture(self):
        for target in ("inbox", "private"):
            body = {"text": f"zz thought for {target}", "note": "", "target": target, "id": f"11111111-{target}"}
            first, second = capturePanel.add(self.store, body), capturePanel.add(self.store, body)
            self.assertEqual(first["saved"], second["saved"])
            hits = [p for p in self.brain.rglob("*.md") if f"zz thought for {target}" in p.read_text(encoding="utf-8")]
            self.assertEqual(len(hits), 1)
        other = capturePanel.add(self.store, {**body, "id": "22222222-private"})
        self.assertNotEqual(other["saved"], second["saved"])

    def testNoteItemAndTask(self):
        first = notes.create(self.store, {"folder": "notes", "text": "Mi", "id": "33333333"})
        (self.brain / first["path"]).write_text("Milk", encoding="utf-8")
        again = notes.create(self.store, {"folder": "notes", "text": "Mi", "id": "33333333"})
        self.assertEqual((again["path"], again["text"]), (first["path"], "Milk"))
        (self.brain / first["path"]).unlink()  # deleted since: the text is not lost
        self.assertEqual(notes.create(self.store, {"folder": "notes", "text": "Mi", "id": "33333333"})["text"], "Mi")
        for _ in range(2):
            days = plans.add(self.store, {"text": "buy milk", "id": "44444444"})["days"]
            found = tasks.addTask(self.store, {"title": "big job", "id": "55555555"})["tasks"]
        self.assertEqual([i["text"] for i in days[0]["items"]], ["buy milk"])
        self.assertEqual([x["title"] for x in found], ["big job"])

    def testFiles(self):
        for action, folder in ((files.attach, "attachments"), (capturePanel.upload, "inbox/.raw"), (capturePanel.upload, "private/inbox")):
            body = {"name": "a.png", "bytes": b"\x89PNG", "target": folder.split("/")[0], "id": f"66666666-{folder.replace('/', '-').replace('.', '')}"}
            before = {p for p in self.brain.rglob("*") if p.is_file()}
            first, second = action(self.store, body), action(self.store, body)
            self.assertEqual(first, second)
            made = [p for p in self.brain.rglob("*.png") if p not in before]
            self.assertEqual(len(made), 1, folder)

    def testServerFilesAreOnlyText(self):  # a text that is a path on the server must not bring that file
        secret = Path(self.tmp.name) / "serverSecret.txt"
        secret.write_text("zzSecret", encoding="utf-8")
        capturePanel.add(self.store, {"text": str(secret), "target": "inbox"})
        self.assertFalse([p for p in self.brain.rglob("*") if p.is_file() and b"zzSecret" in p.read_bytes()])
        self.assertTrue([p for p in (self.brain / "inbox").glob("*.md") if "serverSecret" in p.read_text(encoding="utf-8")])

    def testSlowActionLeavesTheOthersFree(self):
        from web import panels as registry  # noqa: PLC0415
        from web.app import Request, Web  # noqa: PLC0415
        web = Web(self.store, "0", access=FakeAccess(), port=7373)
        seen = []

        def slow(store, body):
            seen.append(web.writing.acquire(timeout=2))  # as another request would
            web.writing.release()
            return {}
        base = {"Host": FakeAccess.host, "Origin": "https://" + FakeAccess.host, "Content-Type": "application/json", "Content-Length": "2",
                "Cf-Access-Jwt-Assertion": "good", "X-Brain-CSRF": web.csrfFor("me@example.com")}
        with mock.patch.dict(registry.PANELS["sync"].ACTIONS, {"now": slow}):
            r = web.handle(Request("POST", "/api/sync/now", headers(**base), lambda n: b"{}"))
        self.assertEqual((r.status, seen), (200, [True]), r.body)
        with mock.patch.dict(registry.PANELS["plans"].ACTIONS, {"add": lambda store, body: seen.append(web.writing.locked()) or {}}):
            web.handle(Request("POST", "/api/plans/add", headers(**base), lambda n: b"{}"))
            with web.writing:  # a write that takes long: reading does not wait for it
                web.handle(Request("GET", "/api/plans", headers(**base)))
        self.assertEqual(seen, [True, True])
        self.assertFalse(web.writing.locked())

    def testNoteInTurkishCodePageAndCrlf(self):
        file = self.brain / "notes" / "old.md"
        file.parent.mkdir(exist_ok=True)
        file.write_bytes("---\r\ntags: a\r\n---\r\n\u015feker\r\n".encode("cp1254"))
        n = notes.note(self.store, "notes/old.md")
        self.assertEqual(n["text"], "---\ntags: a\n---\n\u015feker\n")
        saved = notes.save(self.store, {"path": n["path"], "text": n["text"] + "x\n", "hash": n["hash"]})
        self.assertEqual(file.read_text(encoding="utf-8"), "---\ntags: a\n---\n\u015feker\nx\n")
        self.assertNotEqual(saved["hash"], n["hash"])

    def testLineSeparatorInAPlanItem(self):  # U+2028 is no line end for the writers
        self.write("plans/plan-2026-12-16.md", "# d\n\n## Plan\n- [ ] one\u2028still one\n- [ ] two\n")
        items = plans.data(self.store, {})["days"][0]["items"]
        plans.setDone(self.store, {"day": "2026-12-16", "line": items[1]["line"], "text": "two", "done": True})
        self.assertIn("- [x] two", (self.brain / "plans/plan-2026-12-16.md").read_text(encoding="utf-8"))

    def testCaptureAndUploadCanBeUndone(self):
        from undo import journal  # noqa: PLC0415
        with mock.patch.object(journal, "WRITER", "web"):
            capturePanel.add(self.store, {"text": "a thought"})
            capturePanel.upload(self.store, {"name": "a.pdf", "bytes": b"x"})
        s = journal.find(self.brain.resolve(), f"{datetime.now():%Y%m%d}")
        self.assertEqual(len(s["files"]), 3)
        journal.apply(self.brain.resolve(), s, journal.plan(self.brain.resolve(), s))
        self.assertEqual([p.name for p in (self.brain / "inbox").iterdir() if p.is_file() and p.name != ".gitkeep"], [])

    def testMoveOpenItemsToTomorrow(self):
        self.write("plans/plan-2026-12-16.md", "# d\n\n## Plan\n- [ ] one\n  note\n- [x] done\n- [ ] two\n- [ ] two\n")
        self.write("plans/plan-2026-12-17.md", "# d\n\n## Plan\n- [ ] zero\n")
        out = plans.moveOpen(self.store, {"day": "2026-12-16", "newDay": "2026-12-17"})
        days = {d["day"]: [(i["text"], i["notes"]) for i in d["items"]] for d in out["days"]}
        self.assertEqual(out["moved"], 3)
        self.assertEqual(days["2026-12-16"], [("done", "")])
        self.assertEqual(days["2026-12-17"], [("zero", ""), ("one", "note"), ("two", ""), ("two", "")])
        with self.assertRaises(PanelError):
            plans.moveOpen(self.store, {"day": "2026-12-16", "newDay": "2026-12-16"})


class TestLater(Brain):
    """Changes made on a page without a connection, sent hours later: done once, on the version they were made on."""

    def setUp(self):
        super().setUp()
        self.addCleanup(shutil.rmtree, control.stateDir(self.brain.resolve()), True)
        from web.app import Web  # noqa: PLC0415
        self.web = Web(self.store, "0", access=FakeAccess(), port=7373)

    def post(self, where, body):
        from web.app import Request  # noqa: PLC0415
        data = json.dumps(body).encode()
        r = self.web.handle(Request("POST", f"/api/{where}", headers(Host="brain.example.com", Content_Type="application/json", Content_Length=str(len(data)),
            Cf_Access_Jwt_Assertion="good", Origin="https://brain.example.com", X_Brain_CSRF=self.web.csrfFor("me@example.com")), lambda n: data[:n]))
        return r.status, json.loads(r.body)

    def testTaskChangedTwice(self):
        _, first = self.post("tasks/addTask", {"op": "aaaaaaaa-1", "id": "aaaaaaaa-1", "title": "job"})
        made = first["made"]
        _, second = self.post("tasks/editTask", {"op": "aaaaaaaa-2", **made, "due": "2026-12-20"})
        self.assertNotEqual(second["made"]["hash"], made["hash"])
        status, lost = self.post("tasks/editTask", {"op": "aaaaaaaa-2", **made, "due": "2026-12-20"})  # its answer was lost
        self.assertEqual((status, lost["made"], lost["again"]), (200, second["made"], True))
        self.assertEqual(self.post("tasks/moveTask", {"op": "aaaaaaaa-3", **made, "status": "done"})[0], 409)  # made on another version
        status, third = self.post("tasks/moveTask", {"op": "aaaaaaaa-3", **second["made"], "status": "done"})
        self.assertEqual((status, third["tasks"][0]["status"]), (200, "done"))
        _, gone = self.post("tasks/trashTask", {"op": "aaaaaaaa-4", **third["made"]})
        self.assertEqual(self.post("tasks/trashTask", {"op": "aaaaaaaa-4", **third["made"]})[1]["trashed"], gone["trashed"])

    def testPlanItemChangedBeforeItWasSent(self):
        day = f"{NOW:%Y-%m-%d}"
        self.write(f"plans/plan-{day}.md", "## Plan\n- [ ] milk\n")
        self.post("plans/add", {"op": "bbbbbbbb-1", "id": "bbbbbbbb-1", "text": "milk", "day": day})  # a twin
        change = {"day": day, "line": -1, "text": "milk"}
        for _ in range(2):
            self.assertEqual(self.post("plans/setDone", {"op": "bbbbbbbb-2", "id": "bbbbbbbb-2", "of": "bbbbbbbb-1", **change, "done": True})[0], 200)
        self.assertEqual(self.post("plans/editItem", {"op": "bbbbbbbb-3", "id": "bbbbbbbb-3", "of": "bbbbbbbb-2", **change, "newText": "oat milk", "notes": "2 l"})[0], 200)
        self.assertEqual(self.store.read(f"plans/plan-{day}.md"), "## Plan\n- [ ] milk\n- [x] oat milk\n  2 l\n")
        self.write(f"plans/plan-{day}.md", "## Plan\n- [x] oat milk\n  3 l, and bread\n")
        gone = {"op": "bbbbbbbb-4", "id": "bbbbbbbb-4", "of": "bbbbbbbb-3", **change, "text": "oat milk", "wasNotes": "2 l"}
        self.assertEqual(self.post("plans/deleteItem", gone)[0], 409)  # somebody wrote under it
        self.assertEqual(self.post("plans/setDone", {**gone, "op": "bbbbbbbb-5", "id": "bbbbbbbb-5", "done": False})[0], 200)
        self.assertIn("- [ ] oat milk\n  3 l, and bread", self.store.read(f"plans/plan-{day}.md"))

    def testNotesThePageNeverSaw(self):
        """Ticked without a connection, while somebody wrote under the item: what the page does on that tick knows the old notes."""
        day = f"{NOW:%Y-%m-%d}"
        on = {"day": day, "line": 1, "text": "milk"}
        for n, (action, more) in enumerate((("editItem", {"notes": "mine"}), ("deleteItem", {}), ("promote", {"title": "milk", "notes": "old"}))):
            self.write(f"plans/plan-{day}.md", "## Plan\n- [ ] milk\n  old\n  and new\n")
            self.assertEqual(self.post("plans/setDone", {"op": f"eeeeeee{n}-1", "id": f"eeeeeee{n}-1", **on, "done": True})[0], 200)
            before = f"eeeeeee{n}-1"
            body = {"op": f"eeeeeee{n}-2", "id": f"eeeeeee{n}-2", "of": before, "itemId": before, **on, **more, "wasNotes": "old"}
            self.assertEqual(self.post(f"plans/{action}", body)[0], 409, action)
            self.assertIn("and new", self.store.read(f"plans/plan-{day}.md"))
            self.assertEqual(self.post(f"plans/{action}", {**body, "wasNotes": "old\nand new"})[0], 200, action)
        self.write(f"plans/plan-{day}.md", "## Plan\n- [ ] milk\n")  # the page's own notes, written in another form: no conflict with oneself
        self.post("plans/editItem", {"op": "ffffffff-1", "id": "ffffffff-1", **on, "wasNotes": "", "notes": "a\n\n  b"})
        self.post("plans/setDone", {"op": "ffffffff-2", "id": "ffffffff-2", "of": "ffffffff-1", **on, "done": True})
        self.assertEqual(self.post("plans/editItem", {"op": "ffffffff-3", "id": "ffffffff-3", "of": "ffffffff-2", **on, "wasNotes": "a\n\n  b", "notes": "c"})[0], 200)

    def testItemMadeATaskAndEdited(self):
        day = f"{NOW:%Y-%m-%d}"
        self.post("plans/add", {"op": "cccccccc-1", "id": "cccccccc-1", "text": "site", "day": day})
        _, out = self.post("plans/promote", {"op": "cccccccc-2", "id": "cccccccc-2", "itemId": "cccccccc-1", "day": day, "line": -1, "text": "site"})
        self.assertEqual(self.post("tasks/editTask", {"op": "cccccccc-3", **out["made"], "notes": "n"})[1]["tasks"][0]["description"], "n")

    def testDeletedLaterOnlyIfUnchanged(self):
        self.write("notes/a.md", "one\n")
        old = notes.data(self.store, {"path": "notes/a.md"})["hash"]
        self.write("notes/a.md", "two\n")
        self.assertEqual(self.post("notes/trash", {"op": "dddddddd-1", "path": "notes/a.md", "hash": old})[0], 409)
        self.assertEqual(self.post("files/trash", {"op": "dddddddd-2", "path": "notes/a.md", "content": files.contentHash(b"one\n")})[0], 409)
        self.assertTrue((self.brain / "notes/a.md").is_file())
        now = notes.data(self.store, {"path": "notes/a.md"})["hash"]
        _, out = self.post("notes/trash", {"op": "dddddddd-3", "path": "notes/a.md", "hash": now})
        status, again = self.post("notes/trash", {"op": "dddddddd-3", "path": "notes/a.md", "hash": now})
        self.assertEqual((status, again["trashed"]), (200, out["trashed"]))
        for _ in range(2):
            self.assertEqual(self.post("trash/restore", {"op": "dddddddd-4", "id": out["trashed"]})[1]["restored"], "notes/a.md")

    def testPictureKeepsTheNameTheNoteHas(self):
        name = "image-2026-12-16-101010-ab12.png"
        self.assertEqual(files.attach(self.store, {"name": "x.png", "bytes": b"1", "as": name})["name"], name)
        self.assertEqual(files.attach(self.store, {"name": "x.png", "bytes": b"2", "as": name})["name"], name[:-4] + "-2.png")
        for bad in ("../../AGENTS.md", "image.png", "image-2026-12-16-101010-ab12.pdf"):
            self.assertRegex(files.attach(self.store, {"name": "x.png", "bytes": b"3", "as": bad})["name"], r"^image-2026-12-16-103000(-\d)?\.png$")


class TestKeptPage(unittest.TestCase):
    def testTheWorkerKeepsAllThatThePageNeeds(self):
        """Without a connection the page opens from what sw.js kept; the styles were missing there once."""
        static = Path(plans.__file__).resolve().parents[1] / "static"
        page, worker = (static / "index.html").read_text("utf-8"), (static / "sw.js").read_text("utf-8")
        kept = json.loads(re.search(r"FILES=(\[.*?\]);", worker)[1])
        needs = re.findall(r'(?:src|href)="(/assets/[^"]+)"', page)
        self.assertTrue(any(f.endswith(".css") for f in needs))
        self.assertEqual([f for f in needs if f not in kept], [])


class TestPlanTrees(Brain):
    """Items under items, code blocks, other sections, files written on Windows."""
    DAY, NEXT = "2026-12-16", "2026-12-17"

    def plan(self, text, day=DAY):
        return self.write(f"plans/plan-{day}.md", text)

    def text(self, day=DAY):
        return (self.brain / f"plans/plan-{day}.md").read_bytes().decode()

    def items(self, day=DAY):
        return next(([(i["text"], i["done"], i["notes"]) for i in d["items"]] for d in plans.data(self.store, {})["days"] if d["day"] == day), [])

    def moveRest(self):
        return plans.moveOpen(self.store, {"day": self.DAY, "newDay": self.NEXT})["moved"]

    def testMovedOnceAlthoughTheOldDayWasHeld(self):
        """The new day is written, the old one is held by another program: sent again, it is only taken out there."""
        update = self.store.update
        for action, body, left in ((plans.editItem, {"line": 1, "text": "milk"}, ["bread", "tea"]), (plans.moveOpen, {}, ["tea"])):
            self.plan("## Plan\n- [ ] milk\n  2 l\n- [ ] bread\n")
            self.plan("## Plan\n", self.NEXT)
            sent = {"id": f"abababab-{len(left)}", "day": self.DAY, "newDay": self.NEXT, **body}

            def held(rel, *rest):
                if self.DAY in rel:
                    raise PanelError(503, "busy")
                return update(rel, *rest)
            for _ in range(3):
                with mock.patch.object(self.store, "update", held), self.assertRaises(PanelError):
                    action(self.store, dict(sent))
            self.plan(self.text() + "- [ ] tea\n")  # added meanwhile: it was not moved, so it stays
            action(self.store, dict(sent))
            self.assertEqual([i[0] for i in self.items()], left)
            self.assertEqual(self.text(self.NEXT).count("milk"), 1)

    def testOnlyWhatWasMovedGoes(self):
        """The item changed, or another one with its text is there, before the old day could be written: nothing of that is lost."""
        update = self.store.update

        def held(rel, *rest):
            if self.DAY in rel:
                raise PanelError(503, "busy")
            return update(rel, *rest)
        for n, (before, after) in enumerate((("- [ ] call\n  2 l\n", "- [ ] call\n  2 l\n  an agent wrote this\n  - [ ] and this\n"),
                                             ("- [ ] call\n  Ali\n- [ ] call\n  Veli\n", "- [ ] call\n  Veli\n"))):
            self.plan("## Plan\n" + before)
            self.plan("## Plan\n", self.NEXT)
            sent = {"id": f"cdcdcdcd-{n}", "day": self.DAY, "newDay": self.NEXT, "line": 1, "text": "call"}
            with mock.patch.object(self.store, "update", held), self.assertRaises(PanelError):
                plans.editItem(self.store, dict(sent))
            self.plan("## Plan\n" + after)
            plans.editItem(self.store, dict(sent))
            self.assertEqual(self.text(), "## Plan\n" + after)
            self.assertEqual(self.text(self.NEXT), "## Plan\n" + before.split("- [ ] call\n  Veli")[0])

    def testTwinWithNewNotesIsNotGuessed(self):
        self.plan("## Plan\n- [ ] call\n  written since\n- [ ] call\n")
        with self.assertRaises(PanelError) as e:
            plans.setDone(self.store, {"day": self.DAY, "line": 1, "text": "call", "seen": "", "done": True})
        self.assertEqual(e.exception.status, 409)

    def testSameTextToldApartByItsNotes(self):
        self.plan("## Plan\n- [ ] call\n  Ali\n- [ ] call\n  Veli\n")
        plans.setDone(self.store, {"day": self.DAY, "line": 3, "text": "call", "seen": "Ali", "done": True})
        self.assertEqual(self.items(), [("call", True, "Ali"), ("call", False, "Veli")])

    def testRestToTomorrow(self):
        self.plan("# d\n\n- [ ] above\n\n## Plan\n- [ ] trip\n  by train\n  - [x] ticket\n  - [ ] hotel\n    - [ ] call\n- [x] house\n  - [x] roof\n"
                  "  - [ ] door\n    blue\n- Morning\n  - [ ] run\n- Evening\n  - [ ] read\n  - [x] cook\n\n  ```\n  - [ ] example\n  ```\n- text\n\n"
                  "## Notes\n- [ ] an idea\n")
        self.plan("# n\n\n## Plan\n- [ ]\n\n## Notes\n", self.NEXT)
        self.assertEqual(self.moveRest(), 6)
        self.assertEqual(self.text(), "# d\n\n- [ ] above\n\n## Plan\n- [x] house\n  - [x] roof\n- Evening\n  - [x] cook\n\n  ```\n  - [ ] example\n  ```\n"
                                      "- text\n\n## Notes\n- [ ] an idea\n")
        self.assertEqual(self.text(self.NEXT), "# n\n\n## Plan\n- [ ] trip\n  by train\n  - [x] ticket\n  - [ ] hotel\n    - [ ] call\n- house\n  - [ ] door\n"
                                               "    blue\n- Morning\n  - [ ] run\n- Evening\n  - [ ] read\n\n## Notes\n")
        self.assertEqual(self.moveRest(), 0)
        day = plans.data(self.store, {})["days"][0]
        self.assertEqual((day["rest"], day["open"]), (False, 2))  # "above" and "an idea" are open but not of the Plan

    def testNoteAfterCodeStaysWhole(self):
        self.plan("## Plan\n- [ ] a\n  ```\n  - [ ] in code\nnot indented\n  ```\n- [ ] b\n")
        self.assertEqual([i[0] for i in self.items()], ["a", "b"])
        self.assertEqual(self.moveRest(), 2)
        self.assertEqual(self.text(), "## Plan\n")

    def testCrlf(self):
        path = self.plan("\ufeff# d\r\n\r\n## Plan\r\n- [ ] a\r\n\r\n## Notes\r\n")
        plans.add(self.store, {"text": "b", "day": self.DAY})
        self.assertEqual(path.read_bytes(), "\ufeff# d\r\n\r\n## Plan\r\n- [ ] a\r\n- [ ] b\r\n\r\n## Notes\r\n".encode())

    def testParentLeavesItsChildren(self):
        """Deleted, moved away or made a task: what stands under an item is not lost and hangs under no other one."""
        self.plan("## Plan\n- [ ] first\n- [ ] second\n  note\n  - [ ] child\n    - [ ] deep\n- [ ] third\n")
        out = plans.deleteItem(self.store, {"day": self.DAY, "line": 2, "text": "second"})
        self.assertEqual(self.text(), "## Plan\n- [ ] first\n- [ ] child\n  - [ ] deep\n- [ ] third\n")
        trashPanel.restore(self.store, {"id": out["trashed"]})
        self.assertEqual(self.text(), "## Plan\n- [ ] first\n- [ ] second\n  note\n- [ ] child\n  - [ ] deep\n- [ ] third\n")
        plans.editItem(self.store, {"day": self.DAY, "line": 4, "text": "child", "newDay": self.NEXT})
        self.assertEqual((self.items()[-1][0], [i[0] for i in self.items(self.NEXT)]), ("third", ["child", "deep"]))

    def testRestoredOnlyIntoThePlan(self):
        """The plan went on without it: its old line is somebody else's place now."""
        self.plan("## Plan\n- [ ] one\n- [ ] two\n- [ ] four\n\n## Notes\nfirst\nsecond\nthird\n")
        out = plans.deleteItem(self.store, {"day": self.DAY, "line": 3, "text": "four"})
        self.moveRest()
        trashPanel.restore(self.store, {"id": out["trashed"]})
        self.assertEqual(self.text(), "## Plan\n- [ ] four\n\n## Notes\nfirst\nsecond\nthird\n")

    def testRestoredUnderItsOwnItemOnly(self):
        plan = "## Plan\n- [ ] shopping\n- [ ] trip\n  - [ ] ticket\n  - [ ] hotel\n    late check-in\n- [ ] bank\n"
        self.plan(plan)
        hotel = {"day": self.DAY, "line": 4, "text": "hotel"}
        out = plans.deleteItem(self.store, hotel)
        plans.setDone(self.store, {"day": self.DAY, "line": 2, "text": "trip", "done": True})
        trashPanel.restore(self.store, {"id": out["trashed"]})
        self.assertEqual(self.text(), plan.replace("- [ ] trip", "- [x] trip"))  # still the same item
        out = plans.deleteItem(self.store, hotel)
        plans.deleteItem(self.store, {"day": self.DAY, "line": 3, "text": "ticket"})
        plans.editItem(self.store, {"day": self.DAY, "line": 2, "text": "trip", "newDay": self.NEXT})
        trashPanel.restore(self.store, {"id": out["trashed"]})
        self.assertEqual(self.text(), "## Plan\n- [ ] shopping\n- [ ] bank\n- [ ] hotel\n  late check-in\n")

    def testBoxInCodeStaysAsTyped(self):
        self.plan("## Plan\n- [ ] a\n")
        shown = "```\n- [ ] in code\n```"
        for _ in range(2):
            plans.editItem(self.store, {"day": self.DAY, "line": 1, "text": "a", "notes": shown})
        self.assertEqual((self.items(), self.text()), ([("a", False, shown)], "## Plan\n- [ ] a\n  ```\n  - [ ] in code\n  ```\n"))

    def testOpenFenceInANoteTakesNoOtherItem(self):
        self.plan("## Plan\n- [ ] deploy\n- [ ] call Ali\n- [ ] restart\n")
        plans.editItem(self.store, {"day": self.DAY, "line": 1, "text": "deploy", "notes": "```\nnpm run deploy"})
        plans.editItem(self.store, {"day": self.DAY, "line": 6, "text": "restart", "notes": "```\nnpm restart\n```"})
        self.assertEqual([x[0] for x in self.items()], ["deploy", "call Ali", "restart"])
        self.assertIn("- [ ] deploy\n  ```\n  npm run deploy\n  ```\n- [ ] call Ali\n", self.text())

    def testCapturedMarkdownFileWaitsOnce(self):
        from context import build  # noqa: PLC0415
        from doctor import doctor  # noqa: PLC0415
        from web.panels import review  # noqa: PLC0415
        self.write("inbox/capture-2026-12-16.md", "---\ntype: capture\ncaptured: 2026-12-16 09:00\nwhy: " + "çok " * 200 +
                   "\nfile: lecture.md\nstatus: new\n---\n# lecture\n\n## Also captured\n\n- [[week 2.md]] (from `C:/x/week 2.md`)\n- see [[own.md]]\n")
        self.write("inbox/lecture.md", "# lecture\n")
        self.write("inbox/week 2.md", "# lecture 2\n")
        self.write("inbox/own.md", "own\n")
        self.assertEqual(sorted(i["path"] for i in review.inbox(self.store)), ["inbox/capture-2026-12-16.md", "inbox/own.md"])
        self.assertIn("inbox: 2 waiting", build.inboxLine(self.brain, self.store.today()))
        self.assertTrue(any("inbox: 2 waiting" in i["message"] for i in doctor.collect(self.brain)))

    def testHeldPlanLeavesTheOtherDays(self):
        from doctor import status  # noqa: PLC0415
        self.plan("## Plan\n- [ ] today\n")
        self.plan("## Plan\n- [ ] next\n", self.NEXT)
        real = self.store.read

        def read(rel):
            if self.NEXT in rel:
                raise PermissionError(13, "in use")
            return real(rel)
        with mock.patch.object(type(self.store), "read", lambda _, rel: read(rel)):
            days = plans.data(self.store, {})["days"]
        self.assertEqual([(d["day"], len(d["items"]), d.get("busy", False)) for d in days], [(self.DAY, 1, False), (self.NEXT, 0, True)])
        for day in (self.NEXT, "2026-10-01"):  # and one far too big for a note, or an old one
            self.plan("- [ ] x\n" * 300_000, day)
        self.assertEqual([len(d["items"]) for d in plans.data(self.store, {})["days"]], [1, 0])
        out = plans.deleteItem(self.store, {"day": self.DAY, "line": 1, "text": "today"})
        with mock.patch.object(trashPanel.trash.fsUtil, "readNote", side_effect=PermissionError(13, "in use")):
            self.assertEqual([i["id"] for i in trashPanel.data(self.store, {})["items"]], [out["trashed"]])
        self.assertIn("today", status.plan(self.brain))

    def testPlanHeadingInCode(self):
        self.plan("# d\n```\n## Plan\n```\n\n## Plan\n- [ ] a\n")
        plans.add(self.store, {"text": "b", "day": self.DAY})
        self.assertEqual(self.text(), "# d\n```\n## Plan\n```\n\n## Plan\n- [ ] a\n- [ ] b\n")

    def testNotesKeepTheirShape(self):
        self.plan("## Plan\n- [ ] a\n")
        shown = "list:\n- one\n  - under one\n- [ ] typed box"
        plans.editItem(self.store, {"day": self.DAY, "line": 1, "text": "a", "notes": shown})
        self.assertEqual(self.items(), [("a", False, shown)])
        plans.editItem(self.store, {"day": self.DAY, "line": 1, "text": "a", "newText": "b", "notes": shown})
        self.assertEqual(self.items(), [("b", False, shown)])

    def testAddWithNotes(self):
        """A quick add that could not be sent waits with everything typed into its form."""
        plans.add(self.store, {"text": "a", "day": self.DAY, "notes": "one\n  two", "done": True})
        plans.add(self.store, {"text": "b", "day": self.DAY})
        self.assertEqual(self.items(), [("a", True, "one\n  two"), ("b", False, "")])

    def testLineMovedMeanwhile(self):
        """An item above came or went: the one with the text the page showed is still meant, unless two have it."""
        self.plan("## Plan\n- [ ] new\n- [ ] a\n- [ ] twin\n- [ ] twin\n")
        plans.setDone(self.store, {"day": self.DAY, "line": 1, "text": "a", "done": True})
        self.assertEqual([i[:2] for i in self.items()], [("new", False), ("a", True), ("twin", False), ("twin", False)])
        for body in ({"line": 1, "text": "twin"}, {"line": 1, "text": "gone"}):
            with self.assertRaises(PanelError) as e:
                plans.setDone(self.store, {"day": self.DAY, "done": True, **body})
            self.assertEqual(e.exception.status, 409)
        plans.setDone(self.store, {"day": self.DAY, "line": 4, "text": "twin", "done": True})
        self.assertEqual([i[1] for i in self.items()], [False, True, False, True])

    def testSentAgainBecauseTheAnswerWasLost(self):
        """The page still shows the item as it was before; every Save under the same id means the same item."""
        self.plan("## Plan\n- [ ] buy milk\n  old\n- [ ] b\n")
        was = {"id": "11111111-aaaa", "day": self.DAY, "line": 1, "text": "buy milk", "wasNotes": "old"}
        for _ in range(2):
            plans.editItem(self.store, {**was, "newText": "buy bread", "notes": "old", "newDay": self.NEXT, "done": False})
        self.assertEqual((self.items(), self.items(self.NEXT)), ([("b", False, "")], [("buy bread", False, "old")]))
        plans.editItem(self.store, {**was, "newText": "buy both", "notes": "new", "newDay": self.DAY, "done": True})  # typed on
        self.assertEqual((self.items(), self.items(self.NEXT)), ([("b", False, ""), ("buy both", True, "new")], []))
        self.plan("## Plan\n- [ ] b\n- [ ] buy both\n  somebody else\n")
        with self.assertRaises(PanelError) as e:
            plans.editItem(self.store, {**was, "newText": "buy all", "notes": "mine", "newDay": self.DAY, "done": True})
        self.assertEqual(e.exception.status, 409)
        self.write("projects/shop/shop.md", "# Shop\n")
        task = {"id": "22222222-bbbb", "itemId": was["id"], "day": self.DAY, "line": 1, "text": "buy milk", "title": "Buy it", "notes": "n"}
        made = [plans.promote(self.store, {**task, "title": title, "project": project})["task"]
                for title, project in (("Buy it", ""), ("Buy it all", ""), ("Buy it all", "shop"), ("Buy it all", "shop"))]
        self.assertEqual(self.items(), [("b", False, "")])
        found = tasks.data(self.store, {})["tasks"]
        self.assertEqual([(x["title"], x["description"], x["path"]) for x in found], [("Buy it all", "n", made[-1])])
        self.assertTrue(made[-1].startswith("projects/shop/"))

    def testMovedAndSentAgainNextToATwin(self):
        """The other day has an item of the same words: the one that came is meant."""
        self.plan("## Plan\n- [ ] x\n- [ ] call Ali\n")
        plans.add(self.store, {"day": self.NEXT, "text": "call Ali"})
        body = {"id": "44444444-dddd", "day": self.DAY, "line": 2, "text": "call Ali", "newDay": self.NEXT}
        plans.editItem(self.store, body)
        plans.editItem(self.store, {**body, "newText": "call Ali at 5", "done": True})
        self.assertEqual((self.items(), self.items(self.NEXT)), ([("x", False, "")], [("call Ali", False, ""), ("call Ali at 5", True, "")]))
        self.plan("## Plan\n- [ ] milk\n")
        self.plan("## Plan\n- [ ] b\n\n## Notes\n- [ ] milk\n", self.NEXT)
        body = {"id": "55555555-eeee", "day": self.DAY, "line": 1, "text": "milk", "newDay": self.NEXT}
        plans.editItem(self.store, body)
        plans.editItem(self.store, {**body, "newText": "oat milk"})
        self.assertIn("## Plan\n- [ ] b\n- [ ] oat milk\n\n## Notes\n- [ ] milk\n", self.store.read(f"plans/plan-{self.NEXT}.md"))
        for n, before in enumerate(("## Plan\n- [ ] milk", "- [ ] milk")):  # no line end at the end of the file
            self.plan("## Plan\n- [ ] milk\n")
            self.plan(before, self.NEXT)
            body = {"id": f"66666666-fff{n}", "day": self.DAY, "line": 1, "text": "milk", "newDay": self.NEXT}
            plans.editItem(self.store, body)
            plans.editItem(self.store, {**body, "newText": "oat milk"})
            self.assertEqual(self.store.read(f"plans/plan-{self.NEXT}.md").strip().split("- [ ] ")[1:], ["milk\n" + "\n## Plan\n" * n, "oat milk"])

    def testFilesWithWindowsLineEnds(self):
        """Notepad and PowerShell write CRLF: a plan got a second `## Plan`, diary sessions were not shown, code became links."""
        self.write("templates/plans.md", "# {{date}}\r\n\r\n## Plan\r\n- [ ] \r\n\r\n## Notes\r\n")
        plans.add(self.store, {"text": "milk", "day": self.NEXT})
        self.assertEqual(self.store.read(f"plans/plan-{self.NEXT}.md").count("## Plan"), 1)
        self.write(f"diary/diary-{self.DAY}.md", "# x\r\n\r\n## Sessions\r\n### 09:00 one\r\n- a\r\n```\r\n### no session\r\n```\r\n### 10:00 two\r\n- b\r\n")
        self.assertEqual([d["topic"] for d in sessions.data(self.store, {})["diary"]], ["10:00 two", "09:00 one"])
        self.write(f"diary/diary-{self.DAY}.md", "## Sessions\n### 2026-12-15 23:00 \u00b7 night \u00b7 work \u00b7 aaaa0009\n- a\n### 08:00 \u00b7 early\n- b\n")
        self.assertEqual([(d["date"], d["time"], d["topic"], d["session"]) for d in sessions.data(self.store, {})["diary"]],
                         [(self.DAY, "08:00", "early", ""), ("2026-12-15", "23:00", "night \u00b7 work", "aaaa0009")])
        for folder, kind in (("lastSessions", "session"), ("diary", "diary")):  # moved, but the old file is held open: once
            self.write(f"{folder}/{kind}-{self.DAY}-1000-claude-aaaa0001.md", f"## {self.DAY} 10:00 \u00b7 held \u00b7 aaaa0001\n- a\n")
        found = sessions.data(self.store, {})
        self.assertEqual([d["topic"] for d in found["live"] + found["diary"]].count("held"), 1)
        self.write("notes/example.md", "```\r\n[[notARealLink]]\r\n```\r\n")
        self.assertNotIn("notARealLink", str(graph.data(self.store, {})))

    def testPromoteThatStoppedHalfway(self):
        self.plan("## Plan\n- [ ] a\n")
        body = {"id": "33333333-cccc", "day": self.DAY, "line": 1, "text": "a", "title": "a"}
        with mock.patch.object(plans, "takeItem", side_effect=PermissionError(13, "in use")), self.assertRaises(PermissionError):
            plans.promote(self.store, body)
        plans.promote(self.store, body)
        self.assertEqual((self.items(), len(tasks.data(self.store, {})["tasks"])), ([], 1))

    def testPromoteSentAgainLeavesTheTwin(self):
        """The answer was lost: the second request took the next item with the same text out of the plan."""
        self.plan("## Plan\n- [ ] site\n  - [ ] test\n- [ ] app\n  - [ ] test\n")
        body = {"id": "33333333-dddd", "day": self.DAY, "line": 2, "text": "test", "title": "test"}
        for _ in range(3):
            plans.promote(self.store, body)
        self.assertEqual([i[0] for i in self.items()], ["site", "app", "test"])
        self.assertEqual(len(tasks.data(self.store, {})["tasks"]), 1)

    def testNotesAnotherOneWrote(self):
        """The page shows old notes of an item: nothing is written over the new ones."""
        self.plan("## Plan\n- [ ] a\n  new words\n")
        body = {"day": self.DAY, "line": 1, "text": "a", "wasNotes": "", "notes": "mine"}
        for action in (plans.editItem, plans.promote):
            with self.assertRaises(PanelError) as e:
                action(self.store, body)
            self.assertEqual(e.exception.status, 409)
        self.assertFalse([t for t in tasks.data(self.store, {})["tasks"]])
        plans.editItem(self.store, {**body, "wasNotes": "new words"})
        self.assertEqual(self.items(), [("a", False, "mine")])


class TestOtherWriters(Brain):
    """Sync, an agent or another page writes the same note: no side's text is lost."""

    def meanwhile(self, path, text):
        """The next atomic write finds that another program has just written path."""
        real, todo = fsUtil.tempfile.mkstemp, [text]

        def mkstemp(*args, **kwargs):
            if todo and Path(kwargs["dir"]) == path.parent:
                path.write_bytes(todo.pop().encode())
            return real(*args, **kwargs)
        return mock.patch("core.fsUtil.tempfile.mkstemp", mkstemp)

    def testSyncWritesBetweenReadAndWrite(self):
        path = self.write("notes/a.md", "old\n")
        with self.meanwhile(path, "from the phone\n"), self.assertRaises(PanelError) as e:
            notes.save(self.store, {"path": "notes/a.md", "text": "mine\n", "hash": notes.digest("old\n")})
        self.assertEqual((e.exception.status, path.read_bytes()), (409, b"from the phone\n"))
        plan = self.write("plans/plan-2026-12-16.md", "## Plan\n- [ ] a\n")
        with self.meanwhile(plan, "## Plan\n- [ ] a\n- [ ] synced\n"):
            plans.add(self.store, {"text": "b"})
        self.assertEqual(plan.read_bytes(), b"## Plan\n- [ ] a\n- [ ] synced\n- [ ] b\n")
        rel = taskNotes.add(self.brain, "t")
        old = (self.brain / rel).read_bytes().decode()
        with self.meanwhile(self.brain / rel, old + "synced\n"):
            taskNotes.move(self.brain, rel, "active")
        text = (self.brain / rel).read_text(encoding="utf-8")
        self.assertTrue("status: active" in text and text.endswith("synced\n"))

    def testAnswerLostThenSentAgain(self):
        self.write("notes/a.md", "new\n")
        self.assertEqual(notes.save(self.store, {"path": "notes/a.md", "text": "new\n", "hash": "old"})["text"], "new\n")
        self.write("notes/a.txt", "new\n")
        self.assertEqual(files.save(self.store, {"path": "notes/a.txt", "text": "new\n", "hash": "old"})["text"], "new\n")

    def testOneChosenOverTheOther(self):
        self.write("notes/a.md", "theirs\n")
        notes.save(self.store, {"path": "notes/a.md", "text": "mine\n", "hash": notes.digest("theirs\n"), "keepOther": True})
        kept = trashPanel.data(self.store, {})["items"]
        self.assertEqual([e["path"] for e in kept], ["notes/a.md"])
        self.assertEqual((self.brain / "trash" / kept[0]["id"]).read_text(encoding="utf-8"), "theirs\n")

    def testGoneMeanwhile(self):
        with self.assertRaises(PanelError) as e:
            notes.save(self.store, {"path": "notes/a.md", "text": "mine", "hash": notes.digest("")})
        self.assertEqual(e.exception.status, 404)
        self.assertFalse((self.brain / "notes" / "a.md").exists())

    def testReadersWhileWriting(self):
        """Reading takes no lock: a note that is replaced at that moment is never shown empty or cut."""
        texts = {c * 5000 for c in "ab"}
        path, stop, seen = self.write("notes/a.md", "a" * 5000), threading.Event(), set()

        def look():
            while not stop.is_set():
                notes.tree(self.store)
                seen.add(self.store.text(path))
                seen.add(notes.note(self.store, "notes/a.md")["text"])
        with ThreadPoolExecutor(3) as pool:
            readers = [pool.submit(look) for _ in range(3)]
            try:
                for _ in range(40):
                    self.store.update("notes/a.md", lambda old: ("a" if old[0] == "b" else "b") * 5000, "notes")
            finally:
                stop.set()
            for r in readers:
                r.result()
        self.assertEqual(seen - texts, set())


class TestPictures(Brain):
    """![[picture]] in a note and a picture pasted into one."""

    def raw(self, name, note="notes/a.md"):
        return files.raw(self.store, {"name": name, "from": note})[0].read_bytes()

    def testFoundLikeInObsidian(self):
        for rel in ("notes/pic.png", "attachments/pic.png", "attachments/deep/far \u0131.PNG", "trash/x/gone.png", "inbox/.raw/raw.png"):
            self.write(rel, rel)
        self.assertEqual(self.raw("pic.png"), b"notes/pic.png")  # next to the note first
        self.assertEqual(self.raw("pic.png", "areas/b.md"), self.raw("pic.png", ""))
        self.assertEqual(self.raw("attachments/pic.png"), b"attachments/pic.png")
        self.assertEqual(self.raw("../attachments/pic.png"), b"attachments/pic.png")
        self.assertEqual(self.raw("far \u0131.png"), "attachments/deep/far \u0131.PNG".encode())
        for rel in (".trash/shot.png", "attachments/2026/shot.png", "resources/a/b/c/plan.png"):
            self.write(rel, rel)
        self.assertEqual((self.raw("shot.png"), self.raw("plan.png")), (b"attachments/2026/shot.png", b"resources/a/b/c/plan.png"))
        (self.brain.parent / "outside.png").write_bytes(b"x")
        for name in ("gone.png", "raw.png", "../../outside.png", "nothing.png", "ic.png", "AGENTS.md", "..", "/"):
            with self.assertRaises(PanelError, msg=name):
                self.raw(name)

    def testPaste(self):
        a = files.attach(self.store, {"name": "image.png", "bytes": b"1", "private": ""})
        b = files.attach(self.store, {"name": "image.png", "bytes": b"2", "private": "1"})
        self.assertEqual((a["path"], b["path"]), ("attachments/image-2026-12-16-103000.png", "private/attachments/image-2026-12-16-103000-2.png"))
        self.assertEqual((self.raw(a["name"]), self.raw(b["name"])), (b"1", b"2"))
        film, voice = (files.attach(self.store, {"name": n, "bytes": b"m", "as": a}) for n, a in
                       (("x.MOV", "video-2026-12-16-103000-abc123.mov"), ("rec.m4a", "../../x.m4a")))
        self.assertEqual((film["path"], voice["path"]), ("attachments/video-2026-12-16-103000-abc123.mov", "attachments/audio-2026-12-16-103000.m4a"))
        self.assertEqual({e["name"]: e["shown"] for e in files.data(self.store, {"path": "attachments"})["entries"] if e["name"][0] in "av"},
                         {film["name"]: "video", voice["name"]: "audio"})
        for bad in ({"name": "a.svg", "bytes": b"x"}, {"name": "a.pdf", "bytes": b"x"}, {"name": "a.png", "bytes": b""}, {"name": "a.png", "bytes": "x"}):
            with self.assertRaises(PanelError):
                files.attach(self.store, bad)


class TestNewCode(Brain):
    """Server mode: new code in .brain/ restarts the web server by itself."""

    def testSeenOnlyWhenItStays(self):
        from web import serve  # noqa: PLC0415
        file, stop, seen = self.brain / ".brain" / "version.txt", threading.Event(), []
        t = threading.Thread(target=lambda: seen.append(serve.newCode(self.brain, stop, 0.05)))
        t.start()
        time.sleep(0.3)
        old = file.read_text(encoding="utf-8")
        file.unlink()  # git writes the file again: gone for a moment
        time.sleep(0.2)
        file.write_text(old, encoding="utf-8")
        time.sleep(0.2)
        self.assertEqual(seen, [])
        file.write_text(old + "x: 1\n", encoding="utf-8")
        t.join(5)
        self.assertEqual(seen, [True])
        t = threading.Thread(target=lambda: seen.append(serve.newCode(self.brain, stop, 0.05)))
        t.start()
        stop.set()
        t.join(5)
        self.assertEqual(seen, [True, False])

    def testStartsAgain(self):
        code = ("import runpy, sys; sys.path.insert(0, sys.argv[1]); import web.serve as s; s.CODE_CHECK = 0.2; "
                "s.newCode.__defaults__ = (0.2,); sys.argv = ['serve.py', *sys.argv[2:]]; s.main()")
        env = {**os.environ, "LOCALAPPDATA": DATA.name, "BRAIN_WEB_TEAM": "team", "BRAIN_WEB_AUD": "a" * 64,
               "BRAIN_WEB_EMAILS": "me@example.com", "BRAIN_WEB_HOST": "brain.example.com"}
        with socket.socket() as s:  # its own port: other tests run at the same time
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        proc = subprocess.Popen([sys.executable, "-c", code, str(RUNTIME), "--brain", str(self.brain), "--server", "--port", str(port)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", env=env)
        started = []

        def reader():
            for line in proc.stdout:
                started.append(line.strip())
        t = threading.Thread(target=reader, daemon=True)
        t.start()
        try:
            def until(n):
                end = time.monotonic() + 30
                while sum("brain web (server)" in x for x in started) < n and time.monotonic() < end:
                    time.sleep(0.05)
                self.assertEqual(sum("brain web (server)" in x for x in started), n, started)
            until(1)
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)  # a just closed connection must not hold the port
            conn.request("GET", "/")
            conn.getresponse().read()
            conn.close()
            time.sleep(0.5)
            file = self.brain / ".brain" / "version.txt"
            file.write_text(file.read_text(encoding="utf-8") + "x: 1\n", encoding="utf-8")
            until(2)
            self.assertTrue(any("starting again" in x for x in started))
        finally:
            if os.name == "nt":  # the new one is a child there
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
            else:
                proc.kill()
            proc.wait(10)
            t.join(5)
            proc.stdout.close()


if __name__ == "__main__":
    unittest.main()
