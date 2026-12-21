"""Safe update: deploy --check, backups, rollback, trial, update check and notice."""

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from tests.helpers import BRAIN, ROOT, run


from install import manifest, update  # noqa: E402

DEV = ROOT


class TestUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.brain = self.root / "brain"
        self.data = str(self.root / "data")
        run("init", str(self.brain), data=self.data)

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        return run(*args, data=self.data)

    def backups(self):
        root = Path(self.data) / "brain" / "backups"
        return [b for d in root.iterdir() for b in d.iterdir()] if root.is_dir() else []

    def testCheckListsChangesAndWritesNothing(self):
        r = self.cli("deploy", str(self.brain), "--check")
        self.assertIn("no file changes", r.stdout)
        (self.brain / "AGENTS.md").write_text("old")
        r = self.cli("deploy", str(self.brain), "--check")
        self.assertIn("update AGENTS.md", r.stdout)
        self.assertEqual((self.brain / "AGENTS.md").read_text(), "old")
        self.assertEqual(self.backups(), [])

    def testVersionFile(self):
        info = update.installed(self.brain)
        self.assertEqual(info["version"], (DEV / "VERSION").read_text().strip())
        self.assertNotIn("source", info)  # a machine path: never in the synced brain (K12)
        state = json.loads((Path(self.data) / "brain" / "update.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(state["source"]), DEV)

    def testOtherMachinesSourceIsIgnored(self):
        update.STATE_FILE = self.root / "state.json"  # this machine knows no source
        vfile = self.brain / ".brain" / "version.txt"
        vfile.write_text(vfile.read_text() + "source: C:\\Other\\brainDev\n")  # an old deploy on another PC
        self.assertEqual(update.sourceFor(self.brain), "")
        state, _, _ = update.compare(self.brain)
        self.assertIn("no update source on this machine", state)
        vfile.write_text(vfile.read_text() + f"source: {DEV}\n")  # old line, path exists here: still used
        self.assertEqual(update.sourceFor(self.brain), str(DEV))

    def testNoChangeNoBackup(self):
        r = self.cli("deploy", str(self.brain))
        self.assertIn("already up to date", r.stdout)
        self.assertEqual(self.backups(), [])

    def testBackupKeepsLastThree(self):
        for i in range(4):
            (self.brain / "AGENTS.md").write_text(f"old {i}")
            r = self.cli("deploy", str(self.brain))
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.backups()), 3)

    def testDeployRemovesOldOwnedFilesKeepsLocal(self):
        old = self.brain / ".claude" / "skills" / "brain-gone"
        old.mkdir()
        (old / "SKILL.md").write_text("x")
        (self.brain / ".brain" / "gone.py").write_text("x")
        mf = self.brain / ".brain" / "manifest.json"  # both shipped by an earlier deploy
        data = json.loads(mf.read_text(encoding="utf-8"))
        for rel in (".claude/skills/brain-gone/SKILL.md", ".brain/gone.py"):
            data["files"][rel] = manifest.digest(rel, b"x")
        mf.write_text(json.dumps(data), encoding="utf-8")
        mine = self.brain / ".brain" / "myNote.txt"  # never shipped: left
        mine.write_text("mine")
        local = self.brain / "skillsLocal" / "brain-check-memory.md"
        local.write_text("my addition")
        self.cli("deploy", str(self.brain))
        self.assertFalse(old.exists())
        self.assertFalse((self.brain / ".brain" / "gone.py").exists())
        self.assertFalse((self.brain / "trash").exists())  # unchanged since deploy: no copy needed
        self.assertEqual(mine.read_text(), "mine")
        self.assertEqual(local.read_text(), "my addition")

    def testRollbackRestoresSystemKeepsNotes(self):
        (self.brain / "AGENTS.md").write_text("old")
        self.cli("deploy", str(self.brain))
        note = self.brain / "inbox" / "after.md"
        note.write_text("written after update")
        r = self.cli("rollback", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.brain / "AGENTS.md").read_text(), "old")
        self.assertEqual(note.read_text(), "written after update")
        self.assertTrue((self.brain / ".brain" / "hooks" / "sessionStart.py").is_file())
        r = self.cli("rollback", "--list", "--brain", str(self.brain))
        self.assertIn("version", r.stdout)

    def testDeployAddsIgnoreLinesKeepsUserLines(self):
        (self.brain / ".ignore").write_text("myStuff/\nprivate/")
        self.assertIn("update .ignore (+ trash/ inbox/.raw/ .bt*.tmp)", self.cli("deploy", str(self.brain), "--check").stdout)
        self.cli("deploy", str(self.brain))
        self.assertEqual((self.brain / ".ignore").read_text().split(), ["myStuff/", "private/", "trash/", "inbox/.raw/", ".bt*.tmp"])
        self.cli("deploy", str(self.brain))
        self.assertEqual((self.brain / ".ignore").read_text().split(), ["myStuff/", "private/", "trash/", "inbox/.raw/", ".bt*.tmp"])

    def testDeployMergesGitattributes(self):  # test fix 8: notes stay LF across a git sync
        attrs = self.brain / ".gitattributes"
        attrs.unlink(missing_ok=True)
        self.assertIn("add .gitattributes (+ * text=auto eol=lf; *.cmd text eol=crlf",
                      self.cli("deploy", str(self.brain), "--check").stdout)
        attrs.write_bytes(b"*.psd binary\r\n* text=auto eol=lf  \r\n")  # the user's own file, CRLF
        self.cli("deploy", str(self.brain))
        self.assertEqual(attrs.read_bytes(), b"*.psd binary\r\n* text=auto eol=lf  \r\n*.cmd text eol=crlf\r\n"
                                             b"*.bat text eol=crlf\r\n*.ps1 text eol=crlf\r\n.brain/brain text eol=lf\r\n"
                                             b"diary/** merge=union\r\nplans/** merge=union\r\n")
        before = attrs.read_bytes()
        self.assertNotIn(".gitattributes", self.cli("deploy", str(self.brain), "--check").stdout)
        self.cli("deploy", str(self.brain))
        self.assertEqual(attrs.read_bytes(), before)

    def testGitattributesUserLinesKeepPrecedence(self):  # review 5/23: a later line wins in .gitattributes
        attrs = self.brain / ".gitattributes"
        attrs.write_bytes(b"# mine\n*.md -text\n*.csv -text\n")
        self.cli("deploy", str(self.brain))
        self.assertEqual(attrs.read_text().splitlines(), ["# mine", "* text=auto eol=lf", "*.cmd text eol=crlf",
                                                          "*.bat text eol=crlf", "*.ps1 text eol=crlf",
                                                          ".brain/brain text eol=lf", "diary/** merge=union",
                                                          "plans/** merge=union", "*.md -text", "*.csv -text"])
        attrs.write_bytes(b"* -text\n*.ps1 binary\n")
        check = self.cli("deploy", str(self.brain), "--check").stdout
        self.assertIn("skip .gitattributes line '* text=auto eol=lf' (your line '* -text'", check)
        out = self.cli("deploy", str(self.brain)).stdout
        self.assertIn("'*.ps1 text eol=crlf' not added", out)
        self.assertEqual(attrs.read_text().splitlines(), ["*.cmd text eol=crlf", "*.bat text eol=crlf",
                                                          ".brain/brain text eol=lf", "diary/** merge=union",
                                                          "plans/** merge=union", "* -text", "*.ps1 binary"])

    def testDeployMergesObsidianKeysOnly(self):
        self.cli("deploy", str(self.brain))
        self.assertFalse((self.brain / ".obsidian").exists())  # not created when Obsidian is not used
        obs = self.brain / ".obsidian"
        obs.mkdir()
        (obs / "app.json").write_text('{"showLineNumber": true, "useMarkdownLinks": true}')
        (obs / "templates.json").write_text("not json")
        self.assertIn("update .obsidian/daily-notes.json", self.cli("deploy", str(self.brain), "--check").stdout)
        self.cli("deploy", str(self.brain))
        app = json.loads((obs / "app.json").read_text())
        self.assertEqual((app["showLineNumber"], app["useMarkdownLinks"]), (True, False))
        daily = json.loads((obs / "daily-notes.json").read_text())  # Obsidian's "today" button opens plans/<today>.md
        self.assertEqual((daily["folder"], daily["template"]), ("plans", "templates/plans"))
        self.assertEqual(daily["format"], "[plan-]YYYY-MM-DD")
        self.assertEqual((obs / "templates.json").read_text(), "not json")  # broken file left alone
        self.assertIn("-path:memory", json.loads((obs / "graph.json").read_text())["search"])  # hub files filtered
        (obs / "graph.json").write_text('{"search": "tag:#mine", "showTags": true}')
        self.cli("deploy", str(self.brain))
        graph = json.loads((obs / "graph.json").read_text())
        self.assertEqual((graph["search"], graph["showTags"]), ("tag:#mine", True))  # user filter kept
        self.assertNotIn(".obsidian", self.cli("deploy", str(self.brain), "--check").stdout)

    def testDeployAddsSkeletonAndRefreshesUnchangedTemplates(self):
        import shutil, subprocess
        shutil.rmtree(self.brain / "private")
        (self.brain / "templates" / "task.md").unlink()
        (self.brain / "templates" / "webClipper.json").unlink()  # older brain: no Web Clipper template yet
        (self.brain / "memory" / "soul.md").unlink()  # seed files of a newer format: added when missing
        (self.brain / "memory" / "rules.md").write_text("my rules")
        first = subprocess.run(["git", "-C", str(ROOT), "log", "--reverse",
                                "--format=%H", "--", "template/templates/project.md"],
                               capture_output=True, text=True).stdout.split()[0]
        old = subprocess.run(["git", "-C", str(ROOT), "show",
                              f"{first}:template/templates/project.md"], capture_output=True).stdout
        (self.brain / "templates" / "project.md").write_bytes(old)
        (self.brain / "templates" / "person.md").write_text("my own person template")
        self.cli("deploy", str(self.brain))
        self.assertTrue((self.brain / "private" / ".gitkeep").is_file())
        self.assertTrue((self.brain / "templates" / "task.md").is_file())
        self.assertTrue((self.brain / "templates" / "webClipper.json").is_file())
        self.assertTrue((self.brain / "memory" / "soul.md").is_file())
        self.assertEqual((self.brain / "memory" / "rules.md").read_text(), "my rules")
        self.assertIn("## Decisions", (self.brain / "templates" / "project.md").read_text())
        self.assertEqual((self.brain / "templates" / "person.md").read_text(), "my own person template")

    def testRollbackAllRestoresNotesAndBacksUpFirst(self):
        (self.brain / "AGENTS.md").write_text("old")
        (self.brain / "inbox" / "before.md").write_text("before")
        self.cli("deploy", str(self.brain))
        kept = set((self.brain / "trash").iterdir())  # deploy's copy of the edited AGENTS.md (manifest)
        (self.brain / "inbox" / "before.md").write_text("changed")
        (self.brain / "inbox" / "after.md").write_text("written after update")
        oldTrash = self.brain / "trash" / "2026-01-01-0000" / "old.md"
        oldTrash.parent.mkdir(parents=True)
        oldTrash.write_text("trashed earlier")
        r = self.cli("rollback", "--all", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.brain / "AGENTS.md").read_text(), "old")
        self.assertEqual((self.brain / "inbox" / "before.md").read_text(), "before")
        self.assertFalse((self.brain / "inbox" / "after.md").exists())
        self.assertEqual(oldTrash.read_text(), "trashed earlier")  # trash/ stays as it is
        moved = [d for d in (self.brain / "trash").iterdir() if d != oldTrash.parent and d not in kept]  # K17: current notes go to the trash, not deleted
        self.assertEqual(len(moved), 1)
        self.assertEqual((moved[0] / "inbox" / "after.md").read_text(), "written after update")
        self.assertEqual((moved[0] / "inbox" / "before.md").read_text(), "changed")
        self.assertIn(f"trash/{moved[0].name}/", r.stdout)
        newest = max(self.backups(), key=lambda b: b.name)
        self.assertEqual((newest / "inbox" / "after.md").read_text(), "written after update")

    def testTrialLeavesBrainAndCleansUp(self):
        (self.brain / "AGENTS.md").write_text("old")
        (self.brain / "inbox" / "idea.md").write_text("idea")
        r = self.cli("deploy", str(self.brain), "--trial")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("trial ok", r.stdout)
        self.assertEqual((self.brain / "AGENTS.md").read_text(), "old")
        self.assertFalse((self.root / "testBrain").exists())
        self.assertEqual(self.backups(), [])

    def testTrialKeepAndRefuseForeignFolder(self):
        folder = self.root / "copy"
        r = self.cli("deploy", str(self.brain), "--trial", str(folder), "--keep")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((folder / "memory" / "profile.md").is_file())
        r = self.cli("deploy", str(self.brain), "--trial", str(folder))  # own copy: replaced
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        foreign = self.root / "foreign"
        foreign.mkdir()
        (foreign / "keep.md").write_text("x")
        r = self.cli("deploy", str(self.brain), "--trial", str(foreign))
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue((foreign / "keep.md").is_file())

    def testUpdateCheck(self):
        r = self.cli("update", "--check", "--brain", str(self.brain))
        self.assertIn("up to date", r.stdout)
        newer = self.root / "newer"
        newer.mkdir()
        (newer / "VERSION").write_text("99.0.0")
        r = self.cli("update", "--check", "--source", str(newer), "--brain", str(self.brain))
        self.assertIn("new version available", r.stdout)
        r = self.cli("update", "--check", "--source", str(self.root / "missing"), "--brain", str(self.brain))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("could not check", r.stderr)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def testCmdKeepsExitCode(self):
        import subprocess
        cmd = self.brain / ".brain" / "brain.cmd"
        r = subprocess.run([str(cmd), "update", "--check", "--source", str(self.root / "missing")],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def testNoticeOncePerDayAndOff(self):
        update.STATE_FILE = self.root / "state.json"
        newer = self.root / "newer"
        newer.mkdir()
        (newer / "VERSION").write_text("99.0.0")
        update.rememberSource(str(newer))
        day = datetime(2026, 12, 10, 9, 0)
        self.assertIn("99.0.0", update.notice(self.brain, day))
        self.assertEqual(update.notice(self.brain, day), "")
        update.setNotice(False)
        self.assertEqual(update.notice(self.brain, datetime(2026, 12, 11, 9, 0)), "")

    def testVersionCompare(self):
        self.assertGreater(update.parse("0.10.0"), update.parse("0.9.1"))


if __name__ == "__main__":
    unittest.main()


class TestTrialSafety(unittest.TestCase):
    def testReadOnlyFilesAreRemoved(self):
        import os
        import shutil
        import stat
        from core import fsUtil
        with tempfile.TemporaryDirectory() as tmp:
            obj = Path(tmp) / "copy" / ".git" / "objects" / "00"
            obj.mkdir(parents=True)
            (obj / "a1b2").write_bytes(b"x")
            os.chmod(obj / "a1b2", stat.S_IREAD)  # git writes its objects read-only
            shutil.rmtree(Path(tmp) / "copy", **fsUtil.RMTREE_READONLY)
            self.assertFalse((Path(tmp) / "copy").exists())

    def testNoSyncMeansInactive(self):
        import os
        from unittest import mock
        from sync import hooks
        with mock.patch.object(hooks.sync, "enabled", return_value=True), \
                mock.patch.object(hooks.sync, "config", return_value={"mode": "auto"}):
            self.assertTrue(hooks.active(Path(".")))
            with mock.patch.dict(os.environ, {"BRAIN_NO_SYNC": "1"}):
                self.assertFalse(hooks.active(Path(".")))
