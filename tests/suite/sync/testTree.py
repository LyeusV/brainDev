"""sync/tree.py and sync/guard.py: a turn that is disturbed (a file open in a program, a kill, a note saved right then, odd
names, many notes gone) loses nothing on any machine and never sends a half state."""

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from tests import helpers
from tests.suite.sync.testMerge import Two
from tests.suite.sync.testSync import git, read, setMachine, write

from sync import guard, sync, tree

HOLD = ("import ctypes, sys, time\nfrom ctypes import wintypes\nk = ctypes.WinDLL('kernel32'); k.CreateFileW.restype = wintypes.HANDLE\n"
        "share = int(sys.argv[2]); h = k.CreateFileW(sys.argv[1], 0x80000000, share, None, 3, 0, None)\n"
        "print('held' if h not in (None, 0xffffffffffffffff, -1) else 'failed', flush=True); time.sleep(60)")


def hold(case: unittest.TestCase, path: Path, share: int) -> subprocess.Popen:
    """A program has the file open. share: 1 others may read it, 0 nobody."""
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(path), str(share)], stdout=subprocess.PIPE)
    case.addCleanup(lambda: (p.kill(), p.wait(), p.stdout.close()))
    case.assertEqual(p.stdout.readline().strip(), b"held")
    return p


class TestDisturbed(Two):
    def both(self) -> None:
        """A note changed on both machines, and work on the pc the other side has not seen yet."""
        self.share("notes/shared.md", "1\n2\n3\n4\n5\n6\n7\n")
        self.share("notes/old.md", "old\n")
        write(self.b, "notes/shared.md", "1\n2\n3\n4\n5\n6\nserver\n")
        write(self.b, "notes/fromServer.md", "s\n")
        sync.syncNow(self.b)
        write(self.a, "notes/shared.md", "pc\n2\n3\n4\n5\n6\n7\n")
        write(self.a, "notes/new.md", "only here\n")
        write(self.a, "notes/old.md", "old\nedited\n")

    def check(self) -> None:
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual([read(brain, f"notes/{n}.md") for n in ("shared", "new", "old", "fromServer")],
                             ["pc\n2\n3\n4\n5\n6\nserver\n", "only here\n", "old\nedited\n", "s\n"], brain.name)
        self.assertEqual(list(self.a.rglob("*.conflict-*")), [])
        self.assertFalse((sync.home(self.a) / tree.WAITING).exists())
        self.assertFalse((sync.home(self.a) / tree.INCOMING).exists())

    @unittest.skipUnless(os.name == "nt", "Windows only: a file open in a program cannot be replaced")
    def testFileOpenInAProgram(self):
        """0.24: `could not detach HEAD`; the next turn deleted the pc's new notes on every machine."""
        self.both()
        for share in (1, 0):
            p = hold(self, self.a / "notes/shared.md", share)
            for _ in range(2):
                self.assertIn(sync.tick(self.a), ("ok", "pushed"))  # everything else goes on
            self.assertEqual(list(sync.state(self.a)["waiting"]), ["notes/shared.md"])
            p.kill()
            p.wait()
        self.check()

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def testFileNobodyMayRead(self):
        write(self.a, "notes/locked.md", "l\n")
        write(self.a, "notes/free.md", "f\n")
        p = hold(self, self.a / "notes/locked.md", 0)
        sync.tick(self.a)
        self.assertIn("notes/free.md", git(self.remote, "ls-tree", "-r", "--name-only", "main"))
        now = time.time() + sync.WAITS + 5
        self.assertEqual([w["path"] for w in sync.warnings(self.a, now=now) if w["kind"] == "locked"], ["notes/locked.md"])
        p.kill()
        p.wait()
        self.meet()
        self.assertEqual(read(self.b, "notes/locked.md"), "l\n")

    def testEditedWhileItWaits(self):
        self.both()
        real = tree.replace
        with mock.patch.object(tree, "replace", side_effect=lambda b, new, target, want, *same:
                               (_ for _ in ()).throw(PermissionError()) if b == self.a and target.name == "shared.md" else real(b, new, target, want, *same)):
            sync.tick(self.a)
            write(self.a, "notes/shared.md", "pc\n2\n3 while it waited\n4\n5\n6\n7\n")
            sync.tick(self.a)
            sync.tick(self.b)
            self.assertEqual(read(self.b, "notes/shared.md"), "pc\n2\n3\n4\n5\n6\nserver\n")  # not sent back as our change
        self.meet()
        self.assertEqual(read(self.b, "notes/shared.md"), "pc\n2\n3 while it waited\n4\n5\n6\nserver\n")

    def testSavedBetweenTwoTries(self):
        """The program that held the note saves and closes it before the second try: its text is newer than what was compared."""
        self.share("notes/gone.md", "1\n")
        self.both()
        (self.b / "notes/gone.md").unlink()
        sync.syncNow(self.b)
        texts = {"shared.md": "pc\n2\n3 saved right then\n4\n5\n6\n7\n", "gone.md": "1\nsaved right then\n"}
        for name in ("replace", "unlink"):
            real = getattr(os, name)

            def first(*a, real=real, **k):
                rel = Path(a[-1]).name
                if rel in texts and Path(a[-1]).parent == Path(tree.fsUtil.longPath(self.a / "notes")):
                    write(self.a, f"notes/{rel}", texts.pop(rel))
                    raise PermissionError(5, "held")
                return real(*a, **k)
            patch = mock.patch.object(tree.os, name, first)
            patch.start()
            self.addCleanup(patch.stop)
        sync.tick(self.a)
        self.assertEqual(texts, {})
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual(read(brain, "notes/shared.md"), "pc\n2\n3 saved right then\n4\n5\n6\nserver\n")
            self.assertEqual(read(brain, "notes/gone.md"), "1\nsaved right then\n")

    def testSavedJustBeforeItIsReplaced(self):
        """The user saves the note while the new one is made safe on the disk: that text is merged, not replaced."""
        self.both()
        real, replace, now, texts = os.fsync, tree.replace, [""], {"shared.md": "pc\n2\n3 saved right then\n4\n5\n6\n7\n", "fromServer.md": "made here right then\n"}

        def slow(fd):
            real(fd)
            if now[0] in texts:
                write(self.a, f"notes/{now[0]}", texts.pop(now[0]))

        def one(brain, new, target, *a):
            now[0] = Path(target).name
            replace(brain, new, target, *a)
            now[0] = ""
        with mock.patch.object(tree.os, "fsync", slow), mock.patch.object(tree, "replace", one):
            sync.tick(self.a)
        self.assertEqual(texts, {})
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual(read(brain, "notes/shared.md"), "pc\n2\n3 saved right then\n4\n5\n6\nserver\n")
            found = "".join(p.read_text() for p in (brain / "notes").glob("fromServer*"))
            self.assertIn("made here right then\n", found)
            self.assertIn("s\n", found)

    def testEditedWhileItWaitsAndTheServerGoesOn(self):
        """What was saved while the file waited was only in the list; the server's next edit replaced it there."""
        for last in ("5 server again", None):  # another edit, or the note goes
            self.share("notes/open.md", "1\n\n2\n\n3\n\n4\n\n5\n")
            write(self.b, "notes/open.md", "1 server\n\n2\n\n3\n\n4\n\n5\n")
            sync.tick(self.b)
            real = tree.replace
            with mock.patch.object(tree, "replace", side_effect=lambda b, new, target, want, *same:
                                   (_ for _ in ()).throw(PermissionError()) if b == self.a and target.name == "open.md" else real(b, new, target, want, *same)):
                sync.tick(self.a)
                write(self.a, "notes/open.md", "1\n\n2\n\n3 saved here\n\n4\n\n5\n")
                sync.tick(self.a)
                if last:
                    write(self.b, "notes/open.md", read(self.b, "notes/open.md").replace("5", last))
                else:
                    (self.b / "notes/open.md").unlink()
                sync.tick(self.b)
                sync.tick(self.a)
            self.meet()
            for brain in (self.a, self.b):
                self.assertEqual(read(brain, "notes/open.md"), f"1 server\n\n2\n\n3 saved here\n\n4\n\n{last or 5}\n")
            self.assertEqual(list(self.a.rglob("*.conflict-*")), [])

    def testKilledAnywhere(self):
        """The process ends at each step of a turn that writes something; the next turn goes on."""
        self.both()
        code = ("import os, sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from sync import git, sync, tree\n"
                "left = [int(sys.argv[3])]\n"
                "def cut(f):\n"
                "    def g(*a, **k):\n"
                "        if left[0] == 0: os._exit(9)\n"
                "        left[0] -= 1\n"
                "        return f(*a, **k)\n"
                "    return g\n"
                "git.run, tree.replace, tree.writeWaiting = cut(git.run), cut(tree.replace), cut(tree.writeWaiting)\n"
                "sync.syncNow(Path(sys.argv[2]))")
        env = {**os.environ, "BRAIN_NO_SERVICE": "1"}
        step, codes = 0, []
        while not codes or codes[-1] == 9:  # each run is killed one or more steps later than the one before
            r = subprocess.run([sys.executable, "-c", code, str(helpers.RUNTIME), str(self.a), str(step)], capture_output=True, env=env)
            codes.append(r.returncode)
            self.assertIn(r.returncode, (0, 9), r.stderr[-600:])
            step += 1
            self.assertLess(step, 90)
        self.assertGreater(step, 20)
        self.check()

    def testNoteSavedDuringTheMerge(self):
        self.both()
        real = tree.merge

        def late(*a):
            write(self.a, "notes/shared.md", "pc\n2\n3\n4 typed now\n5\n6\n7\n")
            write(self.a, "notes/fromServer.md", "mine, same name\n")
            write(self.a, "notes/later.md", "later\n")
            return real(*a)
        with mock.patch.object(tree, "merge", side_effect=late):
            sync.syncNow(self.a)
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual(read(brain, "notes/shared.md"), "pc\n2\n3\n4 typed now\n5\n6\nserver\n")
            texts = [p.read_text() for p in (brain / "notes").glob("fromServer*")]
            self.assertEqual(sorted(texts), ["mine, same name\n", "s\n"])
            self.assertEqual(read(brain, "notes/later.md"), "later\n")

    def testUsersGitSettingsChangeNothing(self):
        config = Path(self.tmp.name) / "gitconfig"
        config.write_text("[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = nothing\n[core]\n\tautocrlf = true\n\thooksPath = "
                          + (Path(self.tmp.name) / "hooks").as_posix() + "\n\texcludesFile = " + (Path(self.tmp.name) / "ignore").as_posix()
                          + "\n\tattributesFile = " + (Path(self.tmp.name) / "attributes").as_posix() + "\n[merge]\n\trenames = true\n", encoding="utf-8")
        (Path(self.tmp.name) / "hooks").mkdir()
        (Path(self.tmp.name) / "ignore").write_text("*.zip\nbuild/\n", encoding="utf-8")
        (Path(self.tmp.name) / "attributes").write_text("*.md text eol=lf\n", encoding="utf-8")
        for name in ("pre-push", "post-checkout", "post-index-change"):
            f = Path(self.tmp.name) / "hooks" / name
            f.write_bytes(b"#!/bin/sh\nexit 1\n")
            f.chmod(0o755)
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(config)}):
            self.both()
            write(self.a, "notes/crlf.md", "a\r\nb\r\n")
            write(self.a, "resources/book.zip", "zip")
            write(self.a, "projects/app/build/how.md", "how\n")
            for brain in (self.a, self.b, self.a):
                self.assertIn(sync.tick(brain), ("ok", "pushed"))
        self.assertEqual([read(self.b, x) for x in ("notes/crlf.md", "resources/book.zip", "projects/app/build/how.md")],
                         ["a\r\nb\r\n", "zip", "how\n"])
        self.check()

    def testLineEndsChangedByAttributesAreNoEdit(self):
        write(self.a, ".gitattributes", "*.md text eol=crlf\n")
        write(self.a, "notes/x.md", "1\r\n2\r\n3\r\n")
        self.meet(clean=False)  # the older files take the new rule with the next turn
        self.meet()
        self.assertEqual(read(self.b, "notes/x.md"), "1\r\n2\r\n3\r\n")
        write(self.b, "notes/x.md", "1\r\n2\r\nserver\r\n")
        self.meet()
        self.assertEqual(read(self.a, "notes/x.md"), "1\r\n2\r\nserver\r\n")
        self.assertEqual(list(self.a.rglob("*.conflict-*")), [])


