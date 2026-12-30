"""All or nothing (install/swap.py): an update or a rollback that is killed or meets a locked file at any step."""

import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from tests import ready
from tests.helpers import DATA, run

from core import fsUtil, paths  # noqa: E402
from install import deploy, rollback, swap, update  # noqa: E402

OPS = ("replace", "unlink", "rename", "mkdir", "rmdir")


class Killed(BaseException):
    """The process is gone: nothing below catches it."""


class Breaker:
    """Counts what changes the brain's files and breaks step number `at`: killed (that step and every later one do not
    happen), or locked (that file cannot be changed, whoever tries)."""

    def __init__(self, brain: Path, at: int, killed: bool):
        self.brain, self.at, self.killed = os.path.normcase(brain), at, killed
        self.count, self.locked, self.real = 0, None, {name: getattr(os, name) for name in OPS}

    def step(self, name, *args, **kw):
        places = [os.path.normcase(os.fspath(a)).removeprefix("\\\\?\\") for a in args[:2] if isinstance(a, (str, os.PathLike))]
        same = name == "rename" and len(set(places)) == 1  # only asks (swap.whyNot)
        if any(p.startswith(self.brain) for p in places) and not same:
            if self.count == self.at:
                self.locked = places[-1] if os.path.lexists(places[-1]) else places[0]
            self.count += 1
            if self.killed and self.locked:
                raise Killed()
            if self.locked in places:
                raise PermissionError(13, "in use", places[-1])
        return self.real[name](*args, **kw)

    def __enter__(self):
        steps = {name: lambda *a, _n=name, **kw: self.step(_n, *a, **kw) for name in OPS}
        self.patches = [mock.patch.object(os, name, step) for name, step in steps.items()]
        if own := getattr(pathlib, "_NormalAccessor", None):  # Python 3.10: Path keeps its own references to them
            self.patches += [mock.patch.object(own, name, staticmethod(step)) for name, step in steps.items()]
        self.patches.append(mock.patch.object(fsUtil, "RETRY_WAIT", 0))
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self.patches:
            p.stop()


class Tree(dict):
    """path -> bytes; a failed comparison names only the paths that differ."""

    def __repr__(self):
        return f"{len(self)} files {hash(frozenset(self.items())) % 10000}"


def differ(a: dict, b: dict) -> list[str]:
    return sorted(k for k in {*a, *b} if a.get(k) != b.get(k))


def tree(folder: Path) -> Tree:
    return Tree((rel, f.read_bytes()) for f in folder.rglob("*") if f.is_file() and "__pycache__" not in f.parts
            and not (rel := f.relative_to(folder).as_posix()).startswith(("trash/", paths.ROLLING)) and not f.name.startswith(".bt")
            and rel != ".brain/version.txt")


