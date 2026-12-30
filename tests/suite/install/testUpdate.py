"""Safe update: deploy --check, backups, rollback, trial, update check and notice."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock
from tests import ready
from tests.helpers import BRAIN, ROOT, run


from core import fsUtil  # noqa: E402
from install import deploy, manifest, update  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import updateCheck  # noqa: E402

DEV = ROOT


class TestUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.brain = self.root / "brain"
        self.data = str(self.root / "data")
        ready.brain(self.brain)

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

    def testOwnBrainSkillIsNoChange(self):
        own = self.brain / ".claude" / "skills" / "brain-mine" / "SKILL.md"
        own.parent.mkdir()
        own.write_text("mine")
        r = self.cli("deploy", str(self.brain))
        self.assertIn("already up to date", r.stdout)
        self.assertEqual((self.backups(), own.read_text()), ([], "mine"))

    def testKilledWhileAnOldBackupGoes(self):
        with mock.patch.object(update, "BACKUPS", self.root / "backups"), mock.patch.object(update, "KEEP_BACKUPS", 1):
            first = update.backup(self.brain)

            def kill(path, **how):
                (Path(path) / "AGENTS.md").unlink()
                raise KeyboardInterrupt
            with mock.patch.object(update.shutil, "rmtree", kill), self.assertRaises(KeyboardInterrupt):
                update.backup(self.brain)
            self.assertNotIn(first, update.backups(self.brain))
            self.assertEqual(len(update.backups(self.brain)), 1)
            update.backup(self.brain)
            self.assertEqual(len(list(update.backupDir(self.brain).iterdir())), 1)

    def testRollbackWritesTheHooksAsThatVersionDid(self):
        """Its doctor knows no other form; what the user wrote in these files since stays."""
        names = (".claude/settings.json", ".codex/hooks.json", ".agents/hooks.json")
        today = {n: json.loads((self.brain / n).read_text(encoding="utf-8")) for n in names}
        line = {n: f'python "{"$CLAUDE_PROJECT_DIR" if n == names[0] else self.brain.as_posix()}/.brain/hooks/stop.py"' for n in names}
        handler = lambda n: {"type": "command", "command": line[n]}  # noqa: E731
        for n in names:
            old = {"brain": {"Stop": [handler(n)]}} if n == names[2] else {"hooks": {"Stop": [{"hooks": [handler(n)]}]}}
            (self.brain / n).write_text(json.dumps(old), encoding="utf-8")
        self.assertEqual(self.cli("deploy", str(self.brain)).returncode, 0)
        self.assertEqual({n: json.loads((self.brain / n).read_text(encoding="utf-8")) for n in names}, today)
        own = today[names[0]] | {"permissions": {"allow": ["Bash(ls)"]}}
        own["hooks"]["Stop"].append({"hooks": [{"type": "command", "command": "echo mine"}]})
        (self.brain / names[0]).write_text(json.dumps(own), encoding="utf-8")
        r = self.cli("rollback", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        now = {n: json.loads((self.brain / n).read_text(encoding="utf-8")) for n in names}
        self.assertEqual(now[names[0]], {"hooks": {"Stop": [{"hooks": [handler(names[0])]}, own["hooks"]["Stop"][1]]},
                                         "permissions": {"allow": ["Bash(ls)"]}})
        self.assertEqual(now[names[1]], {"hooks": {"Stop": [{"hooks": [handler(names[1])]}]}})
        self.assertEqual(now[names[2]], {"brain": {"Stop": [handler(names[2])]}})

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

    def testLinesOfAnotherCodePageStay(self):
        for name in (".ignore", ".gitattributes"):
            own = "taslak-\u015f\u0131.md text\r\n".encode("cp1254")
            (self.brain / name).write_bytes(own)
            r = self.cli("deploy", str(self.brain))
            self.assertEqual(r.returncode, 0, r.stderr)
            new = (self.brain / name).read_bytes()
            self.assertIn(own, new)
            self.assertIn(deploy.MERGED[name][0].encode(), new)

    def testDeployMergesGitattributes(self):  # test fix 8: notes stay LF across a git sync
        attrs = self.brain / ".gitattributes"
        attrs.unlink(missing_ok=True)
        self.assertIn("add .gitattributes (+ * text=auto eol=lf; *.cmd text eol=crlf",
                      self.cli("deploy", str(self.brain), "--check").stdout)
        attrs.write_bytes(b"*.psd binary\r\n* text=auto eol=lf  \r\n")  # the user's own file, CRLF
        self.cli("deploy", str(self.brain))
        self.assertEqual(attrs.read_bytes(), b"*.psd binary\r\n* text=auto eol=lf  \r\n*.cmd text eol=crlf\r\n"
                                             b"*.bat text eol=crlf\r\n*.ps1 text eol=crlf\r\n.brain/brain text eol=lf\r\n")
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
                                                          ".brain/brain text eol=lf", "*.md -text", "*.csv -text"])
        attrs.write_bytes(b"* -text\n*.ps1 binary\n")
        check = self.cli("deploy", str(self.brain), "--check").stdout
        self.assertIn("skip .gitattributes line '* text=auto eol=lf' (your line '* -text'", check)
        out = self.cli("deploy", str(self.brain)).stdout
        self.assertIn("'*.ps1 text eol=crlf' not added", out)
        self.assertEqual(attrs.read_text().splitlines(), ["*.cmd text eol=crlf", "*.bat text eol=crlf",
                                                          ".brain/brain text eol=lf", "* -text", "*.ps1 binary"])

    def testDeployTakesTheOldUnionLinesOut(self):  # until 0.21.0: they brought deleted plan items back
        attrs = self.brain / ".gitattributes"
        fresh = attrs.read_bytes()
        attrs.write_bytes(fresh + b"diary/** merge=union\nplans/** merge=union\n*.psd binary\n")
        self.assertIn("update .gitattributes (- diary/**", self.cli("deploy", str(self.brain), "--check").stdout)
        self.cli("deploy", str(self.brain))
        self.assertEqual(attrs.read_bytes(), fresh + b"*.psd binary\n")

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
        shutil.rmtree(self.brain / "private")
        (self.brain / "templates" / "task.md").unlink()
        (self.brain / "memory" / "soul.md").unlink()  # seed files of a newer format: added when missing
        (self.brain / "memory" / "rules.md").write_text("my rules")
        mf = self.brain / ".brain" / "manifest.json"
        data = json.loads(mf.read_text(encoding="utf-8"))
        for name in ("project.md", "gone.md", "goneMine.md"):  # as an earlier version shipped them
            (self.brain / "templates" / name).write_bytes(b"old text\r\n")
            data["templates"][f"templates/{name}"] = manifest.digest("", b"old text\n")
        mf.write_text(json.dumps(data), encoding="utf-8")
        (self.brain / "templates" / "goneMine.md").write_text("changed by me")
        (self.brain / "templates" / "person.md").write_text("my own person template")
        plan = self.cli("deploy", str(self.brain), "--check").stdout
        self.assertIn("update templates/project.md", plan)
        self.assertIn("remove templates/gone.md", plan)
        self.assertEqual(self.cli("deploy", str(self.brain)).returncode, 0)
        self.assertTrue((self.brain / "private" / ".gitkeep").is_file())
        self.assertTrue((self.brain / "templates" / "task.md").is_file())
        self.assertTrue((self.brain / "memory" / "soul.md").is_file())
        self.assertEqual((self.brain / "memory" / "rules.md").read_text(), "my rules")
        self.assertIn("## Decisions", (self.brain / "templates" / "project.md").read_text())
        self.assertEqual((self.brain / "templates" / "person.md").read_text(), "my own person template")
        self.assertFalse((self.brain / "templates" / "gone.md").exists())
        self.assertEqual((self.brain / "templates" / "goneMine.md").read_text(), "changed by me")
        self.assertIn("no file changes", self.cli("deploy", str(self.brain), "--check").stdout)

    def testRollbackLeavesWhatDeployNeverWrote(self):
        (self.brain / "AGENTS.md").write_text((self.brain / "AGENTS.md").read_text(encoding="utf-8") + "older\n", encoding="utf-8")
        self.cli("deploy", str(self.brain))
        mine = {".claude/skills/brain-mine/SKILL.md": "my skill", ".agents/skills/brain-mine/SKILL.md": "my skill", ".brain/myNote.txt": "mine",
                "templates/person.md": "my person"}
        for rel, text in mine.items():
            (self.brain / rel).parent.mkdir(exist_ok=True)
            (self.brain / rel).write_text(text)
        doctor = self.brain / ".claude" / "skills" / "brain-doctor" / "SKILL.md"
        doctor.write_text("I changed this")
        agentsFile = self.brain / "AGENTS.md"
        agentsFile.write_text(agentsFile.read_text(encoding="utf-8").replace("<!-- user rules start -->", "<!-- user rules start -->\nmy newest rule"), encoding="utf-8")
        r = self.cli("rollback", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for rel, text in mine.items():
            self.assertEqual((self.brain / rel).read_text(), text)
        self.assertIn("brain-doctor", doctor.read_text(encoding="utf-8"))
        kept = [p for p in (self.brain / "trash").rglob("SKILL.md")]
        self.assertEqual([p.read_text() for p in kept], ["I changed this"])
        text = agentsFile.read_text(encoding="utf-8")
        self.assertTrue(text.endswith("older\n"))
        self.assertIn("my newest rule", text)

    def link(self, at, to):
        """A folder link as users make them; Windows: a junction (needs no rights)."""
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(to), str(at))
        else:
            os.symlink(to, at)

    def testBrokenLinkDoesNotStopTheUpdate(self):
        away = self.root / "away"
        away.mkdir()
        self.link(self.brain / "resources" / "disk", away)
        away.rmdir()  # the disk is gone
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "big.bin").write_text("not the brain's")
        self.link(self.brain / "resources" / "outside", outside)
        (self.brain / "AGENTS.md").write_text("old")
        r = self.cli("deploy", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("resources/disk, resources/outside", r.stdout)
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual((self.backups()[0] / "AGENTS.md").read_text(), "old")
        self.assertFalse((self.backups()[0] / "resources" / "outside").exists())
        self.assertTrue((outside / "big.bin").is_file())
        (self.brain / "AGENTS.md").write_text("old again")
        r = self.cli("deploy", str(self.brain), "--trial")
        self.assertIn("trial ok", r.stdout, r.stderr)

    def testUnfinishedBackupIsNeverUsed(self):
        with mock.patch.object(update, "BACKUPS", self.root / "backups"), mock.patch.object(update.time, "sleep"):
            with mock.patch.object(update.shutil, "copy2", side_effect=PermissionError("in use")), self.assertRaises(SystemExit) as e:
                update.backup(self.brain)
            self.assertIn("nothing was changed", str(e.exception))
            self.assertEqual(list(update.backupDir(self.brain).iterdir()), [])
            half = update.backupDir(self.brain) / "2030-01-01-0000.partial"
            half.mkdir()
            self.assertEqual(update.backups(self.brain), [])
            done = update.backup(self.brain)
            self.assertEqual((update.backups(self.brain), half.exists()), ([done], False))

    def testBackupOfLongPaths(self):
        deep = self.brain / "resources"
        name = "a" * 60
        while len(str(deep)) < 300:
            deep = deep / name
        os.makedirs(fsUtil.longPath(deep))
        with open(fsUtil.longPath(deep / "note.md"), "w") as f:
            f.write("deep")
        with mock.patch.object(update, "BACKUPS", self.root / "backups"):
            for _ in range(4):
                done = update.backup(self.brain)
            self.assertEqual(len(update.backups(self.brain)), 3)
            with open(fsUtil.longPath(done / deep.relative_to(self.brain) / "note.md")) as f:
                self.assertEqual(f.read(), "deep")
        for folder in (self.brain, self.root / "backups"):
            shutil.rmtree(fsUtil.longPath(folder))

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
        deep = self.brain / "resources" / ("a" * 90) / ("b" * 90) / ("c" * 90)
        os.makedirs(fsUtil.longPath(deep))
        with open(fsUtil.longPath(deep / "note.md"), "w") as f:
            f.write("deep")
        (self.brain / "AGENTS.md").write_text("old")
        (self.brain / "inbox" / "idea.md").write_text("idea")
        r = self.cli("deploy", str(self.brain), "--trial")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("trial ok", r.stdout)
        self.assertEqual((self.brain / "AGENTS.md").read_text(), "old")
        shutil.rmtree(fsUtil.longPath(self.brain / "resources"))  # the test's own cleanup takes no long paths
        self.assertFalse(os.path.exists(fsUtil.longPath(self.root / "testBrain")))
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

    def testUpdateFromRelease(self):
        answers = {}
        go = lambda *a: self.cli("update", *a, "--brain", str(self.brain))  # noqa: E731
        have = update.installed(self.brain)["version"]
        note = self.brain / "notes" / "mine.md"
        note.write_text("mine")
        with updateCheck.github(answers) as base, mock.patch.dict(os.environ, {"BRAIN_RELEASE_API": f"{base}/latest"}):
            def offer(version, files=None):
                answers["/latest"] = updateCheck.latest(version, base)
                answers[f"/zipball/v{version}"] = files
            def refused(text):
                r = go()
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(text, r.stderr)
                self.assertIn("does not mean you are up to date", r.stderr)
                self.assertEqual(update.installed(self.brain)["version"], have)
                self.assertFalse((Path(self.data) / "brain" / "update").exists())  # nothing downloaded stays
            refused("no release is published")
            offer("0.0.1")
            self.assertIn("nothing to install", go().stdout)
            self.assertIn("nothing to install", go("--force").stdout)  # never back to an older one
            self.assertEqual(update.installed(self.brain)["version"], have)
            offer("99.0.0")
            refused("no release is published")  # its files cannot be read
            offer("99.0.0", b"half a zip")
            refused("damaged")
            offer("99.0.0", updateCheck.packed(DEV, "98.0.0"))
            refused("holds version 98.0.0")
            with zipfile.ZipFile(self.root / "x.zip", "w") as z:
                z.writestr("other/readme.md", "x")
            offer("99.0.0", (self.root / "x.zip").read_bytes())
            refused("does not hold brainDev")
            offer("99.0.0", updateCheck.packed(DEV, "99.0.0"))
            self.assertIn("new version available", go("--check").stdout)
            self.assertEqual(update.installed(self.brain)["version"], have)
            r = go()
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(update.installed(self.brain)["version"], "99.0.0")
        self.assertEqual(note.read_text(), "mine")
        self.assertFalse((Path(self.data) / "brain" / "update").exists())
        self.assertEqual(len(self.backups()), 1)

    def testUpdateToAChosenVersion(self):
        answers = {}
        go = lambda *a: self.cli("update", *a, "--brain", str(self.brain))  # noqa: E731
        version = lambda: update.installed(self.brain)["version"]  # noqa: E731
        have = version()
        with updateCheck.github(answers) as base, mock.patch.dict(os.environ, {"BRAIN_RELEASE_API": f"{base}/latest"}):
            answers["/latest"] = updateCheck.latest("99.0.0", base)
            for v in ("98.0.0", "99.0.0"):
                answers[f"/tags/v{v}"] = updateCheck.latest(v, base)
                answers[f"/zipball/v{v}"] = updateCheck.packed(DEV, v)
            for bad, text in (("0.0.1", "never goes back"), ("97.0.0", "not published"), ("new", "not a version"), ("", "not a version")):
                r = go("--to", bad)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(text, r.stderr)
            self.assertIn("chosen release 98.0.0: new version available", go("--to", "98.0.0", "--check").stdout)
            self.assertEqual(version(), have)
            r = go("--to", "v98.0.0")
            self.assertEqual((r.returncode, version()), (0, "98.0.0"), r.stdout + r.stderr)
            self.assertIn("already installed", go("--to", "98.0.0").stdout)
            state = Path(self.data) / "brain" / "update.json"  # a chosen version is not taken for the newest
            self.assertNotIn("98.0.0", state.read_text() if state.exists() else "")
            r = go()  # and from there to the newest
            self.assertEqual((r.returncode, version()), (0, "99.0.0"), r.stdout + r.stderr)

    def testAStepAfterTheUpdateThatFailsIsOnlyTold(self):
        from capture import hotkey  # noqa: PLC0415
        from sync import service  # noqa: PLC0415
        from web import control  # noqa: PLC0415
        out = io.StringIO()
        with mock.patch.object(hotkey, "restartIfRunning", side_effect=AttributeError("odd settings")), contextlib.redirect_stdout(out), \
                mock.patch.object(service, "restart", return_value="brain sync service restarted"), \
                mock.patch.object(deploy.pathSetup, "refresh", return_value=""), mock.patch.object(control, "state", return_value="running"):
            deploy.restartPrograms(self.brain)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("the files are in place, but a step after it failed (AttributeError: odd settings)", lines[0])
        self.assertIn("brain web is open", lines[2])

    def testArchiveCannotWriteOutside(self):
        with zipfile.ZipFile(self.root / "x.zip", "w") as z:
            z.writestr("../evil.txt", "x")
            z.writestr("/evil2.txt", "x")
            z.writestr("top/VERSION", "1")
            z.writestr("top/runtime/brain.py", "")
        self.assertEqual(update.unpack(self.root / "x.zip", self.root / "in" / "files").name, "top")
        self.assertEqual([p for p in self.root.rglob("evil*") if (self.root / "in" / "files") not in p.parents], [])

    def testNoOtherSource(self):
        self.assertIn("unrecognized arguments", self.cli("update", "--source", str(DEV), "--brain", str(self.brain)).stderr)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def testCmdKeepsExitCode(self):
        cmd = self.brain / ".brain" / "brain.cmd"
        for args, code in ((["title"], 0), (["update", "--check"], 1)):
            # env is given: on Windows a child that only inherits loses an empty variable, and would ask the real GitHub
            r = subprocess.run([str(cmd), *args], capture_output=True, text=True, env={**os.environ, "BRAIN_RELEASE_API": ""})
            self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertIn("release check is off", r.stdout + r.stderr)

    @contextlib.contextmanager
    def releases(self, *answers):
        """GitHub says these, one after the other (the last one from then on); how often it was asked."""
        left, asked = list(answers), []

        def release(**_):
            asked.append(1)
            if isinstance(now := left.pop(0) if len(left) > 1 else left[0], Exception):
                raise now
            return {"version": now}
        with mock.patch.object(update, "STATE_FILE", self.root / "state.json"), mock.patch.object(update, "API", "x"), \
                mock.patch.object(update, "release", release), mock.patch.dict(os.environ):
            os.environ.pop("BRAIN_ROUTINE", None)
            yield asked

    def testNoticeInEverySessionUntilItIsInstalled(self):
        day = datetime(2026, 12, 10, 9, 0)
        with self.releases("99.0.0") as asked:
            for hours in (0, 1, 2, 30):
                self.assertIn("99.0.0", update.notice(self.brain, day + timedelta(hours=hours)), hours)
            self.assertEqual(len(asked), 2)  # not at every start
            day += timedelta(hours=31)
            self.assertEqual(update.notice(self.brain, day, fresh=False), "")  # the same session goes on
            with mock.patch.dict(os.environ, {"BRAIN_ROUTINE": "1"}):
                self.assertEqual(update.notice(self.brain, day), "")
            self.assertEqual(update.health(self.brain, day.date())[0], "remind")
            self.assertEqual(update.newer(self.brain), "99.0.0")
            with mock.patch.object(update, "installed", return_value={"version": "99.0.0"}):
                self.assertEqual((update.notice(self.brain, day), update.newer(self.brain)), ("", ""))
            update.setNotice(False)
            self.assertEqual((update.notice(self.brain, day + timedelta(days=1)), update.newer(self.brain)), ("", ""))
            self.assertIsNone(update.health(self.brain, day.date()))
            self.assertEqual(len(asked), 2)

    def testADamagedStateStillTellsWhatIsKnown(self):
        for damaged in ({"checked": None}, {"checked": []}, {"failing": "x"}, {"tried": 5}):
            with self.subTest(damaged), self.releases("99.0.0"):
                update.saveState({"newest": "99.0.0", **damaged})
                self.assertIn("99.0.0", update.notice(self.brain))
                update.noteCheck(error="slow")
                with mock.patch.object(update, "saveState", side_effect=PermissionError):
                    self.assertIn("99.0.0", update.notice(self.brain))
        with self.releases("99.0.0"):
            update.saveState({"newest": 5})
            self.assertEqual(update.health(self.brain, date.today())[0], "remind")  # no crash

    def testAReleaseOfTheSameDayIsSeen(self):
        day = datetime(2026, 12, 10, 9, 0)
        with self.releases("0.0.1", "99.0.0"):
            self.assertEqual(update.notice(self.brain, day), "")
            self.assertIn("99.0.0", update.notice(self.brain, day + timedelta(hours=5)))

    def testAFailedLookDoesNotUseUpTheDay(self):
        day = datetime(2026, 12, 10, 9, 0)
        with self.releases(update.UpdateError("slow"), "99.0.0") as asked:
            self.assertEqual(update.notice(self.brain, day), "")
            self.assertEqual(update.notice(self.brain, day + timedelta(minutes=2)), "")
            self.assertEqual(len(asked), 1)  # not at every start of a computer without a connection
            self.assertIn("99.0.0", update.notice(self.brain, day + timedelta(hours=1)))

    def testASlowAnswerDoesNotHoldTheSession(self):
        """It is asked for while the rest of the start runs; no answer yet: a process of its own waits for it."""
        go = threading.Event()
        self.addCleanup(go.set)
        with self.releases("99.0.0"), mock.patch.object(update, "WAIT", 0.2), mock.patch("host.detach") as detach, mock.patch.dict(os.environ):
            os.environ.pop("BRAIN_NO_BACKGROUND", None)
            quick = update.release
            with mock.patch.object(update, "release", lambda **k: go.wait(20) and quick()):
                update.lookAhead()
                start = time.monotonic()
                self.assertEqual(update.notice(self.brain), "")
                self.assertLess(time.monotonic() - start, 5)
                self.assertIn("--look", detach.call_args[0][0])
                go.set()
                update.LOOKING.join(20)
            self.assertIn("99.0.0", update.notice(self.brain))

    def testEachAgentsHook(self):
        """The hook as each agent starts it: a new session says it, the same one started again (each message from the page,
        compact) and a routine do not."""
        hook = self.brain / ".brain" / "hooks" / "sessionStart.py"
        answers = {}
        with updateCheck.github(answers) as base:
            answers["/latest"] = updateCheck.latest("99.0.0", base)
            env = {**os.environ, "BRAIN_RELEASE_API": f"{base}/latest", "LOCALAPPDATA": str(self.data), "XDG_DATA_HOME": str(self.data)}
            env.pop("BRAIN_ROUTINE", None)

            def start(agent, session, **more):
                key = "conversationId" if agent == "antigravity" else "session_id"
                r = subprocess.run([sys.executable, "-I", str(hook), "--agent", agent], input=json.dumps({key: session, "source": "startup"}),
                                   capture_output=True, text=True, encoding="utf-8", cwd=self.brain, env={**env, **more})
                self.assertIn("brain context", r.stdout, r.stderr)
                return "99.0.0" in r.stdout
            for agent in ("claude", "codex", "antigravity"):
                got = [start(agent, "one-1111"), start(agent, "one-1111"), start(agent, "two-2222"), start(agent, "three-33", BRAIN_ROUTINE="1")]
                self.assertEqual(got, [True, False, True, False], agent)

    def testFailingCheckReachesTheDoctorAfterDays(self):
        with mock.patch.object(update, "STATE_FILE", self.root / "state.json"), mock.patch.object(update, "API", "x"):
            with mock.patch.object(update, "release", side_effect=update.UpdateError("no network")):
                self.assertEqual(update.notice(self.brain), "")
            self.assertIsNone(update.health(self.brain, date.today()))
            level, text = update.health(self.brain, date.today() + timedelta(days=3))
            self.assertEqual(level, "warn")
            self.assertIn("no network", text)
            update.noteCheck(error=update.NO_RELEASE)  # nothing published yet: no failure
            self.assertIsNone(update.health(self.brain, date.today() + timedelta(days=9)))

    def testVersionCompare(self):
        self.assertGreater(update.parse("0.10.0"), update.parse("0.9.1"))


if __name__ == "__main__":
    unittest.main()


class TestTrialSafety(unittest.TestCase):
    def testTrialOfASyncedBrainSyncsNothing(self):
        """The copy of a synced brain: no .git, no service asked for (not even with services allowed)."""
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            brain, data = Path(tmp) / "brain", str(Path(tmp) / "data")
            ready.brain(brain)
            subprocess.run(["git", "init", "-q", str(brain)], check=True)
            (brain / "AGENTS.md").write_text("old")
            script = ("import sys; from pathlib import Path; from sync import service; from install import deploy\n"
                      "service.install = lambda *a, **k: print('SERVICE', a)\n"
                      "service.wanted = lambda b: True\n"
                      "deploy.trial(Path(sys.argv[1]), None, True)")
            env = {**os.environ, "LOCALAPPDATA": data, "PYTHONPATH": str(BRAIN.parent)}
            env.pop("BRAIN_NO_SERVICE")
            r = subprocess.run([sys.executable, "-c", script, str(brain)], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertIn("trial ok", r.stdout, r.stderr)
            self.assertNotIn("SERVICE", r.stdout)
            self.assertFalse((Path(tmp) / "testBrain" / ".git").exists())
            self.assertTrue((brain / ".git").is_dir())

    def testReadOnlyFilesAreRemoved(self):
        import os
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
                mock.patch.object(hooks.sync, "config", return_value={"mode": "interval"}):
            self.assertTrue(hooks.active(Path(".")))
            with mock.patch.dict(os.environ, {"BRAIN_NO_SYNC": "1"}):
                self.assertFalse(hooks.active(Path(".")))