class TestNames(Two):
    def testTwoNotesOfOneDayAreNoConflict(self):
        write(self.a, "notes/note-2026-12-22.md", "about milk\n")
        write(self.b, "notes/note-2026-12-22.md", "about the server\n")
        self.meet()
        texts = {p.name: p.read_text() for p in (self.a / "notes").glob("note-*")}
        self.assertEqual(texts, {"note-2026-12-22.md": "about milk\n", "note-2026-12-22-2.md": "about the server\n"})

    def testTheSameNoteWrittenOnIsOneNote(self):
        write(self.a, "notes/note-2026-12-22.md", "one\n")
        write(self.b, "notes/note-2026-12-22.md", "one\ntwo\n")
        self.meet()
        self.assertEqual([p.read_text() for p in (self.a / "notes").glob("note-*")], ["one\ntwo\n"])

    def inRepo(self, files: dict) -> None:
        """Commit files with these names (None: delete) on the remote, as a Linux machine would."""
        add = b"".join((f"0 {'0' * 40}" if text is None else f"100644 {self.blob(text)}").encode() + f"\t{name}\0".encode()
                       for name, text in files.items())
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(self.tmp.name) / "ix"), **{f"GIT_{w}_{k}": "x" for w in ("AUTHOR", "COMMITTER")
                                                                                     for k in ("NAME", "EMAIL")}}
        do = lambda *a, **k: subprocess.run(["git", "-C", str(self.remote), "-c", "core.protectNTFS=false", *a], env=env,  # noqa: E731
                                            capture_output=True, check=True, **k).stdout.decode().strip()
        do("read-tree", "main")
        do("update-index", "-z", "--add", "--index-info", input=add)
        do("update-ref", "refs/heads/main", do("commit-tree", do("write-tree"), "-p", "main", "-m", "linux"))

    def blob(self, text: str) -> str:
        return subprocess.run(["git", "-C", str(self.remote), "hash-object", "-w", "--stdin"], input=text.encode(),
                              capture_output=True, check=True).stdout.decode().strip()

    def testNamesWindowsCannotHold(self):
        self.inRepo({"notes/a\\b.md": "backslash\n", "notes/what: now?.md": "colon\n", "notes/con.md": "device\n", "notes/end.": "dot\n", "notes/Idea.md": "big\n",
                     "notes/idea.md": "small\n", "notes/" + "x" * 150 + "/" + "y" * 150 + ".md": "long\n"})
        self.meet()
        texts = sorted(Path("\\\\?\\" + str(p) if os.name == "nt" else p).read_text() for p in map(Path, self.all(self.b)))
        self.assertEqual(texts, sorted(["backslash\n", "colon\n", "device\n", "dot\n", "big\n", "small\n", "long\n"]))
        names = git(self.remote, "ls-tree", "-r", "--name-only", "main", "notes/")
        self.assertNotIn(":", names)
        self.assertEqual(len({n.lower() for n in names.splitlines()}), 7)
        for brain in (self.a, self.b):  # the test's own cleanup cannot remove a long path
            for p in self.all(brain):
                os.unlink("\\\\?\\" + p if os.name == "nt" else p)
            for d in (brain / "notes").iterdir():
                if d.is_dir():
                    d.rmdir()

    def all(self, brain: Path) -> list[str]:
        root = "\\\\?\\" + str(brain / "notes") if os.name == "nt" else str(brain / "notes")
        return [os.path.join(top, f).removeprefix("\\\\?\\") for top, _, files in os.walk(root) for f in files]

    def testOnlyTheLettersOfANameChange(self):
        self.share("notes/Idea.md", "text\n")
        self.share("notes/Two.md", "two\n")
        self.inRepo({"notes/Idea.md": None, "notes/idea.md": "text\n", "notes/Two.md": None, "notes/two.md": "two\nmore\n"})
        self.meet()
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual({p.name: p.read_text() for p in (brain / "notes").iterdir()}, {"idea.md": "text\n", "two.md": "two\nmore\n"})

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def testOnlyTheLettersChangeWhileTheFileIsOpen(self):
        self.share("notes/Idea.md", "text\n")
        self.inRepo({"notes/Idea.md": None, "notes/idea.md": "text\n"})
        p = hold(self, self.a / "notes/Idea.md", 1)
        sync.tick(self.a)
        p.kill()
        p.wait()
        self.meet()
        self.assertEqual(read(self.a, "notes/idea.md"), "text\n")

    @unittest.skipUnless(os.name == "nt" or sys.platform == "darwin", "one file only where the letters do not count")
    def testOnlyTheLettersChangeWhileAnEditWaits(self):
        """What was saved while the file was open, merged but not in place yet, goes along to the new name."""
        rest = "".join(f"\nline {n}\n" for n in range(9))
        self.share("notes/open.md", "1\n\n2\n\n3\n" + rest)
        write(self.b, "notes/open.md", "1 server\n\n2\n\n3\n" + rest)
        sync.tick(self.b)
        real = tree.replace
        with mock.patch.object(tree, "replace", side_effect=lambda b, new, target, want, *same:
                               (_ for _ in ()).throw(PermissionError()) if b == self.a and target.name.lower() == "open.md" else real(b, new, target, want, *same)):
            sync.tick(self.a)
            write(self.a, "notes/open.md", "1\n\n2\n\n3 saved here\n" + rest)
            sync.tick(self.a)
            self.inRepo({"notes/open.md": None, "notes/Open.md": "1 server\n\n2 again\n\n3\n" + rest})
            sync.tick(self.a)
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual(read(brain, "notes/Open.md"), "1 server\n\n2 again\n\n3 saved here\n" + rest)

    def testALinkInThePlaceOfAWaitingFile(self):
        """Its text was not in git: every turn failed from then on."""
        self.share("notes/open.md", "1\n")
        write(self.b, "notes/open.md", "1 server\n")
        sync.tick(self.b)
        real = tree.replace
        with mock.patch.object(tree, "replace", side_effect=lambda b, new, target, want, *same:
                               (_ for _ in ()).throw(PermissionError()) if b == self.a and target.name == "open.md" else real(b, new, target, want, *same)):
            sync.tick(self.a)
        (self.a / "notes/open.md").unlink()
        try:
            os.symlink("somewhere/else.md", self.a / "notes/open.md")
        except OSError:
            self.skipTest("this user may not make links")
        self.meet()
        self.assertFalse((sync.home(self.a) / tree.WAITING).exists())
        for brain in (self.a, self.b):  # the link stays, the server's text is beside it
            self.assertEqual(os.readlink(brain / "notes/open.md").replace("\\", "/"), "somewhere/else.md")
            self.assertEqual([read(brain, f"notes/{f.name}") for f in (brain / "notes").glob("open.conflict-*.md")], ["1 server\n"])

    def testAFixedNameThatAnotherFileHas(self):
        """git dropped notes/foo- without a word when notes/foo:/ got its name."""
        self.inRepo({"notes/foo:/a.md": "in the folder\n", "notes/foo-": "a file\n"})
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual((read(brain, "notes/foo-/a.md"), read(brain, "notes/foo--file")), ("in the folder\n", "a file\n"))

    def testFileHereFolderThereInOtherLetters(self):
        write(self.a, "projects/shop", "a file\n")
        write(self.b, "projects/Shop/shop.md", "a folder\n")
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual((read(brain, "projects/Shop/shop.md"), read(brain, "projects/shop-file")), ("a folder\n", "a file\n"))

    def testFileHereFolderThere(self):
        write(self.a, "projects/shop", "a file\n")
        write(self.b, "projects/shop/shop.md", "a folder\n")
        self.meet()
        self.assertEqual(read(self.a, "projects/shop/shop.md"), "a folder\n")
        self.assertEqual(read(self.a, "projects/shop-file"), "a file\n")

    def testARepositoryInsideTheBrainIsSaid(self):
        for name, commit in (("one", True), ("empty", False)):  # one without a commit made `git add` fail: nothing synced
            repo = self.a / "projects" / name
            repo.mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            write(repo, "f.txt", "x\n")
            if commit:
                git(repo, "add", "-A")
                git(repo, "-c", "user.name=x", "-c", "user.email=x", "commit", "-qm", "x")
        write(self.a, "notes/n.md", "n\n")
        self.meet(clean=False)
        self.assertEqual(read(self.b, "notes/n.md"), "n\n")
        self.assertEqual([w["path"] for w in sync.warnings(self.a) if w["kind"] == "repo"], ["projects/empty", "projects/one"])
        self.assertFalse((self.b / "projects/one").exists())

    def testBothUpdatedBrain(self):
        for version, names in (("0.24.0", ("a", "b")),):
            write(self.a, ".brain/version.txt", f"version: {version}\n")
            for n in names:
                write(self.a, f".brain/{n}.py", f"{n} {version}\n")
        self.meet()
        for brain, version, names in ((self.a, "0.25.0", ("a", "c")), (self.b, "0.25.1", ("a", "d"))):
            write(brain, ".brain/version.txt", f"version: {version}\ndeployed: {brain.name}\n")
            (brain / ".brain/b.py").unlink()
            for n in names:
                write(brain, f".brain/{n}.py", f"{n} {version}\n")
        self.meet()
        self.assertEqual({p.name: p.read_text().split("\n")[0] for p in (self.a / ".brain").iterdir()},
                         {"version.txt": "version: 0.25.1", "a.py": "a 0.25.1", "d.py": "d 0.25.1"})

    def testBothUpdatedBrainAndOwnFilesStay(self):
        """Only what brain itself ships (manifest.json) is taken from one side."""
        skill, own = ".claude/skills/brain-{}/SKILL.md", ".brain/myNotes.md"

        def version(brain, number, *files):
            write(brain, ".brain/version.txt", f"version: {number}\ndeployed: {brain.name}\n")
            write(brain, ".brain/manifest.json", json.dumps({"files": dict.fromkeys(files, "x")}))
            for f in files:
                write(brain, f, f"{f} {number}\n")
        version(self.a, "0.24.0", ".brain/a.py", ".brain/b.py", skill.format("old"))
        self.meet()
        for brain, number in ((self.a, "0.25.1"), (self.b, "0.25.0")):
            (brain / ".brain/b.py").unlink()
            version(brain, number, ".brain/a.py", skill.format("old"), *([".brain/c.py"] if number == "0.25.0" else []))
        write(self.b, own, "mine\n")
        write(self.b, skill.format("mine"), "my skill\n")
        write(self.a, skill.format("here"), "my other skill\n")
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual([read(brain, f) for f in (own, skill.format("mine"), skill.format("here"), ".brain/a.py", skill.format("old"))],
                             ["mine\n", "my skill\n", "my other skill\n", ".brain/a.py 0.25.1\n", skill.format("old") + " 0.25.1\n"], brain.name)
            self.assertFalse([f for f in ("b.py", "c.py") if (brain / ".brain" / f).exists()])