class TestEveryStep(unittest.TestCase):
    """A small brainDev in two versions; the brain goes from 1.0.0 to 2.0.0 and back."""

    NOTES = {"notes/a.md": "mine", "memory/profile.md": "me", "AGENTS.md": None, ".claude/settings.json": None}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.brain = self.root / "brain"
        for n, version in enumerate(("1.0.0", "2.0.0")):
            self.source(self.root / version, version, n)
        for patch in (mock.patch.object(update, "BACKUPS", self.root / "backups"), mock.patch.object(deploy, "restartPrograms"),
                      mock.patch.object(rollback, "restartPrograms"), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO())):
            patch.__enter__() if not hasattr(patch, "start") else patch.start()
            self.addCleanup((lambda p=patch: p.__exit__(None, None, None)) if not hasattr(patch, "start") else patch.stop)

    def source(self, dev: Path, version: str, n: int):
        files = {"VERSION": version, "README.md": f"readme {n}", "template/AGENTS.md": f"rules {n}\n<!-- user rules start -->\n<!-- user rules end -->\n",
                 "template/CLAUDE.md": "@AGENTS.md\n", "template/templates/task.md": f"task {n}\n", "template/notes/.gitkeep": "",
                 "template/memory/profile.md": "# Profile\n", "skills/brain-x/SKILL.md": f"skill {n}\n", "runtime/brain.py": f"# {n}\n",
                 "runtime/core/a.py": f"a = {n}\n", "runtime/core/same.py": "same = 1\n",
                 ("runtime/core/old.py", "runtime/fresh/new.py")[n]: "x = 1\n"}
        for rel, text in files.items():
            (dev / rel).parent.mkdir(parents=True, exist_ok=True)
            (dev / rel).write_bytes(text.encode())

    def deploy(self, version: str, backup: bool = True):
        dev = self.root / version
        with mock.patch.multiple(deploy, DEV_ROOT=dev, TEMPLATE=dev / "template", SOURCE=dev / "runtime", SKILLS=dev / "skills",
                                 MANAGED_FILES={n: dev / "template" / n for n in ("AGENTS.md", "CLAUDE.md")}):
            deploy.deploy(self.brain, makeBackup=backup)

    def make(self, *versions):
        """A brain made with the first version and updated to the others, with the user's things in it."""
        shutil.rmtree(self.brain, ignore_errors=True)
        shutil.rmtree(self.root / "backups", ignore_errors=True)
        shutil.copytree(self.root / versions[0] / "template", self.brain)
        for version in versions:
            self.deploy(version, version != versions[0])
            (self.brain / "notes" / "a.md").write_text("mine")
            settings = self.brain / ".claude" / "settings.json"
            settings.write_text(json.dumps({"model": "x", **json.loads(settings.read_text())}))
        return tree(self.brain)

    def testChangedDuringTheUpdate(self):
        """The backup of a big brain takes a while; sync, an agent or the user writes meanwhile: nothing of that is lost."""
        rules, skill = self.brain / "AGENTS.md", self.brain / ".claude/skills/brain-x/SKILL.md"

        def type_(rule):
            rules.write_text(rules.read_text().replace("<!-- user rules end -->", f"- {rule}\n<!-- user rules end -->"))
        for when, name in ((update, "backup"), (deploy.swap, "write"), (deploy.manifest, "keep")):
            with self.subTest(name):
                self.make("1.0.0")
                real, once = getattr(when, name), []

                def late(*a, real=real, once=once, **k):
                    if not once:
                        once.append(1)
                        type_("my new rule")
                        skill.write_text("my skill\n")
                        settings = self.brain / ".claude" / "settings.json"
                        settings.write_text(json.dumps({**json.loads(settings.read_text()), "model": "new"}))
                    return real(*a, **k)
                with mock.patch.object(when, name, late):
                    self.deploy("2.0.0")
                self.assertTrue(once)
                self.assertIn("rules 1\n", rules.read_text())
                self.assertIn("- my new rule\n", rules.read_text())
                self.assertEqual(json.loads((self.brain / ".claude" / "settings.json").read_text())["model"], "new")
                self.assertEqual(skill.read_text(), "skill 1\n")
                self.assertIn("my skill\n", [f.read_text() for f in (self.brain / "trash").rglob("SKILL.md")])
                self.assertFalse(update.unfinished(self.brain))

    def saved(self, *versions):
        """Like make, but copied from the first time: (state, a function that brings it back)."""
        state, copies = self.make(*versions), self.root / ("copy" + versions[-1])
        for name in ("brain", "backups"):
            if (self.root / name).is_dir():
                shutil.copytree(self.root / name, copies / name)

        def again():
            for name in ("brain", "backups"):
                shutil.rmtree(self.root / name, ignore_errors=True)
                if (copies / name).is_dir():
                    shutil.copytree(copies / name, self.root / name)
        return state, again

    def everyStep(self, again, work, after, killed: bool):
        for at in range(300):
            again()
            with Breaker(self.brain, at, killed) as breaker:
                try:
                    work()
                    ended = None
                except (Killed, SystemExit) as e:
                    ended = e
            with self.subTest(step=at, killed=killed, file=breaker.locked):
                if breaker.locked is None:
                    self.assertIsNone(ended)
                    self.assertGreater(at, 10)
                    return
                after(ended)
        self.fail("no end")

    def testUpdateKilledAtEveryStep(self):
        self.updateAtEveryStep(killed=True)

    def testUpdateLockedAtEveryStep(self):
        self.updateAtEveryStep(killed=False)

    def updateAtEveryStep(self, killed):
        fresh = self.make("2.0.0")
        updated = self.make("1.0.0", "2.0.0")
        self.assertEqual(differ(updated, fresh), [])
        before, again = self.saved("1.0.0")

        def after(ended):
            if isinstance(ended, SystemExit):  # one locked file: as if nothing had happened
                self.assertIn("brain was not updated", str(ended.code))
                self.assertEqual(differ(tree(self.brain), before), [])
                self.assertIsNone(update.unfinished(self.brain))
            elif killed and tree(self.brain) not in (before, fresh):
                self.assertTrue(update.unfinished(self.brain))
            self.deploy("2.0.0")  # just run it again
            self.assertEqual(differ(tree(self.brain), fresh), [])
            self.assertIsNone(update.unfinished(self.brain))
            for b in update.backups(self.brain):  # no backup holds a mix
                self.assertEqual(differ(tree(b), before), [])
        self.everyStep(again, lambda: self.deploy("2.0.0"), after, killed)

    def testBlockedAfterAKillIsStillAMix(self):
        """The try that repairs it is stopped by an open file: brain still knows that its files are of two versions."""
        before, again = self.saved("1.0.0")
        for repair in (lambda: self.deploy("2.0.0"), lambda: rollback.rollback(self.brain, None, False)):
            again()
            for at in range(100):
                with Breaker(self.brain, at, True), self.assertRaises(Killed):
                    self.deploy("2.0.0")
                if update.unfinished(self.brain):
                    break
                again()
            mix = tree(self.brain)
            with mock.patch.object(swap, "write", side_effect=swap.Blocked("open in a program")), self.assertRaises(SystemExit):
                repair()
            self.assertEqual(differ(tree(self.brain), mix), [])
            self.assertTrue(update.unfinished(self.brain))
            repair()
            self.assertIsNone(update.unfinished(self.brain))
            for b in update.backups(self.brain):
                self.assertEqual(differ(tree(b), before), [])

    def testRollbackOfEverythingKilledAtEveryStep(self):  # B5
        self.rollbackAtEveryStep(killed=True)

    def testRollbackOfEverythingLockedAtEveryStep(self):
        self.rollbackAtEveryStep(killed=False)

    def rollbackAtEveryStep(self, killed):
        old = self.make("1.0.0")
        self.make("1.0.0", "2.0.0")
        (self.brain / "notes" / "later.md").write_text("later")
        (self.brain / "extra").mkdir()
        (self.brain / "extra" / "e.md").write_text("e")
        now, copy = tree(self.brain), self.root / "copyBoth"
        for name in ("brain", "backups"):
            shutil.copytree(self.root / name, copy / name)

        def again():
            for name in ("brain", "backups"):
                shutil.rmtree(self.root / name, ignore_errors=True)
                shutil.copytree(copy / name, self.root / name)

        def after(ended):
            if not killed and ended is None:  # that file did not matter (a leftover it could not remove)
                self.assertEqual(differ(tree(self.brain), old), [])
                return
            if killed and paths.rollingBack(self.brain):
                self.assertTrue((self.brain / ".brain" / "brain.py").is_file())
                (self.brain / "notes").mkdir(exist_ok=True)
                (self.brain / "notes" / "between.md").write_text("written before the next command")
                rollback.resume(self.brain)
                rest = {k: v for k, v in tree(self.brain).items() if k != "notes/between.md"}
                self.assertEqual(differ(rest, old), [])
                kept = [f for f in self.brain.rglob("between.md")]
                self.assertEqual(len(kept), 1)
            else:
                self.assertIn(tree(self.brain), (now, old) if killed else (now,))
            self.assertFalse((self.brain / paths.ROLLING / "plan.json").exists())
            if not killed:
                self.assertIn("nothing was rolled back", str(ended.code))
                left = [f for f in (self.brain / paths.ROLLING).rglob("*") if f.is_file()]
                self.assertLessEqual(len(left), 3)  # only what is locked itself (a folder: what is in it); doctor --fix removes it
        self.everyStep(again, lambda: rollback.rollback(self.brain, None, False, whole=True), after, killed)
        again()
        rollback.rollback(self.brain, None, False, whole=True)
        self.assertEqual(differ(tree(self.brain), old), [])
        self.assertEqual(len(list((self.brain / "trash").glob("*/notes/later.md"))), 1)

    def testSystemRollbackKilledOrLockedAtEveryStep(self):
        now, again = self.saved("1.0.0", "2.0.0")
        rollback.rollback(self.brain, None, False)
        done = tree(self.brain)

        def after(ended):
            if killed:
                self.assertTrue(update.unfinished(self.brain) or tree(self.brain) in (now, done))
                rollback.rollback(self.brain, None, False)
                self.assertEqual(differ(tree(self.brain), done), [])
            else:
                if ended:
                    self.assertIn("nothing was rolled back", str(ended.code))
                self.assertEqual(differ(tree(self.brain), now if ended else done), [])
            self.assertIsNone(update.unfinished(self.brain))
        for killed in (True, False):
            self.everyStep(again, lambda: rollback.rollback(self.brain, None, False), after, killed)


