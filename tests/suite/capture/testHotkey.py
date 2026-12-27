"""brain hotkey: what the doctor says when the key is on but would not work (nothing real is touched)."""

import json
import struct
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


class TestClipboardAge(unittest.TestCase):
    def testOldCopyIsOfferedOff(self):
        from capture import sources  # noqa: PLC0415
        limit = sources.CLIP_FRESH
        self.assertTrue(sources.isFresh(8, 7, (8, 100.0), 100.0 + limit))
        self.assertFalse(sources.isFresh(8, 7, (8, 100.0), 101.0 + limit))
        self.assertFalse(sources.isFresh(8, 8, (8, 100.0), 101.0))  # already captured
        self.assertTrue(sources.isFresh(9, 7, (8, 100.0), 101.0 + limit))  # copied just now, not yet told
        self.assertTrue(sources.isFresh(8, 7, None, 9999.0))  # nobody watched: its age is unknown


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class TestWindow(unittest.TestCase):
    """The real window, never shown (off the screen): the field and the enlarged picture."""

    def setUp(self):
        import tkinter as tk  # noqa: PLC0415
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(str(e))
        self.addCleanup(self.root.destroy)
        self.root.withdraw()

    def testEveryLetterShowsWhenTheFieldIsFull(self):
        import tkinter as tk  # noqa: PLC0415
        from capture import window  # noqa: PLC0415
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry("200x40-4000-4000")
        entry = tk.Entry(top, font=("Segoe UI", 15), bd=0, highlightthickness=0, insertwidth=2)
        entry.place(x=0, y=0, width=200, height=32)
        self.root.update()
        for letter in "burda neden hem iki tane terminal var bakalim" * 2:
            entry.insert("insert", letter)
            self.root.tk.call("tk::EntrySeeInsert", entry)
            window.keepCursorIn(entry)
            x, _y, w, _h = entry.tk.splitlist(entry.tk.call(entry, "bbox", "end"))
            self.assertGreater(w, 0)
            self.assertLessEqual(x + w, 200)
        self.assertGreater(entry.index("@0"), 0)
        entry.icursor(entry.index("@0") + 2)  # in the middle of what shows: nothing moves
        left = entry.index("@0")
        window.keepCursorIn(entry)
        self.assertEqual(entry.index("@0"), left)
        entry.delete(0, "end")
        window.keepCursorIn(entry)

    def testPictureOpensLargeAndEscGoesBack(self):
        from capture import window, winApi  # noqa: PLC0415
        png = winApi.dibToPng(struct.pack("<IiiHHIIiiII", 40, 3000, -40, 1, 32, 0, 0, 0, 0, 0, 0) + bytes(3000 * 40 * 4))[0]
        popup = window.Popup(self.root, Path("."), warm=True)
        with mock.patch.object(winApi, "workArea", return_value=(-9000, -9000, -8000, -8400)):  # 1000 x 600, off the screen
            popup.enlarge({"png": png})
        self.root.update()
        label = popup.viewer.winfo_children()[0]
        self.assertEqual((label.picture.width(), popup.viewer.winfo_width()), (1000, 1000))
        popup.close = mock.Mock()
        popup.escape(mock.Mock(state=0))
        self.assertIsNone(popup.viewer)
        popup.close.assert_not_called()
        popup.enlarge({"png": b"not a picture"})
        self.assertIsNone(popup.viewer)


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
