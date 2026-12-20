"""The brain's title: settings.json (core/settings.py), `brain title`, the session start question."""

import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import run
from core import settings
from context import build


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        r = run("init", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def testDefaultAndSet(self):
        self.assertFalse((self.brain / "settings.json").exists())  # init writes none: deploy never owns it
        self.assertEqual((settings.title(self.brain), settings.titleSet(self.brain)), ("Brain", False))
        self.assertEqual(settings.setTitle(self.brain, " Ali's \t Brain\n"), "Ali's Brain")
        (self.brain / "settings.json").write_bytes(b'{"title": "Ali\'s Brain", "other": 1}')
        settings.setTitle(self.brain, "Çay Beyni")
        data = json.loads((self.brain / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(data, {"title": "Çay Beyni", "other": 1})  # other keys stay
        self.assertEqual(settings.setTitle(self.brain, ""), "Brain")
        self.assertTrue(settings.titleSet(self.brain))  # set to the default on purpose: not asked again
        with self.assertRaises(settings.SettingsError):
            settings.setTitle(self.brain, "x" * 61)

    def testBrokenFile(self):
        (self.brain / "settings.json").write_bytes(b"[1, 2")
        self.assertEqual(settings.title(self.brain), "Brain")
        with self.assertRaises(settings.SettingsError):
            settings.setTitle(self.brain, "New")
        self.assertEqual((self.brain / "settings.json").read_bytes(), b"[1, 2")  # never overwritten
        (self.brain / "settings.json").write_bytes(b'{"title": 7}')
        self.assertEqual(settings.title(self.brain), "Brain")

    def testCommand(self):
        r = run("title", "--brain", str(self.brain))
        self.assertIn("Brain (not set", r.stdout)
        r = run("title", "My Brain", "--brain", str(self.brain))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "title: My Brain"))
        self.assertEqual(run("title", "--brain", str(self.brain)).stdout.strip(), "My Brain")
        r = run("title", "x" * 70, "--brain", str(self.brain))
        self.assertNotEqual(r.returncode, 0)

    def testSessionStartAsksOnce(self):
        text = build.build(self.brain)
        self.assertIn("title: not set", text)
        settings.setTitle(self.brain, "")
        self.assertNotIn("title: not set", build.build(self.brain))

    def testDeployKeepsIt(self):
        settings.setTitle(self.brain, "Mine")
        before = (self.brain / "settings.json").read_bytes()
        r = run("deploy", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.brain / "settings.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