class TestSameNames(Two):
    """Two machines give the same name on the same day; what belongs together stays together."""

    def testCaptureItsTextAndItsPicture(self):
        for brain, who in ((self.a, "pc"), (self.b, "laptop")):
            write(brain, "inbox/capture-2026-12-23.md", f"# {who}\nraw: inbox/.raw/capture-2026-12-23.md\n![[shot.png|300]] ![[inbox/shot.png]]\n")
            write(brain, "inbox/capture-2026-12-23-0900.md", f"# later {who}\n")
            write(brain, "inbox/.raw/capture-2026-12-23.md", f'card: "[[capture-2026-12-23]]"\nlong text of {who}\n')
            write(brain, "inbox/shot.png", f"\0picture of {who}")
            write(brain, f"diary/of-{who}.md", "- [[capture-2026-12-23]], [[inbox/capture-2026-12-23|it]], [[capture-2026-12-23-0900]]\n")
        self.meet()
        for brain in (self.a, self.b):
            for who in ("pc", "laptop"):
                end = "" if who == "pc" else "-2"  # the pc sent first
                card = read(brain, f"inbox/capture-2026-12-23{end}.md")
                self.assertEqual(card, f"# {who}\nraw: inbox/.raw/capture-2026-12-23{end}.md\n![[shot{end}.png|300]] ![[inbox/shot{end}.png]]\n")
                self.assertEqual(read(brain, f"inbox/.raw/capture-2026-12-23{end}.md"), f'card: "[[capture-2026-12-23{end}]]"\nlong text of {who}\n')
                self.assertEqual(read(brain, f"inbox/shot{end}.png"), f"\0picture of {who}")
                self.assertEqual(read(brain, f"diary/of-{who}.md"),
                                 f"- [[capture-2026-12-23{end}]], [[inbox/capture-2026-12-23{end}|it]], [[capture-2026-12-23-0900{end}]]\n")
        self.assertEqual(list(self.a.rglob("*.conflict-*")), [])

    def testTheCardOfACapturedFileNamesItsOwnFile(self):
        for brain, who in ((self.a, "pc"), (self.b, "laptop")):
            write(brain, "inbox/invoice.pdf", f"\0{who}")
            write(brain, f"inbox/capture-2026-12-23-{'0900' if who == 'pc' else '1000'}.md", f"---\nfile: invoice.pdf\n---\n# {who}\n")
            write(brain, f"notes/{who}.md", "file: invoice.pdf\n")  # another folder's
        self.meet()
        for brain in (self.a, self.b):
            for who, time_, end in (("pc", "0900", ""), ("laptop", "1000", "-2")):
                self.assertEqual(read(brain, f"inbox/capture-2026-12-23-{time_}.md"), f"---\nfile: invoice{end}.pdf\n---\n# {who}\n")
                self.assertEqual(read(brain, f"inbox/invoice{end}.pdf"), f"\0{who}")
                self.assertEqual(read(brain, f"notes/{who}.md"), "file: invoice.pdf\n")

    def testMarkdownLinksFollowTheNewName(self):
        for brain, who in ((self.a, "pc"), (self.b, "laptop")):
            write(brain, "projects/shop/my image.png", f"\0{who}")
            write(brain, "attachments/image.png", f"\0{who}")
            write(brain, f"projects/shop/{who}.md", "![a](my%20image.png) ![b](<my image.png>) ![c](../../attachments/image.png \"t\") "
                                                    "![d](image.png) ![e](https://x.io/attachments/image.png) [f](#my)\n")
            write(brain, "attachments/image (1).png", f"\0{who}")
            write(brain, f"notes/{who}.md", "![](../attachments/image%20(1).png)\n")
        self.meet()
        for brain in (self.a, self.b):
            self.assertIn("![a](my%20image.png) ", read(brain, "projects/shop/pc.md"))
            self.assertEqual(read(brain, "projects/shop/laptop.md"),
                             "![a](my%20image-2.png) ![b](<my image-2.png>) ![c](../../attachments/image-2.png \"t\") "
                             "![d](image.png) ![e](https://x.io/attachments/image.png) [f](#my)\n")
            self.assertEqual(read(brain, "projects/shop/my image-2.png"), "\0laptop")
            new = next(p.name for p in (brain / "attachments").glob("image (1)-*.png"))
            self.assertEqual(read(brain, "notes/laptop.md").replace("%28", "(").replace("%29", ")"), f"![](../attachments/{new.replace(' ', '%20')})\n")

    def testBothMoveATaskToTheSameProject(self):
        text = "---\nstatus: active\nproject: {}\n---\n# Paint the wall\n\nred\n\nblue\n"
        self.share("projects/app/task-2026-12-23.md", text.format("app"))
        for brain, old, new in ((self.a, "red", "dark red"), (self.b, "blue", "light blue")):
            (brain / "projects/app/task-2026-12-23.md").unlink()
            write(brain, "projects/shop/task-2026-12-23.md", text.format("shop").replace(old, new))
        self.meet()
        self.assertEqual([p.relative_to(self.a).as_posix() for p in self.a.rglob("task-*")], ["projects/shop/task-2026-12-23.md"])
        self.assertEqual(read(self.a, "projects/shop/task-2026-12-23.md"), text.format("shop").replace("red", "dark red").replace("blue", "light blue"))


