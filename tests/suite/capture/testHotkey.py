"""brain hotkey: what the doctor says when the key is on but would not work (nothing real is touched)."""

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock
import tests.helpers  # noqa: F401

from capture import hotkey, listener  # noqa: E402
from core import paths  # noqa: E402
from doctor import doctor  # noqa: E402


class TestWindowWithoutAScreen(unittest.TestCase):
    def testEscWhileSavingWaits(self):
        """Enter, Esc at once, and the save fails: the window has to stay to say so."""
        from types import SimpleNamespace  # noqa: PLC0415
        from capture import window  # noqa: PLC0415
        alive = SimpleNamespace(is_alive=lambda: True)
        popup = SimpleNamespace(saving=True, isOpen=True, worker=alive, fade=mock.Mock())
        self.assertEqual(window.Popup.close(popup), "break")
        popup.fade.assert_not_called()
        popup.worker = SimpleNamespace(is_alive=lambda: False)
        window.Popup.close(popup)
        popup.fade.assert_called_once()


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class TestHotkeyProblems(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.brain = self.root / "brain"
        self.brain.mkdir()
        self.lnk = self.root / "brainCapture.lnk"
        self.lnk.write_text("x")
        for target, name, value in ((paths, "DATA_DIR", self.root), (hotkey, "STARTUP", self.lnk)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def on(self, brain=None):
        (self.root / hotkey.SETTINGS).write_text(json.dumps({"brain": str(brain or self.brain), "key": "ctrl+alt+b"}))

    def found(self, disabled, running, fix=False):
        d = doctor.Doctor(self.brain, fix, date.today())
        d.current = "hotkey"
        with mock.patch.object(hotkey, "startupDisabled", return_value=disabled), \
                mock.patch.object(hotkey, "clearStartupMark") as clear, \
                mock.patch.object(hotkey, "start", return_value="ready 1") as start, \
                mock.patch.object(listener, "running", return_value=running):
            doctor.checkHotkey(d)
        return d.items, clear.called, start.called

    def testOffOrAnotherBrainSaysNothing(self):
        self.assertEqual(self.found(True, False)[0], [])
        self.on(self.root / "other")
        self.assertEqual(self.found(True, False)[0], [])

    def testProblemsAndRepair(self):
        self.on()
        self.assertEqual(self.found(False, True)[0], [])
        items, clear, start = self.found(True, False)
        self.assertEqual([i["level"] for i in items], ["fixable", "fixable"])
        self.assertFalse(clear or start)
        items, clear, start = self.found(True, False, fix=True)
        self.assertEqual([i["level"] for i in items], ["fixed", "fixed"])
        self.assertTrue(clear and start)

    def testMissingShortcut(self):
        self.on()
        self.lnk.unlink()
        self.assertIn("shortcut is missing", self.found(False, True)[0][0]["message"])


if __name__ == "__main__":
    unittest.main()
