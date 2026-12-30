"""What goes on and off: one list for the command line, the page and the README; the defaults; what an update leaves as the user chose it."""

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "runtime"))
from core import features, parts, settings  # noqa: E402
from install import deploy  # noqa: E402
from web.panels import settings as page  # noqa: E402
from web.panels.base import PanelError  # noqa: E402
from web.store import Store  # noqa: E402


class TestParts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Path(tmp.name) / "brain"
        self.brain.mkdir()
        cm = mock.patch.object(features.paths, "DATA_DIR", Path(tmp.name) / "data")
        cm.start()
        self.addCleanup(cm.stop)

    def testTheReadmeSaysTheSame(self):
        for file, lang, yes, no in (("README.md", "en", "on", "off"), ("README.tr.md", "tr", "açık", "kapalı")):
            text = (ROOT / file).read_text(encoding="utf-8")
            for name, (default, on, off, texts) in parts.PARTS.items():
                title, about = texts[lang]
                row = next((x for x in text.splitlines() if x.startswith(f"| {title} |")), None)
                self.assertIsNotNone(row, (file, name))
                cells = [c.strip() for c in row.strip("|").split("|")]
                self.assertEqual(cells[1:5], [about, f"`{on}`", f"`{off}`", yes if default else no], (file, name))

    def testTheList(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            features.run(self.brain, "list", None)
        for name, (_, on, off, texts) in parts.PARTS.items():
            if parts.known(name):
                self.assertIn(texts["en"][1], out.getvalue())
                self.assertTrue(on in out.getvalue() or off in out.getvalue(), name)

    def testEachIsAskedForItself(self):
        """The page and the list show what is really so, each from its own place."""
        from capture import hotkey  # noqa: PLC0415
        from context import recall  # noqa: PLC0415
        from install import pathSetup, update  # noqa: PLC0415
        from sync import sync  # noqa: PLC0415
        for on in (True, False):
            with mock.patch.object(pathSetup, "isOn", return_value=on), mock.patch.object(recall, "enabled", return_value=not on), mock.patch.object(update, "loadState", return_value={"noticeOff": on}), \
                    mock.patch.object(hotkey, "isOn", return_value=on), mock.patch.object(sync, "enabled", return_value=on), mock.patch.object(sync, "config", return_value={"drive": ""}):
                self.assertEqual([parts.isOn(self.brain, x) for x in ("path", "recall", "notice", "hotkey", "sync", "drive")], [on, not on, not on, on, on, False])
        with mock.patch.object(sync, "enabled", return_value=True), mock.patch.object(sync, "config", return_value={"drive": "gdrive:x"}):
            self.assertTrue(parts.isOn(self.brain, "drive"))
            here, there = ({x["name"]: x for x in parts.list_(self.brain, at)} for at in (True, False))
        self.assertEqual((here["sync"]["on"], there["sync"]["on"], here["panel"]["on"], there["panel"]["on"]), (True, None, True, True))  # a server cannot say it for the user's computers
        self.assertEqual({x for x in there if there[x]["can"]}, {"panel", "notify"})
        for system, there_ in (("win32", True), ("linux", False)):
            with mock.patch.object(sys, "platform", system):
                self.assertEqual(parts.known("hotkey"), there_)

    def testWhatIsKeptIsDroppedOnlyWhenOffEverywhere(self):
        """The server clears what it kept for a part: not while one computer has it, not while the settings cannot be read."""
        from agent import feature as agent  # noqa: PLC0415
        gone = mock.Mock()
        for text, times in (('{"agentMachines": {"a": true, "b": false}}', 0), ("{broken", 0), ('{"agentMachines": {"a": false}}', 1)):
            (self.brain / settings.FILE).write_text(text, encoding="utf-8")
            gone.reset_mock()
            with mock.patch.object(agent, "unused", gone):
                features.dropUnused(self.brain)
            self.assertEqual(gone.call_count, times, text)

    def testSwitchedByHand(self):
        """What it says and how it ends when a name is wrong, nothing changes, or the part cannot be on here."""
        def run(*args):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                return features.run(self.brain, *args), out.getvalue() + err.getvalue()
        self.assertEqual((run("on", "nothing")[0], run("on", None)[0], run("on", "panel")), (1, 1, (0, "panel: already on\n")))
        with mock.patch("agent.feature.refuse", return_value="not here"):
            self.assertEqual(run("on", "agent"), (1, "error: not here\n"))
        self.assertFalse(features.isOn(self.brain, "agent"))
        self.assertEqual((run("off", "panel")[0], features.on(self.brain)), (0, []))

    def testPanelIsOnUntilSwitchedOff(self):
        self.assertEqual(features.on(self.brain), ["panel"])
        self.assertFalse(features.isOff(self.brain, "panel"))
        features.switch(self.brain, "panel", False)
        self.assertEqual(settings.read(self.brain), {"features": {"panel": False}})
        self.assertEqual((features.on(self.brain), features.isOff(self.brain, "panel")), ([], True))
        features.switch(self.brain, "panel", True)
        self.assertEqual((settings.read(self.brain), features.on(self.brain)), ({}, ["panel"]))
        (self.brain / settings.FILE).write_text("{broken", encoding="utf-8")  # it cannot be read: nobody knows, so nothing runs and nothing is deleted
        self.assertEqual((features.on(self.brain), features.isOff(self.brain, "panel")), ([], False))

    def testAnUpdateKeepsItOff(self):
        """Until 0.36 off was the default and left no word: panels without a word were switched off by the user."""
        for have, notes, before, synced, after in (
                ("0.35.1", True, {}, False, {"features": {"panel": False}}), ("0.35.1", False, {}, False, {}), ("0.35.1", True, {"features": {"panel": True}}, False, None),
                ("0.35.1", True, {"features": {"notify": True}}, False, {"features": {"notify": True, "panel": False}}), ("0.35.1", False, {}, True, {"features": {"panel": True}}),
                ("0.37.0", True, {}, True, {}), ("none", True, {}, False, {})):
            with self.subTest(have=have, notes=notes, before=before, synced=synced):
                file, folder = self.brain / settings.FILE, self.brain / "panels"
                folder.mkdir(exist_ok=True)
                (folder / "day.md").write_text("x", encoding="utf-8") if notes else (folder / "day.md").unlink(missing_ok=True)
                file.write_text(json.dumps(before), encoding="utf-8")
                with mock.patch.object(deploy.sync, "enabled", lambda _: synced):
                    deploy.keepOff(self.brain, have)
                self.assertEqual(settings.read(self.brain), before if after is None else after)

    def testThePageSwitches(self):
        st = Store(self.brain)
        st.server = True
        shown = {p["name"]: p for p in page.data(st, {})["parts"]}
        self.assertEqual((shown["panel"]["on"], shown["notify"]["on"], shown["agent"]["on"], shown["recall"]["on"]), (True, False, False, None))  # recall: each computer's own
        self.assertEqual([n for n, p in shown.items() if p["can"]], ["panel", "notify"])
        page.ACTIONS["part"](st, {"name": "panel", "on": False})
        self.assertEqual(features.on(self.brain), [])
        for body in ({"name": "agent", "on": True}, {"name": "recall", "on": False}, {"name": "panel"}, {"name": "panel", "on": 1}, {"name": "../x", "on": True}, {}):
            with self.assertRaises(PanelError, msg=body):
                page.ACTIONS["part"](st, body)
        self.assertFalse(features.isOn(self.brain, "agent"))

    def testTheScreensThatAreOff(self):
        """The page names them, so that it can say how they go on; their addresses stay closed."""
        from web.app import Web  # noqa: PLC0415
        features.switch(self.brain, "panel", False)
        web = Web(Store(self.brain), "1", access=object())
        self.assertNotIn("panel", web.panels())
        self.assertFalse({"agent", "notify", "devices"} & set(web.panels()))

    def testTexts(self):
        for name, (_, _, _, texts) in parts.PARTS.items():
            self.assertEqual(set(texts), {"en", "tr"})
            self.assertFalse([t for pair in texts.values() for t in pair if re.search(r"[|\n]", t)], name)


if __name__ == "__main__":
    unittest.main()