class TestOpenFile(unittest.TestCase):
    """With a real installed brain and a real open file."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.brain, self.data = self.root / "brain", str(self.root / "data")
        ready.brain(self.brain)

    def cli(self, *args):
        return run(*args, data=self.data)

    def own(self, *args, brainPy=None):
        return subprocess.run([sys.executable, str(brainPy or self.brain / ".brain" / "brain.py"), *args], capture_output=True, text=True,
                              encoding="utf-8", env={**os.environ, "LOCALAPPDATA": self.data})

    def backups(self):
        return list((Path(self.data) / "brain" / "backups").glob("*/*"))

    def testBlockedUpdateSaysWhichFileAndMakesNoBackup(self):
        (self.brain / "AGENTS.md").write_text("old")
        skill = self.brain / ".claude" / "skills" / "brain-recap" / "SKILL.md"
        skill.write_text("old")
        before = tree(self.brain)
        os.chmod(skill, 0o444)
        try:
            blocked = [self.cli("deploy", str(self.brain))] if os.name == "nt" else []
        finally:
            os.chmod(skill, 0o644)
        if os.name == "nt":
            with open(skill, encoding="utf-8"):
                blocked.append(self.cli("deploy", str(self.brain)))
        for r in blocked:
            self.assertEqual(r.returncode, 1)
            self.assertIn(".claude/skills/brain-recap/SKILL.md is", r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            self.assertEqual((differ(tree(self.brain), before), self.backups()), ([], []))
        self.assertEqual(self.cli("deploy", str(self.brain)).returncode, 0)

    @unittest.skipUnless(os.name == "nt", "only Windows locks an open file")
    def testRollbackAllWithAnOpenFolderChangesNothing(self):
        (self.brain / "AGENTS.md").write_text("old")
        self.cli("deploy", str(self.brain))
        note = self.brain / "projects" / "p" / "note.md"
        note.parent.mkdir()
        note.write_text("x")
        before, trash = tree(self.brain), sorted((self.brain / "trash").rglob("*"))
        with open(note, encoding="utf-8"):
            r = self.own("rollback", "--all")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("projects/p/note.md is open in another program", r.stderr)
        self.assertEqual((differ(tree(self.brain), before), sorted((self.brain / "trash").rglob("*"))), ([], trash))
        self.assertEqual(self.own("rollback", "--all").returncode, 0)

    def testHalfUpdatedBrainSaysSoAndIsRepaired(self):
        (self.brain / "AGENTS.md").write_text("old")
        self.cli("deploy", str(self.brain))
        whole = tree(self.brain)
        for rel in ("core/fsUtil.py", "clients/link.py"):
            (self.brain / ".brain" / rel).unlink()
            for command in (["doctor"], ["status"], ["search", "x"]):
                r = self.own(*command)
                self.assertEqual(r.returncode, 1)
                self.assertIn("not complete", r.stderr)
                self.assertIn("notes are not touched", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
            if rel == "core/fsUtil.py":
                (self.brain / ".brain" / rel).write_bytes(whole[f".brain/{rel}"])
        r = self.own("rollback")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.own("doctor").returncode, 0)

    def testFilesOfTwoVersionsRunOnlyTheRepair(self):
        """A mix can load and fail later, half way through a command: brain asks for the mark of an unfinished update."""
        with mock.patch.object(update, "BACKUPS", Path(self.data) / "brain" / "backups"):
            file = self.brain / ".brain" / "tasks" / "cli.py"
            new = file.read_bytes()
            saved = update.backup(self.brain)
            update.begun(self.brain)
            self.assertIsNone(update.unfinished(self.brain))  # nothing written yet
            file.write_bytes(new + b"# other version\n")
            (file.parent / ".btx1.tmp").write_bytes(b"ha")
            self.assertEqual(update.unfinished(self.brain), saved)
            r = self.own("status")
            self.assertEqual((r.returncode, "cut short" in r.stderr, "brain update --force" in r.stderr), (1, True, True), r.stderr)
            r = self.cli("deploy", str(self.brain))  # the same version number, all other files right: not "up to date"
            self.assertIn("made before the update that was cut short", r.stdout)
            self.assertNotIn("not shipped", r.stdout)
            self.assertFalse((file.parent / ".btx1.tmp").exists())
            self.assertEqual((self.own("status").returncode, len(update.backups(self.brain))), (0, 1))

    def testCutShortRollbackIsFinishedByACompleteRuntime(self):
        """Of `rollback --all` only the plan is left to do and .brain/ is a mix; the next command, whichever, finishes it first."""
        with mock.patch.object(update, "BACKUPS", Path(self.data) / "brain" / "backups"):
            old = update.backup(self.brain)
            (self.brain / "notes" / "later.md").write_text("later")
            with mock.patch.object(rollback, "finish", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                rollback.rollback(self.brain, None, False, whole=True)
            self.assertTrue(paths.rollingBack(self.brain))
            (self.brain / ".brain" / "core" / "paths.py").write_text("")  # nothing here can be imported now
            r = self.own("search", "later")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("rolled back the whole brain", r.stderr)
            self.assertNotIn("rolled back", r.stdout)
            self.assertFalse((self.brain / paths.ROLLING).exists())
            self.assertEqual(differ(tree(self.brain), tree(old)), [])

    def testKilledBeforeTheSwapTheSameBackupIsMeant(self):
        with mock.patch.object(update, "BACKUPS", Path(self.data) / "brain" / "backups"):
            update.backup(self.brain)
            (self.brain / "notes" / "later.md").write_text("later")
            with mock.patch.object(rollback, "trashStamp", side_effect=Killed), self.assertRaises(Killed):
                rollback.rollback(self.brain, None, False, whole=True)
        self.assertEqual(len(self.backups()), 2)  # the newest holds later.md
        self.assertEqual(self.own("rollback", "--all").returncode, 0)
        self.assertFalse((self.brain / "notes" / "later.md").exists())

    def testWithoutTheMarkNothingStarts(self):
        (self.brain / "AGENTS.md").write_text("old")
        before = tree(self.brain)
        with mock.patch.object(update, "BACKUPS", Path(self.data) / "brain" / "backups"):
            (update.backupDir(self.brain) / update.UNFINISHED).mkdir(parents=True)
        r = self.cli("deploy", str(self.brain))
        self.assertEqual(r.returncode, 1)
        self.assertIn("error: nothing was changed", r.stderr)
        self.assertEqual(differ(tree(self.brain), before), [])

    def testRolledBackByAnOlderVersion(self):  # it leaves the mark; the next update still needs a backup of its own
        with mock.patch.object(update, "BACKUPS", self.root / "backups"):
            brainPy = self.brain / ".brain" / "brain.py"
            old = brainPy.read_bytes()
            update.backup(self.brain)
            update.begun(self.brain)
            brainPy.write_bytes(b"new")
            self.assertTrue(update.unfinished(self.brain))
            brainPy.write_bytes(old)
            self.assertIsNone(update.unfinished(self.brain))

    def testBackupOfTheLastWorkingVersionStays(self):
        with mock.patch.object(update, "BACKUPS", self.root / "backups"):
            version = self.brain / ".brain" / "version.txt"
            new = version.read_text()
            version.write_text("version: 0.0.1\n")
            old = update.backup(self.brain)
            version.write_text(new)
            with redirect_stdout(io.StringIO()):
                for _ in range(5):
                    update.backup(self.brain)
            self.assertEqual(len(update.backups(self.brain)), 4)
            self.assertIn(old, update.backups(self.brain))


if __name__ == "__main__":
    unittest.main()
