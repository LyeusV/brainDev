"""The user's own panel (runtime/panel/): how its notes are read and changed, ticks, reminders, windows."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from email.message import Message
from pathlib import Path
from unittest import mock

from tests.helpers import DATA, ROOT, RUNTIME
from core import features, settings  # noqa: E402
from panel import panel, remind, window  # noqa: E402
from panel import text as panelText  # noqa: E402
from panel import text as T  # noqa: E402
from sync import merge  # noqa: E402
from web.app import Request, Web  # noqa: E402
from web.panels.base import PanelError  # noqa: E402
from web.store import Store  # noqa: E402

CASES = json.loads((ROOT / "web/test/panelCases.json").read_text(encoding="utf-8"))  # the same ones test the page: web/test/panel.test.mts
DAY = "---\ntype: day\nremind: 10\n---\n# My day\n- 07:30 Up\n- 23:55 Late\n- water\n## Mon-Fri\n- 07:30 Early\n"


class TestText(unittest.TestCase):
    def testCases(self):
        for heading, days, rest in CASES["days"]:
            self.assertEqual(T.daysOf(heading), (days, rest), heading)
        for text, now in CASES["parse"]:
            self.assertEqual(T.parse(text), now)
        for text, day, keys in CASES["on"]:
            self.assertEqual([r["key"] for r in T.rowsOn(T.parse(text)["sections"], day)], keys)
        for text, op, now in CASES["apply"]:
            if now is None:
                self.assertRaises(T.Gone, T.apply, text, op)
            else:
                self.assertEqual(T.apply(text, op), now, op)


class TestPanel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Path(tmp.name).resolve() / "brain"
        (self.brain / "panels").mkdir(parents=True)
        for part in ("web", "features", "notify"):
            shutil.rmtree(Path(DATA.name) / "brain" / part, ignore_errors=True)
        settings.put(self.brain, "features", {"panel": True, "notify": True})
        self.store = Store(self.brain, clock=lambda: datetime(2026, 12, 27, 12, 0))  # a Sunday
        self.write("myDay", DAY)

    def write(self, name, text):
        (self.brain / "panels" / f"{name}.md").write_text(text, encoding="utf-8", newline="\n")

    def one(self, name="myDay"):
        return next(x for x in panel.data(self.store, {})["panels"] if x["name"] == name)

    def testTick(self):
        body = {"name": "myDay", "day": "2026-12-27", "key": "07:30  Up"}
        for _ in range(2):
            panel.tick(self.store, {**body, "on": True})
        panel.tick(self.store, {**body, "key": "water", "on": True})
        panel.tick(self.store, {**body, "day": "2026-11-30", "on": True})
        self.assertEqual(self.one()["done"], {"2026-12-27": ["07:30 Up", "water"], "2026-11-30": ["07:30 Up"]})
        panel.tick(self.store, {**body, "on": False})
        self.assertEqual((self.brain / "panels/done/myDay-2026-12.md").read_text("utf-8"), "# myDay 2026-12\n\n- 2026-12-27 water\n")
        panel.tick(self.store, {**body, "day": "2025-01-01", "on": False})
        self.assertFalse((self.brain / "panels/done/myDay-2025-01.md").exists())
        for bad in ({"name": "../x"}, {"name": "nope"}, {"day": "x"}, {"key": ""}, {"key": "a\nb"}, {"name": None}):
            self.assertRaises(PanelError, panel.tick, self.store, {**body, "on": True, **bad})

    def testTicksOfTwoMachinesMeet(self):
        """The phone (server) and this computer tick the same day: both stay, no conflict copy."""
        base = b"# a 2026-12\n\n- 2026-12-27 x\n"
        text, left = merge.combine("panels/done/a-2026-12.md", base, base + b"- 2026-12-27 y\n", base + b"- 2026-12-27 z\n")
        self.assertIsNone(left)
        self.assertEqual(sorted(re.findall(r"27 (\w)", text.decode())), ["x", "y", "z"])

    def testEdit(self):
        path = "panels/myDay.md"
        panel.edit(self.store, {"path": path, "do": "edit", "line": "- water", "from": "", "at": 0, "of": 1, "text": "- tea"})
        panel.edit(self.store, {"path": path, "do": "front", "key": "remind", "value": ""})
        self.assertEqual((self.brain / path).read_text("utf-8"), DAY.replace("remind: 10\n", "").replace("water", "tea"))
        with self.assertRaises(PanelError) as e:
            panel.edit(self.store, {"path": path, "do": "edit", "line": "- water", "from": "", "at": 0, "of": 1, "text": "- tea"})
        self.assertEqual(e.exception.code, "changedMeanwhile")
        for bad in ({"path": "notes/x.md"}, {"path": "panels/done/x.md"}, {"do": "front", "key": "reads", "value": "memory/profile.md"}, {"do": "front", "key": "remind", "value": "x"},
                    {"text": "- a\n- b"}, {"do": "add", "heading": "no heading", "text": "- a"}, {"at": -1}, {"of": None}, {"do": "x"}):
            self.assertRaises(PanelError, panel.edit, self.store, {"path": path, "do": "edit", "line": "- tea", "from": "", "at": 0, "of": 1, "text": "- x", **bad})

    def testWhenToRemind(self):
        """Minutes before, a day at most; a day flow without it says nothing, reminders always do."""
        for value, fine in (("0", True), ("1440", True), ("1441", False), ("-5", False), ("5 min", False)):
            body = {"path": "panels/myDay.md", "do": "front", "key": "remind", "value": value}
            if fine:
                panel.edit(self.store, body)
                self.assertIn(f"\nremind: {value}\n", (self.brain / "panels/myDay.md").read_text("utf-8"))
            else:
                with self.assertRaises(PanelError) as e:
                    panel.edit(self.store, body)
                self.assertEqual(e.exception.status, 400)
        now, row = datetime(2026, 12, 28, 18, 0), "- 2026-12-28 18:00 x\n- 18:00 y\n"
        due = lambda kind, more="": [x["key"] for x in remind.due(T.parse(f"---\ntype: {kind}\n{more}---\n{row}"), now, {})]  # noqa: E731
        self.assertEqual([due("reminders"), due("day"), due("table", "remind: 0\n"), due("day", "remind: 0\n")], [["2026-12-28 18:00 x"], [], [], ["2026-12-28 18:00 x", "18:00 y"]])

    def testTheRowOfAnotherDayStays(self):
        """Two phones delete the same row; the same words stand on another day too."""
        self.write("g", "## Mon\n- 09:00 Gym\n## Wed\n- 09:00 Gym\n")
        body = {"path": "panels/g.md", "do": "edit", "line": "- 09:00 Gym", "from": "## Mon", "at": 0, "of": 1, "text": ""}
        out = panel.edit(self.store, body)
        self.assertRaises(PanelError, panel.edit, self.store, body)
        self.assertEqual(self.one("g")["text"], "## Mon\n## Wed\n- 09:00 Gym\n")
        panel.trash(self.store, {"path": out["path"], "hash": out["hash"]})  # after its own change the page can delete it

    def testABadNoteStopsNothing(self):
        self.write("aBad", f"---\ntype: calendar\nremind: 5\norder: {'9' * 5000}\n---\n- 0001-01-01 09:00 x\n- 9999-12-31 09:00 x\n- 1000-01-01 y\n")
        self.write("bBad", "---\ntype: day\nremind: 1\n---\n- 07:٣٣ y\n")
        told = []
        with mock.patch.object(features, "call", lambda brain, *a, **k: told.append(a[4])):
            remind.look(self.brain, datetime(2026, 12, 27, 7, 21))
        self.assertEqual((told, len(panel.data(self.store, {})["panels"])), (["07:30 Up"], 3))

    def testNoLineTakesLong(self):
        n, start = 20_000, time.monotonic()
        for x in ("## a" + " " * n + "x", "## " + "#" * n + "x", "- " + " " * n, "- a" + " " * n + "b", "|" + " " * n + "x", "|" + "- " * n, "|" + "-|" * n + "x"):
            T.parse(f"{x}\n{x}\n")
        window.build("```html\n" * n)
        window.build("```html\n" + "<script" * n + "\n```")
        window.build("```html\n" + "<script>" * n + "\n```")
        self.assertLess(time.monotonic() - start, 3)

    def testCreateAndTrash(self):
        for _ in range(2):
            out = panel.create(self.store, {"type": "week", "title": "Ders programı"})
        self.assertEqual(out["made"]["path"], "panels/dersProgrami2.md")
        self.assertEqual(self.one("dersProgrami")["text"], "---\ntype: week\n---\n# Ders programı\n")
        self.assertRaises(PanelError, panel.create, self.store, {"type": "window", "title": "x"})
        self.assertRaises(PanelError, panel.trash, self.store, {"path": "panels/myDay.md", "hash": "old"})
        out = panel.trash(self.store, {"path": "panels/myDay.md", "hash": self.one()["hash"]})
        self.assertNotIn("myDay", [x["name"] for x in out["panels"]])
        self.assertTrue((self.brain / "trash" / out["trashed"]).exists())

    def testReminders(self):
        told = []
        at = lambda *x: remind.look(self.brain, datetime(2026, 12, *x))  # noqa: E731
        with mock.patch.object(features, "call", lambda brain, *a, **k: told.append((*a[2:], k["op"]))):
            at(27, 7, 19)
            self.assertEqual(told, [])
            at(27, 7, 20); at(27, 7, 24)
            self.assertEqual([x[:3] for x in told], [("remind", "My day", "07:30 Up")] * 2)
            self.assertEqual(told[0][3], told[1][3])  # one name: told once (notify/push.py)
            at(27, 7, 26)
            at(28, 7, 21)  # Monday: the row of the weekdays instead
            self.assertEqual(told[2][2], "07:30 Early")
            panel.tick(self.store, {"name": "myDay", "day": "2026-12-27", "key": "23:55 Late", "on": True})
            at(27, 23, 46)
            self.assertEqual(len(told), 3)
            self.write("myDay", DAY.replace("23:55", "00:05"))
            at(27, 23, 56)
            self.assertEqual(told[3][2], "00:05 Late")
            told.clear()
            self.write("myDay", "---\ntype: calendar\nremind: 60\n---\n- 2026-12-28 09:00 Exam\n- 2026-12-29 Paper\n- 2026-02-31 never\n")
            for when in ((27, 18, 0), (28, 8, 0), (28, 18, 1), (29, 0, 0)):
                at(*when)
            self.assertEqual([x[2] for x in told], ["2026-12-28 09:00 Exam", "2026-12-28 09:00 Exam", "2026-12-29 Paper"])
            self.assertNotEqual(told[0][3], told[1][3])
            self.write("myDay", DAY.replace("remind: 10\n", ""))
            told.clear(); at(27, 7, 21)
            self.assertEqual(told, [])

    def testRemindersPanel(self):
        """Each once, on time, without asking for it; none the evening before, none for what is ticked, no second one for a row that is changed."""
        told, note = [], "---\ntype: reminders\n---\n# Reminders\n- 2026-12-28 18:00 Call\n- 2026-12-28 Pay\n- 2026-12-28 18:03 Bins\n- 19:00 no date\n"
        at = lambda *x: remind.look(self.brain, datetime(2026, 12, *x))  # noqa: E731
        with mock.patch.object(features, "call", lambda brain, *a, **k: told.append(a[4]) if k["op"] not in ops and not ops.add(k["op"]) else None):
            ops = set()
            self.write("reminders", note)
            at(27, 18, 0); at(28, 8, 59)
            self.assertEqual(told, [])
            at(28, 9, 0); at(28, 18, 0)
            self.assertEqual(told, ["2026-12-28 Pay", "2026-12-28 18:00 Call"])
            self.write("reminders", note.replace("18:00 Call", "18:01 Call"))
            at(28, 18, 1)
            self.write("reminders", note.replace("18:00 Call", "18:01 Call mum"))
            at(28, 18, 1); at(28, 18, 2)
            self.assertEqual(len(told), 2)
            self.write("reminders", note.replace("18:00 Call", "18:02 Tea"))  # another one in its place
            at(28, 18, 2)
            self.assertEqual(told.pop(), "2026-12-28 18:02 Tea")
            self.write("reminders", note.replace("18:00 Call", "18:20 Call mum"))
            at(28, 18, 3)
            self.assertEqual(told[2:], ["2026-12-28 18:03 Bins"])
            at(28, 18, 20)
            self.assertEqual(told[3:], ["2026-12-28 18:20 Call mum"])
            self.write("reminders", note.replace("18:00 Call", "18:40 Later"))
            panel.tick(self.store, {"name": "reminders", "day": "2026-12-28", "key": "2026-12-28 18:40 Later", "on": True, "at": "17:00"})
            at(28, 18, 40)
            self.assertEqual(len(told), 4)

    def testTicksFollowTheirRow(self):
        """Other words for a row: it stays ticked, with its time. Another time for a reminder: it is open again."""
        note = "---\ntype: reminders\n---\n- 2026-12-28 18:00 Cal mum\n- 2026-12-28 19:00 Bins\n"
        self.write("r", note); self.write("r-2", note)
        for key in ("2026-12-28 18:00 Cal mum", "2026-12-28 19:00 Bins"):
            panel.tick(self.store, {"name": "r", "day": "2026-12-28", "key": key, "on": True, "at": "18:05"})
            panel.tick(self.store, {"name": "r-2", "day": "2026-12-28", "key": key, "on": True})
        change = lambda **b: next(p for p in panel.edit(self.store, {"path": "panels/r.md", "do": "edit", "from": "", "at": 0, "of": 1, **b})["panels"] if p["name"] == "r")  # noqa: E731
        now = change(line="- 2026-12-28 18:00 Cal mum", text="- 2026-12-28 18:00 Call mum")
        self.assertEqual((now["done"], now["at"]["2026-12-28"]["2026-12-28 18:00 Call mum"]), ({"2026-12-28": ["2026-12-28 18:00 Call mum", "2026-12-28 19:00 Bins"]}, "18:05"))
        now = change(line="- 2026-12-28 19:00 Bins", text="- 2026-12-28 20:00 Bins")
        self.assertNotIn("2026-12-28 20:00 Bins", now["done"]["2026-12-28"])
        change(line="- 2026-12-28 18:00 Call mum", text="")
        self.assertIn("18:00 Cal mum\n", (self.brain / "panels/done/r-2-2026-12.md").read_text("utf-8"))  # another panel with a like name
        self.write("d", "---\ntype: day\n---\n## Weekdays\n- 08:00 Gym\n## Weekend\n- 08:00 Gym\n- 09:00 Rest\n")
        panel.tick(self.store, {"name": "d", "day": "2026-12-27", "key": "09:00 Rest", "on": True, "at": "09:01"})
        panel.edit(self.store, {"path": "panels/d.md", "do": "move", "line": "- 09:00 Rest", "from": "## Weekend", "at": 0, "of": 1, "heading": "", "text": "- 09:30 Rest"})
        panel.edit(self.store, {"path": "panels/d.md", "do": "edit", "line": "- 08:00 Gym", "from": "## Weekend", "at": 0, "of": 1, "text": "- 08:00 Swim"})  # the other one is still there
        self.assertEqual((self.brain / "panels/done/d-2026-12.md").read_text("utf-8").splitlines()[2:], ["- 2026-12-27 09:30 Rest (done 09:01)"])

    def testWhenItWasTicked(self):
        body = {"name": "myDay", "day": "2026-12-27", "key": "07:30 Up", "on": True}
        f = self.brain / "panels/done/myDay-2026-12.md"
        panel.tick(self.store, {**body, "key": "water"})
        panel.tick(self.store, {**body, "at": "10:04"})
        panel.tick(self.store, body)  # without a clock: the one that is there stays
        self.assertEqual(f.read_text("utf-8"), "# myDay 2026-12\n\n- 2026-12-27 water\n- 2026-12-27 07:30 Up (done 10:04)\n")
        self.assertEqual((self.one()["done"], self.one()["at"]), ({"2026-12-27": ["water", "07:30 Up"]}, {"2026-12-27": {"07:30 Up": "10:04"}}))
        panel.tick(self.store, {**body, "at": "2026-12-28 00:10"})
        panel.tick(self.store, {**body, "key": "water", "at": "2026-12-27 08:00"})
        self.assertEqual(self.one()["at"], {"2026-12-27": {"07:30 Up": "2026-12-28 00:10", "water": "08:00"}})
        f.write_text(f.read_text("utf-8") + "- 2026-12-27 water (done 09:00)\n", "utf-8")  # two computers
        self.assertEqual(self.one()["done"]["2026-12-27"], ["water", "07:30 Up"])
        for key in ("water", "07:30 Up"):
            panel.tick(self.store, {**body, "key": key, "on": False})
        self.assertEqual((f.read_text("utf-8"), self.one()["done"]), ("# myDay 2026-12\n\n", {}))
        for bad in ("25:00", "9:00", "x", 5, "2026-02-31 10:00", "10:00) - x"):
            self.assertRaises(PanelError, panel.tick, self.store, {**body, "at": bad})

    def testOldRemindersKeepTheirTicks(self):
        self.write("reminders", "---\ntype: reminders\n---\n- 2026-08-03 18:00 Call\n")
        panel.tick(self.store, {"name": "reminders", "day": "2026-08-03", "key": "2026-08-03 18:00 Call", "on": True, "at": "18:05"})
        self.assertEqual(self.one("reminders")["at"], {"2026-08-03": {"2026-08-03 18:00 Call": "18:05"}})

    def testWindow(self):
        """It reads what the user allowed, nothing more; every script begins with the guard and runs by its hash."""
        text = ("---\ntype: window\nreads: panels/myDay.md, private/secret.md, ../x.md\n---\n# W\n```html\n<b onclick='x()'>b</b>\n<script>one();</script>\n"
                "<SCRIPT type=\"module\">two();</SCRIPT><script type=\"application/json\">{}</script><script src=\"https://evil.example/x.js\"></script>\n```\n")
        self.write("w", text)
        (self.brain / "private").mkdir()
        (self.brain / "private/secret.md").write_text("s3cret", encoding="utf-8")
        w = self.one("w")["window"]
        self.assertEqual((w["allowed"], w["notes"]), (False, {}))
        self.assertEqual(len(re.findall(r"<script[^>]*>" + re.escape(window.GUARD), w["page"], re.I)), 4)
        self.assertEqual(w["csp"].count("'sha256-"), 4)
        self.assertNotRegex(w["csp"], r"https?:|connect-src")
        self.assertTrue(w["csp"].endswith(", script-src 'unsafe-inline'"))  # a second policy: no script with an address, also not by its hash
        self.assertTrue(w["csp"].startswith("sandbox allow-scripts; default-src 'none'"))
        out = panel.allow(self.store, {"path": "panels/w.md", "reads": w["reads"]})
        self.assertTrue(self.one("w")["window"]["allowed"])
        self.assertEqual(self.one("w")["window"]["notes"], {"../x.md": None, "panels/myDay.md": DAY, "private/secret.md": None})
        self.assertNotIn("s3cret", json.dumps(out))
        self.write("w", text.replace("reads: ", "reads: memory/profile.md, "))  # it asks for more: asked again
        self.assertEqual((self.one("w")["window"]["notes"], self.one("w")["window"]["allowed"]), ({}, False))
        self.assertRaises(PanelError, panel.allow, self.store, {"path": "panels/w.md", "reads": w["reads"]})
        panel.allow(self.store, {"path": "panels/w.md", "reads": []})
        self.assertNotIn(panel.READS, settings.read(self.brain))
        panel.allow(self.store, {"path": "panels/w.md", "reads": self.one("w")["window"]["reads"]})
        panel.trash(self.store, {"path": "panels/w.md", "hash": self.one("w")["hash"]})
        self.assertNotIn(panel.READS, settings.read(self.brain))  # a new one with this name asks again

    def testWindowNeverReadsPrivate(self):
        (self.brain / "private").mkdir()
        (self.brain / "private/x.md").write_text("s3cret", encoding="utf-8")
        ways = ["private/x.md", "private\\x.md", "Private\\x.md", "panels/../private/x.md"]
        try:
            (self.brain / "notes").mkdir()
            (self.brain / "notes/way").symlink_to(self.brain / "private", target_is_directory=True)
            ways.append("notes/way/x.md")
        except OSError:
            pass  # Windows without the right to make links
        self.assertEqual(set(panel.seen(self.store, ways).values()), {None})

    def testOnThePage(self):
        """On: its own screen, also on the local page; a window comes with its own closed headers. Off: nothing of it."""
        self.assertIn("panel", Web(self.store, "1").panels())
        access = mock.Mock(host="brain.example.com", identity=lambda *_: "me@example.com")
        web = Web(self.store, "1", access=access)
        self.write("w", "---\ntype: window\n---\n```html\n<b>hi</b>\n```\n")

        def get(path):
            h = Message()
            h["Host"] = "brain.example.com"
            return web.handle(Request("GET", path, h))
        self.assertIn("panel", web.panels())
        r = get("/api/panel/window?path=panels/w.md")
        heads = {k.lower(): v for k, v in dict(r.headers).items()}
        self.assertEqual((r.status, heads["x-frame-options"]), (200, "SAMEORIGIN"))
        self.assertEqual(heads["connection-allowlist"], "()")
        self.assertTrue(heads["content-security-policy"].startswith("sandbox allow-scripts; default-src 'none'"))
        for bad in ("panels/myDay.md", "notes/x.md", "panels/../w.md", "panels/none.md"):
            self.assertGreaterEqual(get(f"/api/panel/window?path={bad}").status, 400, bad)
        settings.put(self.brain, "features", {"panel": False})
        self.assertNotIn("panel", web.panels())
        self.assertEqual((get("/api/panel").status, get("/api/panel/window?path=panels/w.md").status), (404, 404))

    def testMidnight(self):
        rows = panelText.parse("- 23:00-24:00 book\n- 24:00 x\n- 24:30 y\n")["sections"][0]["rows"]
        self.assertEqual([(r["time"], r["end"], r["key"]) for r in rows], [("23:00", "00:00", "23:00-24:00 book"), ("00:00", "", "24:00 x"), ("", "", "24:30 y")])

    def testFolderDeleted(self):
        copy = Path(self.brain).parent / "runtime"
        shutil.copytree(RUNTIME, copy, ignore=shutil.ignore_patterns("__pycache__", "static"))
        shutil.rmtree(copy / "panel")
        code = ("import sys; sys.path.insert(0, r'%s')\nfrom pathlib import Path\nfrom core import features\nfrom web.app import Web\nfrom web import serve\nfrom sync import merge\n"
                "from context import recall\nb = Path(r'%s')\nprint(features.on(b), sorted(features.panels(b)), features.call(b, 'panel', 'minute'))") % (copy, self.brain)
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "['notify'] ['devices', 'notify'] None", out.stderr)


if __name__ == "__main__":
    unittest.main()
