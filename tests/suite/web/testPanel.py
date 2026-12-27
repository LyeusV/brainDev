"""The user's own panel (runtime/panel/): how its notes are read and changed, ticks, reminders, windows."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from email.message import Message
from pathlib import Path
from unittest import mock

from tests.helpers import DATA, ROOT, RUNTIME
from core import features, settings  # noqa: E402
from panel import panel, remind, window  # noqa: E402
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
        panel.edit(self.store, {"path": path, "do": "edit", "line": "- water", "at": 0, "text": "- tea"})
        panel.edit(self.store, {"path": path, "do": "front", "key": "remind", "value": ""})
        self.assertEqual((self.brain / path).read_text("utf-8"), DAY.replace("remind: 10\n", "").replace("water", "tea"))
        with self.assertRaises(PanelError) as e:
            panel.edit(self.store, {"path": path, "do": "edit", "line": "- water", "at": 0, "text": "- tea"})
        self.assertEqual(e.exception.code, "changedMeanwhile")
        for bad in ({"path": "notes/x.md"}, {"path": "panels/done/x.md"}, {"do": "front", "key": "reads", "value": "memory/profile.md"}, {"do": "front", "key": "remind", "value": "x"},
                    {"text": "- a\n- b"}, {"do": "add", "heading": "no heading", "text": "- a"}, {"at": -1}, {"do": "x"}):
            self.assertRaises(PanelError, panel.edit, self.store, {"path": path, "do": "edit", "line": "- tea", "at": 0, "text": "- x", **bad})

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
        self.assertNotRegex(w["csp"], r"script-src[^;]*unsafe|https?:|connect-src")
        self.assertTrue(w["csp"].startswith("sandbox allow-scripts; default-src 'none'"))
        out = panel.allow(self.store, {"path": "panels/w.md", "reads": w["reads"]})
        self.assertEqual(self.one("w")["window"]["notes"], {"../x.md": None, "panels/myDay.md": DAY, "private/secret.md": None})
        self.assertNotIn("s3cret", json.dumps(out))
        self.write("w", text.replace("reads: ", "reads: memory/profile.md, "))  # it asks for more: asked again
        self.assertEqual(self.one("w")["window"]["notes"], {})
        self.assertRaises(PanelError, panel.allow, self.store, {"path": "panels/w.md", "reads": w["reads"]})
        panel.allow(self.store, {"path": "panels/w.md", "reads": []})
        self.assertNotIn(panel.READS, settings.read(self.brain))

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
        self.assertTrue(heads["content-security-policy"].startswith("sandbox allow-scripts; default-src 'none'"))
        for bad in ("panels/myDay.md", "notes/x.md", "panels/../w.md", "panels/none.md"):
            self.assertGreaterEqual(get(f"/api/panel/window?path={bad}").status, 400, bad)
        settings.put(self.brain, "features", None)
        self.assertNotIn("panel", web.panels())
        self.assertEqual((get("/api/panel").status, get("/api/panel/window?path=panels/w.md").status), (404, 404))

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
