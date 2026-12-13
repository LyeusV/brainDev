"""core/fsUtil.py: atomic write, BOM-tolerant read, write boundary (also through links), file name gate."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from tests import helpers  # noqa: F401

from core import fsUtil  # noqa: E402


def junction(link: Path, target: Path) -> bool:
    """Make a directory junction (Windows, no admin needed) or a symlink elsewhere; False if not possible."""
    if os.name == "nt":
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        return r.returncode == 0
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except OSError:
        return False


class TestFsUtil(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.brain = self.root / "brain"
        self.brain.mkdir()
        self.outside = self.root / "outside"
        self.outside.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def testAtomicWriteTextAndBytes(self):
        f = self.brain / "a" / "b.md"
        fsUtil.atomicWrite(f, "line ç\n", root=self.brain)
        self.assertEqual(f.read_bytes(), "line ç\n".encode("utf-8"))  # no CRLF translation
        fsUtil.atomicWrite(f, b"\x00\x01")
        self.assertEqual(f.read_bytes(), b"\x00\x01")
        self.assertEqual([p.name for p in f.parent.iterdir()], ["b.md"])  # no temp file left

    def testFailedWriteKeepsOldFileAndNoTemp(self):
        f = self.brain / "n.md"
        f.write_text("old", encoding="utf-8")
        with mock.patch.object(fsUtil.os, "replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                fsUtil.atomicWrite(f, "new", root=self.brain)
        self.assertEqual(f.read_text(encoding="utf-8"), "old")
        self.assertEqual([p.name for p in self.brain.iterdir()], ["n.md"])

    def testRetriesLockedFile(self):
        f = self.brain / "n.md"
        real = os.replace
        calls = []

        def flaky(src, dst):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError(32, "locked")
            real(src, dst)
        with mock.patch.object(fsUtil.os, "replace", side_effect=flaky), mock.patch.object(fsUtil, "RETRY_WAIT", 0):
            fsUtil.atomicWrite(f, "x")
        self.assertEqual(len(calls), 3)
        self.assertEqual(f.read_text(encoding="utf-8"), "x")

    def testReadTextDropsBom(self):
        f = self.brain / "bom.md"
        f.write_bytes(b"\xef\xbb\xbf# Title\n")
        self.assertEqual(fsUtil.readText(f), "# Title\n")

    def testRefusesOutsideRoot(self):
        for path in (self.outside / "x.md", self.brain / ".." / "outside" / "x.md"):
            with self.assertRaises(fsUtil.WriteRefused):
                fsUtil.atomicWrite(path, "x", root=self.brain)
        self.assertEqual(list(self.outside.iterdir()), [])
        fsUtil.atomicWrite(self.outside / "x.json", "{}")  # no root: data outside the brain is allowed

    def testRefusesThroughJunction(self):
        link = self.brain / "projects"
        if not junction(link, self.outside):
            self.skipTest("cannot create a junction or symlink here")
        try:
            with self.assertRaises(fsUtil.WriteRefused):
                fsUtil.atomicWrite(link / "x.md", "x", root=self.brain)
            with self.assertRaises(fsUtil.WriteRefused):
                fsUtil.check(link / "sub" / "y.md", self.brain)  # not yet existing folder below the link
            self.assertEqual(list(self.outside.iterdir()), [])
        finally:
            os.rmdir(link)  # removes the junction only

    def testCaptureRefusesInboxLinkedOutside(self):
        from capture import capture
        if not junction(self.brain / "inbox", self.outside):
            self.skipTest("cannot create a junction or symlink here")
        try:
            with self.assertRaises(fsUtil.WriteRefused):
                capture.capture(self.brain, "some plain text note")
            self.assertEqual(list(self.outside.iterdir()), [])
        finally:
            os.rmdir(self.brain / "inbox")

    def testNameGate(self):
        for bad in ("CON", "nul.md", "Com1.txt", "lpt9", "a<b.md", 'a"b', "a|b", "a?b", "a*b", "a:b",
                    "tab\tname", "dot.", "space ", ""):
            self.assertIsNotNone(fsUtil.badName(bad), bad)
        for good in ("console.md", "com10.md", "nulls.md", ".gitkeep", "2026-12-13.md", "a.b.md"):
            self.assertIsNone(fsUtil.badName(good), good)
        with self.assertRaises(fsUtil.WriteRefused):
            fsUtil.atomicWrite(self.brain / "inbox" / "aux.md", "x", root=self.brain)
        with self.assertRaises(fsUtil.WriteRefused):
            fsUtil.atomicWrite(self.brain / "bad." / "x.md", "x", root=self.brain)

    def testCopyFile(self):
        src = self.outside / "pic.png"
        src.write_bytes(b"png")
        dst = self.brain / "inbox" / "pic.png"
        fsUtil.copyFile(src, dst, root=self.brain)
        self.assertEqual(dst.read_bytes(), b"png")
        self.assertEqual(int(dst.stat().st_mtime), int(src.stat().st_mtime))


if __name__ == "__main__":
    unittest.main()
