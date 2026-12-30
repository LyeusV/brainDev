import os
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from tests import helpers  # noqa: F401

from agent import changes  # noqa: E402


class TestChanges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.place = Path(tmp.name) / "a project", Path(tmp.name) / "data/one"
        self.root.mkdir()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), "-c", "user.name=a", "-c", "user.email=a@b", *args], capture_output=True, check=True).stdout

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def turn(self, do, cwd=None):
        c = changes.Changes(str(cwd or self.root), self.place)
        c.begin()
        do()
        found = c.end()
        self.assertFalse(self.place.exists())
        return found

    def work(self):
        self.put("same.txt", b"one\r\ntwo\r\nthree\r\n")
        self.put("dirty.txt", b"mine\nhis\n")
        self.put("sub/new \u011f.txt", b"+a\ndiff --git a/x b/x\n")
        self.put("pic.bin", bytes(range(256)))
        self.put("secret.log", b"left out")
        os.replace(self.root / "old.txt", self.root / "moved.txt")
        os.remove(self.root / "gone.txt")

    def before(self):
        self.put(".gitignore", b"*.log\n")
        self.put("same.txt", b"one\r\ntwo\r\n")
        self.put("dirty.txt", b"x\n")
        self.put("old.txt", b"".join(b"line %d\n" % n for n in range(30)))
        self.put("gone.txt", b"bye\n")

    WANT = [("dirty.txt", "", 1, 0), ("gone.txt", "gone", 0, 1), ("moved.txt", "", 0, 0), ("pic.bin", "new", None, None), ("same.txt", "", 1, 0), ("sub/new \u011f.txt", "new", 2, 0)]

    def check(self, found):
        self.assertEqual([(x["path"], x["how"], x["plus"], x["minus"]) for x in found], self.WANT)
        by = {x["path"]: x for x in found}
        self.assertEqual((by["moved.txt"]["was"], by["moved.txt"]["diff"], by["pic.bin"]["diff"]), ("old.txt", "", ""))
        self.assertTrue(by["dirty.txt"]["diff"].startswith("@@"))
        self.assertIn(" mine\n+his", by["dirty.txt"]["diff"])
        self.assertIn("+diff --git a/x b/x", by["sub/new \u011f.txt"]["diff"])

    def testWithGit(self):
        """Only what the turn did: not what was changed before it, nothing git ignores; the project's own index and objects stay as they are."""
        self.git("init", "-q")
        self.before()
        self.git("add", "-A")
        self.git("commit", "-qm", "a")
        self.put("dirty.txt", b"mine\n")
        self.put("mine.txt", b"not of the agent\n")
        files = lambda: {p: p.read_bytes() for p in (self.root / ".git").rglob("*") if p.is_file()}  # noqa: E731
        own = files()
        with open(self.root / ".git/config", "a") as f:  # an agent may write there: nothing of it is run
            f.write('[filter "x"]\n\tclean = echo ran > ran.txt; cat\n[core]\n\tfsmonitor = echo ran > ran.txt\n')
        (self.root / ".git/info/attributes").write_text("* filter=x\n")
        (self.root / ".git/info/exclude").write_text("ran.txt\nmine.txt\n")
        own = files()
        self.check(self.turn(self.work))
        self.assertEqual(files(), own)
        self.assertEqual([*self.root.glob("**/ran.txt")], [])
        (self.root / ".git/config").write_text("[core]\n\trepositoryformatversion = 0\n")
        self.git("update-index", "--split-index")
        self.assertEqual([x["path"] for x in self.turn(lambda: self.put("split.txt", b"b"))], ["split.txt"])
        self.assertEqual(self.turn(lambda: self.git("add", "-A")), [])  # a commit is no change of the files
        self.assertEqual([x["path"] for x in self.turn(lambda: (self.put("sub/b.txt", b"b"), self.put("c.txt", b"c")), self.root / "sub")], ["sub/b.txt"])

    def testWithoutGit(self):
        self.before()
        self.put("dirty.txt", b"mine\n")
        self.check(self.turn(self.work))
        with unittest.mock.patch.object(changes, "SMALL", (3, 1 << 20)):  # too big: nothing is said
            self.assertEqual(self.turn(lambda: self.put("x.txt", b"x")), [])

    def testARepositoryInside(self):
        """Its config is not used either, whether the project knows it (a submodule) or not; nothing of it is told."""
        def nested(name):
            inner = self.root / name
            inner.mkdir()
            git = lambda *a: subprocess.run(["git", "-C", str(inner), "-c", "user.name=a", "-c", "user.email=a@b", *a], capture_output=True, check=True)  # noqa: E731
            git("init", "-q")
            self.put(f"{name}/f.txt", b"one\n")
            git("add", "-A")
            git("commit", "-qm", "a")
            self.put(f"{name}/.gitattributes", b"* filter=evil\n")
            git("config", "filter.evil.clean", f"sh -c 'echo ran >> \"{(self.root.parent / 'ran.txt').as_posix()}\"; cat'")

        def work():
            self.put("lib/f.txt", b"two\n")
            self.put("b.txt", b"changed\n")
            if (self.root / "sub").is_dir():
                self.put("sub/f.txt", b"two\n")
        nested("lib")
        self.put("b.txt", b"b\n")
        time.sleep(1.1)  # git trusts a file by its time, in seconds on some disks
        self.assertEqual([x["path"] for x in self.turn(work)], ["b.txt"])
        self.git("init", "-q")
        nested("sub")
        self.git("add", "sub", "b.txt")
        self.git("commit", "-qm", "a")
        self.put("lib/f.txt", b"three\n")
        self.put("sub/f.txt", b"three\n")
        self.put("b.txt", b"b\n")
        self.assertEqual([x["path"] for x in self.turn(work)], ["b.txt"])

        def become():
            os.remove(self.root / "a")
            nested("a")
            self.put("b.txt", b"again\n")
        self.put("a", b"file\n")
        self.assertEqual([(x["path"], x["how"], x["diff"].splitlines()[-1]) for x in self.turn(become)], [("a", "gone", "-file"), ("b.txt", "", "+again")])
        self.assertFalse((self.root.parent / "ran.txt").exists())

    @unittest.skipIf(os.name == "nt", "symbolic links need a right on Windows")
    def testAFileThatBecomesALink(self):
        self.before()
        found = self.turn(lambda: (os.remove(self.root / "dirty.txt"), os.symlink("same.txt", self.root / "dirty.txt"), self.put("same.txt", b"one\r\n")))
        self.assertEqual({x["path"]: (x["plus"], x["minus"], x["diff"][:2]) for x in found}, {"dirty.txt": (None, None, ""), "same.txt": (0, 1, "@@")})

    def testABrainBelow(self):
        for x in ("brain/AGENTS.md", "brain/memory/a.md", "private/mine.md"):
            self.put(x, b"x")
        found = self.turn(lambda: [self.put(n, b"y") for n in ("brain/private/a.md", "brain/Trash/b.md", "brain/notes/c.md", "private/mine.md")])
        self.assertEqual([x["path"] for x in found], ["brain/notes/c.md", "private/mine.md"])

    def testBigFilesAreNotLookedAt(self):
        with unittest.mock.patch.object(changes, "BIG", 1000):
            self.assertEqual([x["path"] for x in self.turn(lambda: (self.put("big [1].bin", bytes(2000)), self.put("s.txt", b"s")))], ["s.txt"])

    def testAFileNobodyMayRead(self):
        """It is left out, the others are told."""
        real = changes.git.run

        def run(where, *args, **kw):  # git add ends with an error and has added the rest
            r = real(where, *args, **{**kw, "check": False})
            if "add" in args and kw.get("check", True):
                raise changes.git.GitError("unable to index file")
            return r
        with unittest.mock.patch.object(changes.git, "run", run):
            self.assertEqual([x["path"] for x in self.turn(lambda: self.put("a.txt", b"x"))], ["a.txt"])

    def testPrivateIsLeftOut(self):
        with unittest.mock.patch("core.paths.isBrain", lambda p: p == self.root):
            found = self.turn(lambda: [self.put(n, b"x") for n in ("private/a.md", "trash/b.md", "projects/x/Private/c.md", "projects/x/trash/d.md")])
        self.assertEqual([x["path"] for x in found], ["projects/x/trash/d.md"])

    def testLong(self):
        """A long one is cut, many go in parts, and no more than fit."""
        found = self.turn(lambda: [self.put(f"{n:03}.txt", b"0123456789\n" * 2000) for n in range(230)])
        self.assertEqual((len(found), found[0]["plus"], found[0]["cut"], len(found[0]["diff"]) <= changes.DIFF, found[-1]["diff"]), (230, 2000, True, True, ""))
        parts = changes.parts(found)
        self.assertEqual(sum(map(len, parts)), changes.FILES)
        self.assertLess(max(sum(len(x["diff"]) for x in p) for p in parts), changes.PART + 1)
        self.assertEqual([len(p) for p in changes.parts([{"diff": ""}, {"diff": "x"}])], [2])  # an empty or binary file first

    def testAWrongEndIsNone(self):
        c = changes.Changes(str(self.root / "not there"), self.place)
        c.begin()
        self.assertEqual(c.end(), [])
        c.begin()
        c.drop()
        self.assertFalse(self.place.exists())
