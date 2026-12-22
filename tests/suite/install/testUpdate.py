"""Safe update: deploy --check, backups, rollback, trial, update check and notice."""

import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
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
        r = self.cli("update", "--check", "--source", str(DEV), "--brain", str(self.brain))
        self.assertIn("up to date", r.stdout)
        r = self.cli("update", "--check", "--source", str(self.root / "missing"), "--brain", str(self.brain))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("could not check", r.stderr)
        r = self.cli("update", "--check", "--source", str(self.root), "--brain", str(self.brain))
        self.assertIn("not a brainDev folder", r.stderr)

    def makeZip(self, version="99.0.0", extra=()):
        """An update zip like tools/release.py makes, from this brainDev, with another version."""
        path = self.root / f"brainUpdate{version}.zip"
        with zipfile.ZipFile(path, "w") as z:
            for part in ("runtime", "template", "skills"):
                for f in (DEV / part).rglob("*"):
                    if f.is_file() and "__pycache__" not in f.parts:
                        z.write(f, f.relative_to(DEV).as_posix())
            z.write(DEV / "README.md", "README.md")
            z.writestr("VERSION", version + "\n")
            for name in extra:
                z.writestr(name, "x")
        return path

    def left(self):
        return (Path(self.data) / "brain" / "update").exists()

    def testUpdateFromZip(self):
        note = self.brain / "notes" / "mine.md"
        note.write_text("mine")
        r = self.cli("update", "--source", str(self.makeZip()), "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(update.installed(self.brain)["version"], "99.0.0")
        self.assertEqual(note.read_text(), "mine")
        self.assertFalse(self.left())
        self.assertFalse((self.brain.parent / "evil.txt").exists())
        r = self.cli("update", "--source", str(self.makeZip("99.0.1", ["../evil.txt"])), "--brain", str(self.brain))
        self.assertIn("unsafe name", r.stderr)
        self.assertEqual(update.installed(self.brain)["version"], "99.0.0")
        self.assertFalse(self.left())

    def testUpdateFromRelease(self):
        archive = self.makeZip()
        good = "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()
        answers = {}

        class Site(BaseHTTPRequestHandler):
            def do_GET(self):
                body = answers.get(self.path)
                self.send_response(200 if body is not None else 404)
                self.end_headers()
                self.wfile.write(body or b"")

            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def offer(version="99.0.0", digest=good):
            answers["/latest"] = json.dumps({"tag_name": f"v{version}", "assets": [
                {"name": f"brainUpdate{version}.zip", "browser_download_url": f"{base}/zip", "digest": digest}]}).encode()
        go = lambda *a: self.cli("update", *a, "--brain", str(self.brain))  # noqa: E731
        have = update.installed(self.brain)["version"]
        with mock.patch.dict(os.environ, {"BRAIN_RELEASE_API": f"{base}/latest"}):
            try:
                self.assertIn("no release is published", go().stderr)
                offer("0.0.1")
                self.assertIn("up to date", go().stdout)
                answers["/zip"] = archive.read_bytes()
                offer(digest="sha256:" + "0" * 64)
                self.assertIn("does not match", go().stderr)
                offer("98.0.0")
                self.assertIn("holds version 99.0.0", go().stderr)
                offer()
                self.assertIn("new version available", go("--check").stdout)
                self.assertEqual(update.installed(self.brain)["version"], have)
                r = go()
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(update.installed(self.brain)["version"], "99.0.0")
                self.assertFalse(self.left())
            finally:
                server.shutdown()
                server.server_close()

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def testCmdKeepsExitCode(self):
        import subprocess
        cmd = self.brain / ".brain" / "brain.cmd"
        r = subprocess.run([str(cmd), "update", "--check", "--source", str(self.root / "missing")],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def testNoticeOncePerDayAndOff(self):
        with mock.patch.object(update, "STATE_FILE", self.root / "state.json"), mock.patch.object(update, "API", "x"), \
                mock.patch.object(update, "release", return_value={"version": "99.0.0"}):
            day = datetime(2026, 12, 10, 9, 0)
            self.assertIn("99.0.0", update.notice(self.brain, day))
            self.assertEqual(update.notice(self.brain, day), "")
            self.assertEqual(update.health(self.brain, day.date())[0], "remind")
            update.setNotice(False)
            self.assertEqual(update.notice(self.brain, datetime(2026, 12, 11, 9, 0)), "")
            self.assertIsNone(update.health(self.brain, day.date()))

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
                mock.patch.object(hooks.sync, "config", return_value={"mode": "interval"}):
            self.assertTrue(hooks.active(Path(".")))
            with mock.patch.dict(os.environ, {"BRAIN_NO_SYNC": "1"}):
                self.assertFalse(hooks.active(Path(".")))