class TestLossBrake(Two):
    def testMovedAndEditedNotesAreNotGone(self):
        """A pair of git processes for every note and every new note: 60 notes took a minute, over 200 stopped the sync."""
        rels = [f"n{i}.md" for i in range(230)]
        for n, rel in enumerate(rels):
            write(self.a, f"notes/{rel}", f"# note {n}\n" + "".join(f"line {n} {k}\n" for k in range(5)))
        self.meet()
        for rel in rels:
            write(self.a, f"areas/work/{rel}", "---\nstatus: active\n---\n" + read(self.a, f"notes/{rel}"))
            (self.a / "notes" / rel).unlink()
        real, calls = tree.git.run, []
        with mock.patch.object(tree.git, "run", side_effect=lambda *a, **k: calls.append(a) or real(*a, **k)):
            self.assertEqual(sync.tick(self.a), "pushed")
            self.assertEqual(sync.tick(self.b), "ok")
        self.assertLess(len(calls), 100)
        self.assertEqual(len(list((self.b / "areas/work").iterdir())), 230)
        self.assertFalse((self.b / "trash").exists())

    def testManyTrashedAndEmptied(self):
        """The other machine was off, or both happened between two turns: nobody asks."""
        import contextlib, io  # noqa: E401, PLC0415
        from trash import trash  # noqa: PLC0415
        for between in (True, False):
            rels = [f"notes/m{i}.md" for i in range(guard.FEW + 5)]
            for rel in rels:
                write(self.a, rel, f"text of {rel}\n")
            self.meet()
            with contextlib.redirect_stdout(io.StringIO()):
                trash.move(self.a, rels)
                if between:
                    self.assertEqual(sync.tick(self.a), "pushed")
                trash.empty(self.a, yes=True)
            self.assertEqual(sync.tick(self.a), "pushed")
            self.assertEqual(sync.tick(self.b), "ok")
            self.assertEqual([p for p in (self.b / "notes").glob("m*")] if (self.b / "notes").exists() else [], [])
            self.assertEqual(guard.record(self.a), {})
        write(self.a, "notes/m1.md", "again\n")  # made anew: guarded like before
        self.meet()
        (self.a / "notes/m1.md").unlink()
        self.meet()
        self.assertEqual([p.read_text() for p in (self.b / "trash").rglob("m1.md")], ["again\n"])

    def testAFewGoToTheTrash(self):
        self.share("notes/x.md", "text\n")
        write(self.a, "notes/moved.md", "one\ntwo\nthree\n")
        self.meet()
        (self.a / "notes/x.md").unlink()
        (self.a / "notes/moved.md").rename(self.a / "notes/renamed.md")
        write(self.a, "notes/renamed.md", "one\ntwo\nthree\nfour\n")
        self.meet()
        kept = [p.relative_to(self.b).as_posix() for p in (self.b / "trash").rglob("*.md")]
        self.assertEqual(len(kept), 1)
        self.assertTrue(kept[0].endswith("-deleted/notes/x.md"))
        self.assertEqual(read(self.b, kept[0]), "text\n")
        self.assertEqual([w["paths"] for w in sync.warnings(self.a) if w["kind"] == "lost"], [kept])

    def testANewNoteDoesNotStandForGoneOnes(self):
        """Tasks share almost every line but the user's: one new task made 30 gone ones look merged."""
        text = "---\ntype: task\nstatus: inbox\nowner:\ndue:\n---\n# {}\n\n<!-- status: inbox, active -->\n\n## Notes\n"
        rels = [f"tasks/task-2026-12-19-{i}.md" for i in range(guard.FEW + 5)]
        for rel in rels:
            write(self.a, rel, text.format(f"job {rel}"))
        self.meet()
        (self.a / rels[0]).unlink()
        write(self.a, "tasks/task-2026-12-23.md", text.format("bread"))
        self.meet()
        self.assertEqual([p.name for p in (self.b / "trash").rglob("*.md")], ["task-2026-12-19-0.md"])
        for rel in rels[1:]:
            (self.a / rel).unlink()
        write(self.a, "tasks/task-2026-12-23-1000.md", text.format("milk"))
        self.assertIn("14 notes are gone", sync.tick(self.a))

    def testTasksOfAProject(self):
        """Their `Project:` line is the same: one new task stood for all that were gone. And a task that got a new title and a
        project in one save is no lost one."""
        from tasks import tasks  # noqa: PLC0415
        write(self.a, "projects/shop/shop.md", "# Shop\n")
        made = [tasks.add(self.a, f"job {i}", project="shop") for i in range(3)]
        inbox = tasks.add(self.a, "buy milk")
        self.meet()
        for rel in made[:2]:
            (self.a / rel).unlink()
        tasks.add(self.a, "another job", project="shop")
        t = tasks.load(self.a, self.a / inbox)
        tasks.edit(self.a, inbox, t["hash"], title="order the milk", project="shop")
        self.meet()
        self.assertEqual(sorted(p.name for p in (self.b / "trash").rglob("*.md")), sorted(Path(rel).name for rel in made[:2]))

    def testRawTextOfAMovedCard(self):
        """A long capture is two files of one name: the moved card stood for its raw text, which was gone without a word."""
        from capture import capture  # noqa: PLC0415
        (self.a / "inbox").mkdir(exist_ok=True)
        card = capture.captureText(self.a, self.a / "inbox", "a long text " * 300, "")
        self.meet()
        (self.a / "resources").mkdir(exist_ok=True)
        os.rename(card, self.a / "resources" / card.name)
        (self.a / "inbox/.raw" / card.name).unlink()
        self.meet()
        [copy] = [p for p in (self.b / "trash").rglob("*.md")]
        self.assertEqual((copy.parent.name, copy.read_text(encoding="utf-8").count("a long text")), (".raw", 300))

    def testNotesInTheTopFolder(self):
        """Obsidian puts new notes and pictures there."""
        for rel in ("Untitled.md", "Pasted image 1.png", "notes/x.md"):
            write(self.a, rel, f"text of {rel}\n")
        self.meet()
        for rel in ("Untitled.md", "Pasted image 1.png", "notes/x.md"):
            (self.a / rel).unlink()
        self.meet()
        self.assertEqual(sorted(p.name for p in (self.b / "trash").rglob("*.*")), ["Pasted image 1.png", "Untitled.md", "x.md"])

    def testAnOldVersionInTheTrashIsNotTheNote(self):
        """brain undo puts the undone version of a living note into the trash; emptying it let the note itself go in silence."""
        from trash import trash  # noqa: PLC0415
        for emptied in (True, False):
            write(self.a, "notes/z.md", f"the note {emptied}\n")
            self.meet()
            write(self.a, "trash/2026-12-23-1000-replaced/notes/z.md", "another version\n")
            if emptied:
                trash.empty(self.a, True)
            (self.a / "notes/z.md").unlink()
            self.meet()
            self.assertIn(f"the note {emptied}\n", [p.read_text(encoding="utf-8") for p in (self.b / "trash").rglob("z.md")])

    def testAnUndoneVersionStandsForNoNote(self):
        """The same with a name brain gave, with half of its lines, and with its whole text, put there long ago."""
        texts = {"notes/note-2026-12-23.md": "own words\n", "notes/half.md": "one\ntwo\nthree\n", "notes/same.md": "the same\n"}
        for rel, text in texts.items():
            write(self.a, rel, text)
        write(self.a, "trash/2026-12-20-1000-replaced/notes/same.md", texts["notes/same.md"])
        self.meet()
        write(self.a, "trash/2026-12-23-1000-replaced/notes/note-2026-12-23.md", "other words\n")
        write(self.a, "trash/2026-12-23-1000-replaced/notes/half.md", "one\ntwo\nfour\n")
        for rel in texts:
            (self.a / rel).unlink()
        self.meet()
        kept = {p.name: p.read_text() for p in (self.b / "trash").rglob("*.md") if "-deleted" in str(p)}
        self.assertEqual(kept, {rel[6:]: text for rel, text in texts.items()})

    def testUndoneNotesAreNotLost(self):
        """Notes a session made and wrote on after the last sync, then brain undo: they are in the trash, as the user wanted."""
        from undo import journal  # noqa: PLC0415
        rels = [f"notes/made{i}.md" for i in range(guard.FEW + 2)]
        journal.started(self.a, "codex", {"session_id": "sessMADE"})
        for text in ("one of {}\n", "something else of {}\n"):
            journal.prompted(self.a, "codex", {"session_id": "sessMADE"})
            for rel in rels:
                write(self.a, rel, text.format(rel))
            journal.stopped(self.a, "codex", {"session_id": "sessMADE"})
            if text.startswith("one"):
                self.meet()
        s = journal.find(self.a, "sessMADE")
        journal.apply(self.a, s, journal.plan(self.a, s))
        self.meet()
        self.assertFalse((self.b / rels[0]).exists())
        self.assertEqual(len(list((self.b / "trash").rglob("made*.md"))), len(rels))
        self.assertEqual([w for w in sync.warnings(self.a) if w["kind"] == "lost"], [])

    def testMovedWithAnOldVersionInTheTrash(self):
        write(self.a, "notes/x.md", "one\ntwo\nthree\n")
        write(self.a, "trash/2026-12-20-1000/notes/x.md", "one\ntwo\nthree\n")
        self.meet()
        (self.a / "notes/x.md").unlink()
        write(self.a, "areas/renamed.md", "one\ntwo\nthree\nfour\n")
        self.meet()
        self.assertEqual([w for w in sync.warnings(self.a) if w["kind"] == "lost"], [])

    def testDeletedHereEditedThereWithALikeNoteElsewhere(self):
        """Two projects with a rules.md of one template: the edit went into the other project's file."""
        from trash import trash  # noqa: PLC0415
        lines = "# Rules\n" + "".join(f"- rule {i}\n" for i in range(6))
        self.share("projects/one/rules.md", lines + "- of one\n")
        trash.moveOne(self.a, self.a / "projects/one/rules.md", "2026-12-23-1000")
        write(self.a, "projects/two/rules.md", lines + "- of two\n")
        write(self.b, "projects/one/rules.md", "# Rules\n- new\n" + lines[8:] + "- of one\n")
        self.meet()
        for brain in (self.a, self.b):
            self.assertEqual(read(brain, "projects/two/rules.md"), lines + "- of two\n")
            self.assertIn("- new\n", read(brain, "projects/one/rules.md"))

    def testANewNoteTakesNoNameThatSyncStillKnows(self):
        from core import names  # noqa: PLC0415
        (self.a / "notes").mkdir(exist_ok=True)
        first = names.claim(self.a / "notes", "note", self.a)
        first.write_text("the old text\n", encoding="utf-8")
        self.meet()
        first.unlink()  # not through the trash
        second = names.claim(self.a / "notes", "note", self.a)
        self.assertNotEqual(second.name, first.name)
        second.write_text("something else\n", encoding="utf-8")
        self.meet()
        self.assertEqual([p.read_text(encoding="utf-8") for p in (self.b / "trash").rglob("*.md")], ["the old text\n"])

    def testAFolderWithLfsAndIgnoreRules(self):
        """A project downloaded as a ZIP: git-lfs stopped the other machine, or put a pointer in the file's place."""
        real = os.environ | {"GIT_CONFIG_COUNT": "3"}
        for n, (key, value) in enumerate((("filter.lfs.clean", "false"), ("filter.lfs.smudge", "false"), ("filter.lfs.required", "true"))):
            real |= {f"GIT_CONFIG_KEY_{n}": key, f"GIT_CONFIG_VALUE_{n}": value}
        write(self.a, "resources/arm/.gitattributes", "*.pdf filter=lfs diff=lfs merge=lfs -text\n")
        write(self.a, "resources/arm/.gitignore", "docs/\nnode_modules/\n")
        write(self.a, "resources/arm/node_modules/x/README.md", "x\n")
        write(self.a, "resources/arm/docs/how.md", "how\n")
        write(self.a, "resources/arm/private/docs/mine.md", "mine\n")
        write(self.a, "resources/arm/manual.pdf", "%PDF the real file\n")
        with mock.patch.dict(os.environ, real):
            self.meet(clean=False)
            self.assertEqual(read(self.b, "resources/arm/manual.pdf"), "%PDF the real file\n")
            from doctor import doctor  # noqa: PLC0415
            said = [m for _, m in doctor.check(self.a) if "a .gitignore beside them" in m]
        self.assertEqual(len(said), 1)
        self.assertIn("2 notes stay only on this machine", said[0])
        self.assertIn("resources/arm/docs/how.md", said[0])
        self.assertNotIn("mine.md", said[0])

    LOGO = b"\x89PNG\r\n\x1a\n\0\r\n\n"

    def asBefore(self) -> None:
        """Both machines as 0.28.0 left them."""
        for x in (self.a, self.b):
            (x / ".git" / tree.ATTRIBUTES).unlink(missing_ok=True)

    def testPicturesInAProjectWithLineEndRules(self):
        """`* text` in a downloaded project: git changed the line ends in its pictures too."""
        for n, rule in enumerate(("text eol=lf", "text eol=crlf", "eol=lf", "eol=crlf")):
            with self.subTest(rule=rule):
                logo, note = f"resources/[{n}] app/img/logo.PNG", f"resources/[{n}] app/how.md"
                write(self.a, f"resources/[{n}] app/.gitattributes", f"* {rule}\n")
                (self.a / logo).parent.mkdir()
                (self.a / logo).write_bytes(self.LOGO)
                write(self.a, note, "how\n")
                self.meet(clean=False)
                self.assertEqual((self.b / logo).read_bytes(), self.LOGO)
                os.utime(self.b / logo, (1e9, 1e9))  # git looks into it again
                self.meet(clean=False)
                self.assertEqual([(x / logo).read_bytes() for x in (self.a, self.b)], [self.LOGO] * 2)

    def testPicturesBrokenByAnOlderVersionAreMended(self):
        self.olderVersion("text eol=lf")

    def testPicturesBrokenByAnOlderVersionAreMendedCrlf(self):
        self.olderVersion("text eol=crlf")

    def testPicturesBrokenByAnOlderVersionAreMendedOnlyEol(self):
        self.olderVersion("eol=crlf")

    def olderVersion(self, rule):
        rules = [m / ".git" / tree.ATTRIBUTES for m in (self.a, self.b)]
        for n, first in enumerate((self.a, self.b)):  # the machine updated first
            with self.subTest(rule=rule, first=first.name):
                for f in rules:
                    f.write_bytes(b"# mine")
                logo = f"resources/{n}/logo.png"
                with mock.patch.object(tree, "keepBytes", return_value=[]):
                    write(self.a, f"resources/{n}/.gitattributes", f"* {rule}\n")
                    (self.a / logo).write_bytes(self.LOGO)
                    self.meet(clean=False)
                    self.assertNotEqual((self.b / logo).read_bytes(), self.LOGO)
                sync.syncNow(first)
                self.meet(clean=False)
                self.meet(clean=False)
                self.assertEqual([(x / logo).read_bytes() for x in (self.a, self.b)], [self.LOGO] * 2)
                self.assertEqual(list(self.a.rglob("*.conflict-*")), [])
                self.assertTrue(rules[0].read_bytes().startswith(b"# mine\n*."))

    def testAFileThatLooksLikeGitsWorkIsKeptWhereItStarted(self):
        """Every line end of the original is CRLF, as if git had written it."""
        self.asBefore()
        data = b"solid x\r\nfacet\r\n"
        with mock.patch.object(tree, "keepBytes", return_value=[]):
            write(self.a, "resources/p/.gitattributes", "* text eol=crlf\n")
            (self.a / "resources/p/part.stl").write_bytes(data)
            self.meet(clean=False)
        self.meet(clean=False)
        self.meet(clean=False)
        self.assertEqual([(x / "resources/p/part.stl").read_bytes() for x in (self.a, self.b)], [data] * 2)

    @unittest.skipUnless(os.name == "nt", "Windows only: a file nobody else may read")
    def testAPictureHeldOpenIsMendedLater(self):
        self.heldOpen("text eol=lf", (0, self.a), (0, self.b))

    @unittest.skipUnless(os.name == "nt", "Windows only: a file nobody else may read")
    def testAPictureHeldOpenIsMendedLaterCrlf(self):
        self.heldOpen("text eol=crlf", (0, self.a), (0, self.b), (1, self.b))

    @unittest.skipUnless(os.name == "nt", "Windows only: a file nobody else may read")
    def testAPictureHeldOpenIsMendedLaterOnlyEol(self):
        self.heldOpen("eol=crlf", (0, self.a), (0, self.b))

    def heldOpen(self, rule, *cases):
        """Whoever holds it, and on whichever machine: the other pictures travel whole meanwhile, and this one after it."""
        for n, (share, here) in enumerate(cases):
            with self.subTest(rule=rule, share=share, here=here.name):
                self.asBefore()
                logo, open_ = f"resources/{n}/logo.png", f"resources/{n}/open.png"
                with mock.patch.object(tree, "keepBytes", return_value=[]):
                    write(self.a, f"resources/{n}/.gitattributes", f"* {rule}\n")
                    for name in (logo, open_):
                        (self.a / name).write_bytes(self.LOGO)
                    self.meet(clean=False)
                p = hold(self, here / open_, share)
                for x in (self.a, self.b, self.a):
                    sync.syncNow(x)
                self.assertEqual([(x / logo).read_bytes() for x in (self.a, self.b)], [self.LOGO] * 2)
                p.kill()
                p.wait()
                self.meet(clean=False)
                self.meet(clean=False)
                for x in (self.a, self.b):
                    self.assertEqual((x / open_).read_bytes(), self.LOGO)
                    self.assertEqual(tree.readWaiting(x).get("paths", {}), {})

    def testAStopBeforeTheRulesStartsOver(self):
        self.asBefore()
        with mock.patch.object(tree, "keepBytes", return_value=[]):
            write(self.a, "resources/p/.gitattributes", "* text eol=crlf\n")
            (self.a / "resources/p/logo.png").write_bytes(self.LOGO)
            self.meet(clean=False)
        for x in (self.a, self.b):
            with mock.patch.object(tree, "lookAgain", side_effect=tree.GitError("stopped")), self.assertRaises(tree.GitError):
                sync.commitLocal(x, sync.config(x))
        self.meet(clean=False)
        self.meet(clean=False)
        self.assertEqual([(x / "resources/p/logo.png").read_bytes() for x in (self.a, self.b)], [self.LOGO] * 2)

    def testPicturesInAFreshClone(self):
        """git itself made the clone, by the rules of the folder; the new computer bears the name of the old one."""
        for n, rule in enumerate(("text eol=crlf", "eol=crlf")):
            with self.subTest(rule=rule):
                logo = f"resources/{n}/logo.png"
                write(self.a, f"resources/{n}/.gitattributes", f"* {rule}\n")
                (self.a / logo).write_bytes(self.LOGO)
                sync.syncNow(self.a)
                new = Path(self.tmp.name) / f"new{n}"
                git(self.tmp.name, "-c", "core.autocrlf=false", "clone", "-q", str(self.remote), str(new))
                self.assertNotEqual((new / logo).read_bytes(), self.LOGO)
                setMachine(new, "pc")
                sync.turnOn(new)
                sync.syncNow(new)
                sync.syncNow(self.a)
                self.assertEqual([(x / logo).read_bytes() for x in (self.a, new)], [self.LOGO] * 2)

    def testAPointerFromAnOlderVersionBecomesTheFile(self):
        git(self.a, "config", "core.trustctime", "false")  # Linux: else git sees the change by it
        write(self.a, "resources/arm/.gitattributes", "*.pdf filter=lfs -text\n")
        write(self.a, "resources/arm/manual.pdf", "pointer!\n")
        os.utime(self.a / "resources/arm/manual.pdf", (1e9, 1e9))
        self.meet(clean=False)
        write(self.a, "resources/arm/manual.pdf", "realfile\n")  # as long and as old: git takes it for what it has
        os.utime(self.a / "resources/arm/manual.pdf", (1e9, 1e9))
        self.meet(clean=False)
        self.assertEqual(read(self.b, "resources/arm/manual.pdf"), "pointer!\n")
        sync.updateState(self.a, repos=None)  # as an older version left it
        self.meet(clean=False)
        self.assertEqual(read(self.b, "resources/arm/manual.pdf"), "realfile\n")

    def testNamesInPrivateAreNotInTheWarnings(self):
        write(self.a, "private/bankName.md", "x\n")
        sync.updateState(self.a, tooBig=["private/bankName.md"], lost=["private/bankName.md"])
        said = " ".join(w["text"] for w in sync.warnings(self.a))
        self.assertIn("a file in private/ is over 95 MB", said)
        self.assertNotIn("bankName", said)
        self.assertNotIn("bankName", str(guard.stop([f"private/bankName{i}.md" for i in range(12)], "here")))

    def testAConflictInPrivateIsNotNamed(self):
        from sync import hooks  # noqa: PLC0415
        self.share("private/bankName.md", "v1\n")
        write(self.a, "private/bankName.md", "one\n")
        write(self.b, "private/bankName.md", "two\n")
        sync.tick(self.b)
        said = "\n".join(hooks.start(self.a))
        self.assertIn("1 conflict copies made (a file in private/)", said)
        out = helpers.run("sync", "status", "--brain", str(self.a)).stdout
        self.assertIn("conflict copies: a file in private/", out)
        sync.updateState(self.a, tooBig=["private/bankName.pdf"], lost=["trash/2026-12-23-1000-deleted/private/bankName.md"])
        out += helpers.run("sync", "status", "--json", "--brain", str(self.a)).stdout
        self.assertIn('"a file in private/"', out)
        self.assertNotIn("bankName", said + out)

    def testTrashingAndEmptyingTheTrashIsNoLoss(self):
        from trash import trash  # noqa: PLC0415
        self.share("notes/x.md", "text\n")
        trash.moveOne(self.a, self.a / "notes/x.md", "2026-12-22-1000")
        self.meet()
        (self.a / "trash/2026-12-22-1000/notes/x.md").unlink()
        self.meet()
        self.assertEqual([w for w in sync.warnings(self.a) if w["kind"] == "lost"], [])
        self.assertEqual(list((self.b / "trash").rglob("*.md")) if (self.b / "trash").exists() else [], [])

    def testAnEmptiedNoteKeepsItsText(self):
        self.share("notes/x.md", "text\n")
        (self.a / "notes/x.md").write_bytes(b"\0" * 5)  # a power cut
        self.meet()
        self.assertEqual([p.read_text() for p in (self.b / "trash").rglob("x.md")], ["text\n"])

    def many(self) -> list[str]:
        rels = [f"notes/n{i}.md" for i in range(guard.FEW + 5)]
        for rel in rels:
            write(self.a, rel, f"text of {rel}\n")
        self.meet()
        for rel in rels:
            (self.a / rel).unlink()
        return rels

    def testSessionStartSaysWhySyncStopped(self):
        from sync import hooks  # noqa: PLC0415
        self.many()
        lines = "\n".join(hooks.start(self.a))
        self.assertIn("brain sync now restore", lines)
        self.assertNotIn("offline", lines)

    def testManyStopTheSync(self):
        rels = self.many()
        write(self.a, "notes/other.md", "o\n")
        self.assertIn("sync now restore", sync.tick(self.a))
        self.assertIn("sync now restore", sync.tick(self.a))
        sync.tick(self.b)
        self.assertTrue(all((self.b / rel).is_file() for rel in rels))
        sync.syncNow(self.a, "restore")
        self.meet()
        self.assertTrue(all(read(self.a, rel) == f"text of {rel}\n" for rel in rels))
        self.assertEqual(read(self.b, "notes/other.md"), "o\n")

    def testManyEmptiedStopTheSync(self):
        rels = self.many()
        for rel in rels:
            write(self.a, rel, "")
        self.assertIn("gone or empty", sync.tick(self.a))
        sync.syncNow(self.a, "restore")
        self.meet()
        self.assertTrue(all(read(self.b, rel) == f"text of {rel}\n" for rel in rels))

    def testManyOnPurpose(self):
        rels = self.many()
        sync.syncNow(self.a, "deleted")
        self.meet()
        self.assertFalse(any((self.b / rel).exists() for rel in rels))
        self.assertEqual(len(list((self.b / "trash").rglob("n*.md"))), len(rels))

    def testManyFromAnotherMachine(self):
        """An older version there has no brake."""
        for answer in ("restore", "deleted"):
            rels = self.many()
            with mock.patch.object(guard, "FEW", 1000), mock.patch.object(guard, "keepCopies", return_value=[]):
                self.assertEqual(sync.tick(self.a), "pushed")
            write(self.b, "notes/b.md", f"b {answer}\n")
            self.assertIn("another machine", sync.tick(self.b))
            self.assertTrue(all((self.b / rel).is_file() for rel in rels))
            sync.syncNow(self.b, answer)
            self.meet()
            self.assertEqual([(self.a / rel).exists() for rel in rels], [answer == "restore"] * len(rels))
            self.assertEqual(len(list((self.a / "trash").rglob("n*.md"))) if answer == "deleted" else 0, len(rels) if answer == "deleted" else 0)
            self.assertEqual(read(self.a, "notes/b.md"), f"b {answer}\n")

    def testManyEmptiedOnAnotherMachine(self):
        """It has no brake for them (until 0.26.9)."""
        rels = self.many()
        for rel in rels:
            write(self.a, rel, "\0\0\0\0")
        with mock.patch.object(guard, "FEW", 1000), mock.patch.object(guard, "keepCopies", return_value=[]):
            self.assertEqual(sync.tick(self.a), "pushed")
        self.assertIn("gone or empty on another machine", sync.tick(self.b))
        self.assertTrue(all(read(self.b, rel) == f"text of {rel}\n" for rel in rels))
        sync.syncNow(self.b, "restore")
        self.meet()
        self.assertTrue(all(read(self.a, rel) == f"text of {rel}\n" for rel in rels))

    def testOldCopiesThatLeftTheTrashExcuseNoLoss(self):
        rels = [f"notes/n{i}.md" for i in range(guard.FEW + 5)]
        for rel in rels:
            write(self.a, rel, f"text of {rel}\n")
            write(self.a, f"trash/2026-12-20-1000/{rel}", f"old text of {rel}\n")
        self.meet()
        with mock.patch.object(guard, "FEW", 1000), mock.patch.object(guard, "keepCopies", return_value=[]):
            for folder in ("trash/2026-12-20-1000", "."):
                for rel in rels:
                    (self.a / folder / rel).unlink()
                self.assertEqual(sync.tick(self.a), "pushed")
        self.assertIn("another machine", sync.tick(self.b))
        self.assertTrue(all((self.b / rel).is_file() for rel in rels))


class TestLimits(unittest.TestCase):
    def testATimeLimitHoldsThoughAChildKeepsThePipe(self):
        import tempfile  # noqa: PLC0415
        from sync import git as brainGit  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            start = time.monotonic()
            with self.assertRaisesRegex(brainGit.GitError, "timed out"):
                brainGit.run(Path(d), "-c", "alias.slow=!sleep 30", "slow", timeout=1)
            self.assertLess(time.monotonic() - start, 12)


if __name__ == "__main__":
    unittest.main()
