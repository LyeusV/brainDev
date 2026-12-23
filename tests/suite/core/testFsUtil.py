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
    def testOneStrayByteLeavesTheRest(self):
        text = "\u00fc\u011f\u015f \u00e7al\u0131\u015fma\n"
        self.assertEqual(fsUtil.decode(text.encode("utf-8") + b"g\xfcn"), text + "g\u00fcn")
        self.assertEqual(fsUtil.decode(text.encode("cp1254")), text)
        self.assertEqual(fsUtil.decode(b"\xef\xbb\xbfa"), "a")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.brain = self.root / "brain"
        self.brain.mkdir()
        self.outside = self.root / "outside"
        self.outside.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    @unittest.skipUnless(os.name == "posix", "file modes")
    def testModes(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "a"
            fsUtil.atomicWrite(f, "x")
            self.assertEqual(f.stat().st_mode & 0o777, 0o666 & ~fsUtil.UMASK)
            f.chmod(0o750)
            fsUtil.atomicWrite(f, "y")
            self.assertEqual(f.stat().st_mode & 0o777, 0o750)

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

    def testExpectedTextOrNothing(self):
        """expect: a file saved by somebody else since it was read is not written over, also while it was in use."""
        f = self.brain / "n.md"
        f.write_bytes(b"\xef\xbb\xbfone\r\n")
        fsUtil.atomicWrite(f, "two\n", keepNewlines=True, expect="one\n")
        self.assertEqual(f.read_bytes(), b"\xef\xbb\xbftwo\r\n")
        for expect in ("one\n", None):
            with self.assertRaises(fsUtil.Changed):
                fsUtil.atomicWrite(f, "three\n", expect=expect)
        with self.assertRaises(fsUtil.Changed):
            fsUtil.atomicWrite(self.brain / "gone.md", "x", expect="was here")

        def inUse(src, dst):
            f.write_bytes(b"theirs\n")
            raise PermissionError(32, "in use")
        with mock.patch.object(fsUtil.os, "replace", side_effect=inUse), mock.patch.object(fsUtil, "RETRY_WAIT", 0):
            with self.assertRaises(fsUtil.Changed):
                fsUtil.atomicWrite(f, "mine\n", expect="two\n")
        self.assertEqual(f.read_bytes(), b"theirs\n")
        fsUtil.atomicWrite(self.brain / "new.md", "x", expect=None)
        self.assertEqual(sorted(p.name for p in self.brain.iterdir()), ["n.md", "new.md"])

    def testSideBySideKeepsTheOrder(self):
        for n in (0, 3, 100):
            self.assertEqual(list(fsUtil.sideBySide(lambda x: x * 2, list(range(n)))), [x * 2 for x in range(n)])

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

    @unittest.skipUnless(os.name == "nt", "Windows only: junctions")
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

    @unittest.skipUnless(os.name == "nt", "Windows only: junctions")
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

    def testNameGateMore(self):
        for bad in ("CONIN$", "conout$.txt", "COM¹", "lpt³.md"):
            self.assertIsNotNone(fsUtil.badName(bad), bad)

    @unittest.skipUnless(os.name == "nt", "Windows only: junctions")
    def testGateChecksFoldersWhenRootIsALink(self):
        alias = self.root / "alias"
        if not junction(alias, self.brain):
            self.skipTest("cannot create a junction or symlink here")
        try:  # root spelled through a link: the new folder names are still checked
            with self.assertRaises(fsUtil.WriteRefused):
                fsUtil.check(self.brain / "CON" / "x.md", alias)
            fsUtil.check(self.brain / "inbox" / "x.md", alias)
        finally:
            os.rmdir(alias)

    def testRefusesSymlinkedFile(self):
        target = self.brain / "target.md"
        target.write_text("target", encoding="utf-8")
        link = self.brain / "memory.md"
        with mock.patch.object(Path, "is_symlink", lambda p: p.name == "memory.md"):  # runs without symlink rights
            with self.assertRaises(fsUtil.WriteRefused):
                fsUtil.atomicWrite(link, "new", root=self.brain)
        self.assertFalse(link.exists())
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("file symlinks need Developer Mode or admin here")
        with self.assertRaises(fsUtil.WriteRefused):
            fsUtil.atomicWrite(link, "new", root=self.brain)
        with self.assertRaises(fsUtil.WriteRefused):
            fsUtil.atomicWrite(link, "new")  # also outside the brain (dotfiles-managed settings)
        self.assertTrue(link.is_symlink())
        self.assertEqual(target.read_text(encoding="utf-8"), "target")

    def testShortTempNameAndStaleTemps(self):
        f = self.brain / ("n" * 200 + ".md")
        seen = []
        real = os.replace

        def spy(src, dst):
            seen.append(Path(src).name)
            real(src, dst)
        with mock.patch.object(fsUtil.os, "replace", side_effect=spy):
            fsUtil.atomicWrite(f, "x")
        self.assertTrue(seen[0].startswith(fsUtil.TEMP_PREFIX) and len(seen[0]) < 20, seen[0])
        old = self.brain / "daily" / f"{fsUtil.TEMP_PREFIX}abc{fsUtil.TEMP_SUFFIX}"
        old.parent.mkdir()
        old.write_text("half")
        new = self.brain / f"{fsUtil.TEMP_PREFIX}new{fsUtil.TEMP_SUFFIX}"
        new.write_text("in progress")
        os.utime(old, (0, 0))
        self.assertEqual(fsUtil.staleTemps(self.brain), [old])
        fsUtil.removeTemp(old)
        fsUtil.removeTemp(f)  # never a note
        self.assertFalse(old.exists())
        self.assertTrue(f.exists())

    def testNoRetryOnReadOnly(self):
        f = self.brain / "ro.md"
        f.write_text("old", encoding="utf-8")
        os.chmod(f, 0o444)
        calls = []

        def locked(src, dst):
            calls.append(1)
            raise PermissionError(5, "denied")
        try:
            with mock.patch.object(fsUtil.os, "replace", side_effect=locked):
                with self.assertRaises(PermissionError):
                    fsUtil.atomicWrite(f, "new")
        finally:
            os.chmod(f, 0o666)
        self.assertEqual(len(calls), 1)

    def testKeepNewlinesForUserFiles(self):
        f = self.outside / "config.toml"
        f.write_bytes(b"\xef\xbb\xbfa = 1\r\nb = 2\r\n")
        fsUtil.atomicWrite(f, "a = 1\nb = 3\n", keepNewlines=True)
        self.assertEqual(f.read_bytes(), b"\xef\xbb\xbfa = 1\r\nb = 3\r\n")
        lf = self.outside / "lf.toml"
        lf.write_bytes(b"a = 1\n")
        fsUtil.atomicWrite(lf, "a = 2\n", keepNewlines=True)
        self.assertEqual(lf.read_bytes(), b"a = 2\n")
        fsUtil.atomicWrite(self.outside / "new.toml", "x\n", keepNewlines=True)
        self.assertEqual((self.outside / "new.toml").read_bytes(), b"x\n")

    def testCopyFile(self):
        src = self.outside / "pic.png"
        src.write_bytes(b"png")
        dst = self.brain / "inbox" / "pic.png"
        fsUtil.copyFile(src, dst, root=self.brain)
        self.assertEqual(dst.read_bytes(), b"png")
        self.assertEqual(int(dst.stat().st_mtime), int(src.stat().st_mtime))

    def testMessagesNameNoPrivateFile(self):
        hidden = "a file in private/"
        for text, want in (("pathspec 'private/my'secret.md' did not match", f"pathspec {hidden} did not match"),
                           ("cannot read private/Ahmet'in notu.md: denied", f"cannot read {hidden}: denied"),
                           ("'C:/Lye's brain/private/a b.md' is locked, 'notes/x.md' too", f"{hidden} is locked, 'notes/x.md' too"),
                           ('open "private/x y\'s.md" failed, "notes/a.md" fine', f'open {hidden} failed, "notes/a.md" fine'),
                           ("can't read C:\\b\\Private\\x.md: no", f"can't read {hidden}: no"),
                           ("unable to unlink 'private/parents' notes.md': in use", f"unable to unlink {hidden}: in use"),
                           ("fatal: Unable to process path private/parents' papers, (2026).md\nx", f"fatal: Unable to process path {hidden}\nx"),
                           ("fatal: Unable to process path notes/a.md", "fatal: Unable to process path notes/a.md"),
                           ("'private/a.md' and 'notes/x.md' differ", f"{hidden} and 'notes/x.md' differ"),
                           ("can't open 'private/a.md' or 'private/b'c.md'", f"can't open {hidden} or {hidden}")):
            self.assertEqual(fsUtil.hidePrivate(text), want)
        for text in ("nothing in private/ (hidden)", "secrets go to `private/`.", "files in private/, and more", "see 'private/'"):
            self.assertEqual(fsUtil.hidePrivate(text), text)


if __name__ == "__main__":
    unittest.main()
