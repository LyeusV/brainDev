import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import mock
from tests.helpers import run

from install import manifest, migrate, update  # noqa: E402
from install.migrations import m001formatOne as m001  # noqa: E402

DAY1 = """# 2026-12-10

## Plan
- [x] write the plan
- [ ] call the bank

## Notes
Met Ali about the website.

## Sessions
### 14:05 · website
- done: menu
"""
DAY2 = "# 2026-12-11\n\nquick thoughts\n- [ ] buy milk\n- [x] gym\n\n## Ideas\nsome idea\n"
EMPTY_DAY = "# 2026-12-12\n\n## Plan\n- [ ]\n\n## Notes\n"
OLD_RULES = "# Rules\n\nLasting rules from user corrections. One line each.\n- answer in Turkish\n"
OLD_THREADS = "# Open Threads\n\nUnfinished topics. Remove when done.\n\n### website\nStatus: menu done\n"
OLD_LAST = ("# Last Sessions\n\nNewest card first, right below this line. Past 5, the oldest move to daily/ by themselves. "
            "Card: `## YYYY-MM-DD HH:mm · topic`, then `- done:` and `- next:` lines.\n\n## 2026-12-11 10:00 · x\n- done: y\n")


def tree(root: Path) -> dict[str, bytes]:
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*")
            if f.is_file() and "__pycache__" not in f.parts}


def quiet(fn, *args):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        code = fn(*args)
    return code, out.getvalue()


class TestMigrate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.TemporaryDirectory()
        cls.fresh = Path(cls.base.name) / "fresh"
        r = run("init", str(cls.fresh))
        assert r.returncode == 0, r.stderr

    @classmethod
    def tearDownClass(cls):
        cls.base.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        shutil.copytree(self.fresh, self.brain)
        self.makeOld(self.brain)

    def tearDown(self):
        self.tmp.cleanup()

    def makeOld(self, b: Path):
        """The new brain made into a 0.3 layout brain (as old code left it)."""
        data = json.loads((b / ".brain" / "manifest.json").read_text(encoding="utf-8"))
        data["format"] = 0
        (b / ".brain" / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        for d in ("plans", "diary", "knowledge", "attachments", "inbox/.raw"):
            shutil.rmtree(b / d)
        for f in ("memory/soul.md", "memory/journal.md", "templates/plans.md", "templates/diary.md"):
            (b / f).unlink()
        (b / "templates" / "daily.md").write_text(m001.OLD_DAILY_TEMPLATES[0], encoding="utf-8")
        (b / ".ignore").write_text("private/\ntrash/\nmyStuff/\n", encoding="utf-8")
        (b / ".obsidian").mkdir()
        (b / ".obsidian" / "daily-notes.json").write_text(
            json.dumps({"folder": "daily", "format": "YYYY-MM-DD", "template": "templates/daily", "autorun": True}),
            encoding="utf-8")
        (b / "memory" / "rules.md").write_text(OLD_RULES, encoding="utf-8")
        (b / "memory" / "threads.md").write_text(OLD_THREADS, encoding="utf-8")
        (b / "memory" / "lastSession.md").write_text(OLD_LAST, encoding="utf-8")
        (b / "daily").mkdir()
        (b / "daily" / ".gitkeep").write_text("", encoding="utf-8")
        (b / "daily" / "2026-12-10.md").write_text(DAY1.replace("\n", "\r\n"), encoding="utf-8", newline="")
        (b / "daily" / "2026-12-11.md").write_text(DAY2, encoding="utf-8")
        (b / "daily" / "2026-12-12.md").write_text(EMPTY_DAY, encoding="utf-8")
        for p, readme in (("alpha", "# alpha\n\n- goal: ship\n"), ("beta", "# beta old\n")):
            (b / "projects" / p).mkdir(parents=True)
            (b / "projects" / p / "README.md").write_text(readme, encoding="utf-8")
        (b / "projects" / "beta" / "beta.md").write_text("# beta new\n", encoding="utf-8")

    def read(self, rel: str) -> str:
        return (self.brain / rel).read_text(encoding="utf-8")

    def migrate(self, preview=False):
        return quiet(migrate.run, self.brain, preview)

    def testOldBrainIsFormatZero(self):
        self.assertEqual(manifest.brainFormat(self.brain), 0)
        self.assertEqual([s.__name__.rsplit(".", 1)[1] for s in migrate.pending(self.brain)], ["m001formatOne", "m002lastSessions"])

    def testPreviewTouchesNothing(self):
        before = tree(self.brain)
        mtimes = {f: (self.brain / f).stat().st_mtime_ns for f in before}
        r = run("migrate", "--preview", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        for line in ("add plans/2026-12-10.md", "add diary/2026-12-10.md", "trash daily",
                     "move projects/alpha/README.md -> projects/alpha/alpha.md", "leave projects/beta/README.md",
                     "update memory/rules.md", "add memory/soul.md", "update .ignore", "trash templates/daily.md",
                     "preview only"):
            self.assertIn(line, r.stdout)
        self.assertEqual(tree(self.brain), before)
        self.assertEqual({f: (self.brain / f).stat().st_mtime_ns for f in before}, mtimes)
        self.assertEqual(update.backups(self.brain), [])

    def testApply(self):
        r = run("migrate", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("backup:", r.stdout)
        self.assertEqual(len(update.backups(self.brain)), 1)
        self.assertIn("1 'leave' lines above need you", r.stdout)
        self.assertEqual(manifest.read(self.brain)["format"], 2)
        self.assertIn("files", manifest.read(self.brain))  # the rest of the manifest stays
        # day 1: plan section to plans/, the rest to diary/
        self.assertEqual(self.read("plans/2026-12-10.md"), "# 2026-12-10\n\n## Plan\n- [ ] call the bank\n")
        diary = self.read("diary/2026-12-10.md")
        self.assertIn("## Done\n- [x] write the plan", diary)  # decision 3.8/2: done items go to the diary
        self.assertIn("## Notes\nMet Ali about the website.", diary)
        self.assertIn("## Sessions\n### 14:05 · website\n- done: menu", diary)
        self.assertNotIn("call the bank", diary)
        # day 2: no plan section: whole text in diary, open item copied to plans/
        diary2 = self.read("diary/2026-12-11.md")
        for text in ("quick thoughts", "- [ ] buy milk", "- [x] gym", "## Ideas\nsome idea"):
            self.assertIn(text, diary2)
        self.assertEqual(self.read("plans/2026-12-11.md"), "# 2026-12-11\n\n## Plan\n- [ ] buy milk\n")
        # empty template day: no files, original in trash
        self.assertFalse((self.brain / "plans" / "2026-12-12.md").exists())
        self.assertFalse((self.brain / "diary" / "2026-12-12.md").exists())
        self.assertFalse((self.brain / "daily").exists())
        trashed = {f.relative_to(self.brain / "trash").as_posix().split("/", 1)[1]: f for f in (self.brain / "trash").rglob("*")
                   if f.is_file()}
        self.assertEqual(trashed["daily/2026-12-10.md"].read_bytes(), DAY1.replace("\n", "\r\n").encode())
        self.assertIn("daily/2026-12-12.md", trashed)
        self.assertIn("templates/daily.md", trashed)
        # projects
        self.assertEqual(self.read("projects/alpha/alpha.md"), "# alpha\n\n- goal: ship\n")
        self.assertFalse((self.brain / "projects" / "alpha" / "README.md").exists())
        self.assertEqual(self.read("projects/beta/README.md"), "# beta old\n")
        self.assertEqual(self.read("projects/beta/beta.md"), "# beta new\n")
        # setup
        for rel in ("plans", "diary", "attachments", "inbox/.raw", "knowledge"):
            self.assertTrue((self.brain / rel).is_dir(), rel)
        self.assertTrue(self.read("memory/soul.md").startswith("# Soul"))
        self.assertTrue(self.read("memory/journal.md").startswith("# Journal"))
        self.assertTrue(self.read("templates/plans.md").startswith("# {{date"))
        self.assertEqual(self.read(".ignore"), "private/\ntrash/\nmyStuff/\ninbox/.raw/\n")
        obs = json.loads(self.read(".obsidian/daily-notes.json"))
        self.assertEqual((obs["folder"], obs["template"], obs["autorun"]), ("plans", "templates/plans", True))
        # memory headers: renewed, user lines kept
        self.assertEqual(self.read("memory/rules.md"), m001.HEADERS["rules.md"][0] + "- answer in Turkish\n")
        self.assertEqual(self.read("memory/threads.md"),
                         m001.HEADERS["threads.md"][0] + "\n### website\nStatus: menu done\n\n## Closed\n")
        # m002: cards split into lastSessions/, the old file in trash/
        self.assertFalse((self.brain / "memory" / "lastSession.md").exists())
        self.assertEqual(self.read("lastSessions/2026-12-11-1000-unknown-unknown.md"), "## 2026-12-11 10:00 · x\n- done: y\n")
        self.assertTrue(list((self.brain / "trash").rglob("memory/lastSession.md")))
        doctor = run("doctor", "--brain", str(self.brain))
        self.assertNotIn("old brain data format", doctor.stdout)
        self.assertNotIn("projects/alpha", doctor.stdout)

    def testIdempotent(self):
        self.assertEqual(self.migrate()[0], 0)
        after = tree(self.brain)
        self.assertEqual([c.kind for c in m001.plan(self.brain)], ["note"])  # only the beta conflict is left
        code, out = self.migrate()
        self.assertEqual(code, 0)
        self.assertIn("nothing to migrate", out)
        self.assertEqual(tree(self.brain), after)

    def testUserTextNotTreatedAsTemplate(self):
        (self.brain / "memory" / "rules.md").write_text("# Rules\n\nMy own header.\n- x\n", encoding="utf-8")
        (self.brain / "templates" / "daily.md").write_text("# my daily\n", encoding="utf-8")
        self.migrate()
        self.assertEqual(self.read("memory/rules.md"), "# Rules\n\nMy own header.\n- x\n")
        self.assertEqual(self.read("templates/daily.md"), "# my daily\n")

    def testExistingTargetsMerged(self):
        (self.brain / "plans").mkdir()
        (self.brain / "diary").mkdir()
        (self.brain / "plans" / "2026-12-10.md").write_text("# 2026-12-10\n\n## Plan\n- [ ] new item\n\n## Notes\nmine\n",
                                                            encoding="utf-8")
        (self.brain / "diary" / "2026-12-10.md").write_text("# 2026-12-10\n\n## Sessions\n### 18:00 · later\n- z\n",
                                                            encoding="utf-8")
        self.migrate()
        self.assertEqual(self.read("plans/2026-12-10.md"), "# 2026-12-10\n\n## Plan\n- [ ] new item\n"
                                                           "- [ ] call the bank\n\n## Notes\nmine\n")
        diary = self.read("diary/2026-12-10.md")
        self.assertIn("## Sessions\n### 18:00 · later\n- z\n### 14:05 · website\n- done: menu", diary)
        self.assertIn("## Notes\nMet Ali about the website.", diary)
        self.assertEqual(diary.count("## Sessions"), 1)

    def testPartialFailureRerunCompletes(self):
        real, calls = migrate.apply, []

        def failing(brain, c, trash):
            calls.append(c)
            if len(calls) == 12:
                raise OSError("disk full")
            real(brain, c, trash)

        with mock.patch.object(migrate, "apply", failing):
            code, out = self.migrate()
        self.assertEqual(code, 1)
        self.assertIn("run `brain migrate` again", out)
        self.assertEqual(manifest.brainFormat(self.brain), 0)
        code, out = self.migrate()
        self.assertEqual(code, 0, out)
        self.assertEqual(manifest.brainFormat(self.brain), 2)
        # same notes as a run without failure
        other = Path(self.tmp.name) / "other"
        shutil.copytree(self.fresh, other)
        self.makeOld(other)
        quiet(migrate.run, other, False)
        skip = ("trash/", ".brain/")
        self.assertEqual({k: v for k, v in tree(self.brain).items() if not k.startswith(skip)},
                         {k: v for k, v in tree(other).items() if not k.startswith(skip)})

    def testCrashAfterWritesDoesNotDuplicate(self):
        changes = m001.plan(self.brain)
        for c in changes:  # every write done, nothing trashed or moved yet
            if c.kind == "write":
                migrate.apply(self.brain, c, "trash/x")
        self.migrate()
        self.assertEqual(self.read("plans/2026-12-10.md").count("call the bank"), 1)
        self.assertEqual(self.read("diary/2026-12-10.md").count("Met Ali"), 1)
        self.assertEqual(self.read("plans/2026-12-11.md").count("buy milk"), 1)
        self.assertEqual(self.read("memory/threads.md").count("\n## Closed\n"), 1)

    def testOtherFilesInDailyStay(self):
        (self.brain / "daily" / "ideas.md").write_text("x\n", encoding="utf-8")
        code, out = self.migrate()
        self.assertEqual(code, 0)
        self.assertIn("leave daily/ideas.md", out)
        self.assertEqual(sorted(f.name for f in (self.brain / "daily").iterdir()), [".gitkeep", "ideas.md"])
        self.assertTrue(list((self.brain / "trash").rglob("daily/2026-12-10.md")))
        self.assertEqual(manifest.brainFormat(self.brain), 2)

    def testCodeBlockHeadingAndCopiedItems(self):
        text = "# 2026-12-09\n\n## Notes\n```\n## Plan\n- [ ] in code\n```\n- [ ] loose item\n"
        plans, diary = m001.splitDay("2026-12-09", text, None, None)
        self.assertIn("```\n## Plan\n- [ ] in code\n```", diary)
        self.assertIn("- [ ] loose item", diary)
        self.assertIn("- [ ] loose item", plans)
        self.assertEqual(m001.splitDay("2026-12-09", text, plans, diary), (plans, diary))

    def testSubstringIsNotAlreadyThere(self):  # review 3 bug 1: whole items, never a substring match
        day = "# 2026-12-10\n\n## Plan\n- [ ] call Bob\n\n## Notes\nmet Ann\n"
        plans, diary = m001.splitDay("2026-12-10", day, "# 2026-12-10\n\n## Plan\n- [ ] call Bob about the car\n",
                                     "# 2026-12-10\n\n## Notes\nmet Anna at lunch\n")
        self.assertIn("\n- [ ] call Bob\n", plans)
        self.assertIn("\nmet Ann\n", diary)
        self.assertEqual(m001.splitDay("2026-12-10", day, plans, diary), (plans, diary))
        # a whole item already there (done meanwhile, other spacing) is not added again
        plans2, _ = m001.splitDay("2026-12-10", day, "# 2026-12-10\n\n## Plan\n- [x]  call Bob\n", None)
        self.assertEqual(plans2.count("call Bob"), 1)
        # a session block counts as a whole: its heading missing means the block is added
        diary3 = m001.addSection("# d\n\n## Sessions\n### 09:00 · a\n- done: menu\n", "## Sessions",
                                 "### 14:05 · website\n- done: menu")
        self.assertIn("### 14:05 · website\n- done: menu", diary3)

    def testFrontMatterStaysOnTop(self):  # review 3 bug 2
        day = "---\ntags: [x]\nreviewAt: 2026-12-20\n---\n# 2026-12-10\n## Plan\n- [ ] a\n\n## Notes\nn\n"
        plans, diary = m001.splitDay("2026-12-10", day, None, None)
        self.assertTrue(diary.startswith("---\ntags: [x]\nreviewAt: 2026-12-20\n---\n# 2026-12-10\n"))
        self.assertEqual(diary.count("# 2026-12-10"), 1)
        self.assertEqual(plans, "# 2026-12-10\n\n## Plan\n- [ ] a\n")
        self.assertEqual(m001.splitDay("2026-12-10", day, plans, diary), (plans, diary))
        only = "---\nreviewAt: 2026-12-20\n---\n# 2026-12-10\n## Plan\n- [ ] a\n"
        plans, diary = m001.splitDay("2026-12-10", only, None, None)
        self.assertIsNone(diary)
        self.assertTrue(plans.startswith("---\nreviewAt: 2026-12-20\n---\n# 2026-12-10\n"))
        # an existing diary with its own front matter gets the missing keys inside it
        _, diary = m001.splitDay("2026-12-10", day, None, "---\ntags: [x]\n---\n# 2026-12-10\n\n## Done\n- y\n")
        self.assertTrue(diary.startswith("---\ntags: [x]\nreviewAt: 2026-12-20\n---\n# 2026-12-10\n"))
        self.assertIn("## Done\n- y", diary)

    def testOldRuntimeRefused(self):  # review 3 risk 8
        self.assertEqual(migrate.oldRuntime(self.brain), "")
        ver = self.brain / ".brain" / "version.txt"
        text = ver.read_text(encoding="utf-8")
        ver.write_text(text.replace("version: ", "version: 0.0."), encoding="utf-8")
        self.assertIn("is 0.0.", migrate.oldRuntime(self.brain))
        ver.write_text(text, encoding="utf-8")
        data = manifest.read(self.brain)
        data.pop("files")
        (self.brain / ".brain" / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        code, out = self.migrate()
        self.assertEqual(code, 1)
        self.assertIn("deploy", out)
        self.assertTrue((self.brain / "daily").is_dir())
        self.assertEqual(update.backups(self.brain), [])
        code, out = self.migrate(preview=True)
        self.assertEqual(code, 0)
        self.assertIn("first", out)

    def testDeployShowsPendingMigrationOnly(self):
        r = run("deploy", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("migration pending: brain data format 0 -> 2", r.stdout)
        self.assertIn("migrate --preview", r.stdout)
        self.assertTrue((self.brain / "daily" / "2026-12-10.md").is_file())
        self.assertTrue((self.brain / "projects" / "alpha" / "README.md").is_file())
        self.assertEqual(manifest.brainFormat(self.brain), 0)
        check = run("deploy", str(self.brain), "--check")
        self.assertIn("migration pending", check.stdout)

    def testNewerFormatRefused(self):
        migrate.setFormat(self.brain, 9)
        code, out = self.migrate()
        self.assertEqual(code, 1)
        self.assertIn("newer", out)
        self.assertTrue((self.brain / "daily").is_dir())

    def testNewBrainNothingToDo(self):
        code, out = quiet(migrate.run, self.fresh, True)
        self.assertEqual(code, 0)
        self.assertIn("nothing to migrate", out)



class TestM002(unittest.TestCase):
    def testSplitCardsAndNotes(self):
        from install.migrations import m002lastSessions as m002
        with tempfile.TemporaryDirectory() as tmp:
            b = Path(tmp)
            (b / "memory").mkdir()
            (b / "lastSessions").mkdir()
            (b / "lastSessions" / "2026-12-12-0900-unknown-ab12cd34.md").write_text("taken")
            (b / "memory" / "lastSession.md").write_text(
                "# Last Sessions\n\nNewest card first, right below this line.\nmy own line\n\n"
                "## 2026-12-12 09:00 · a · ab12cd34\n- x\n\n## 2026-12-11 08:00 · b\n- y\n\n## Notes\nkeep me\n",
                encoding="utf-8")
            changes = m002.plan(b, datetime(2026, 12, 13, 10, 0))
            rels = {c.rel: c for c in changes}
            self.assertEqual(rels["lastSessions/2026-12-12-0900-unknown-ab12cd34-2.md"].data, "## 2026-12-12 09:00 · a · ab12cd34\n- x\n")
            self.assertIn("lastSessions/2026-12-11-0800-unknown-unknown.md", rels)
            notes = rels["diary/2026-12-13.md"].data
            self.assertIn("my own line", notes)
            self.assertIn("## Notes\nkeep me", notes)
            self.assertEqual(changes[-1].kind, "trash")


if __name__ == "__main__":
    unittest.main()
