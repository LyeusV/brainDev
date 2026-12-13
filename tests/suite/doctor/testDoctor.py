"""brain doctor: reports problems, --fix repairs only the safe ones."""

import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from tests.helpers import run


from doctor import doctor  # noqa: E402


class TestDoctor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.brain = self.root / "brain"
        run("init", str(self.brain))
        doctor.LINKS_FILE = self.root / "links.json"

    def tearDown(self):
        self.tmp.cleanup()

    def levels(self, fix=False, today=date(2026, 12, 10)):
        return doctor.check(self.brain, fix, today)

    def has(self, found, level, text):
        return any(lv == level and text in msg for lv, msg in found)

    def testFreshBrainIsClean(self):
        found = self.levels()
        self.assertEqual([f for f in found if f[0] != "info"], [])
        r = run("doctor", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("0 errors", r.stdout)

    def testStaleTempFilesRemovedByFix(self):
        old = self.brain / "memory" / ".bt1a2b3c4d.tmp"
        old.write_text("half written")
        os.utime(old, (0, 0))
        fresh = self.brain / "plans" / ".bt9z9z9z9z.tmp"
        fresh.write_text("a write in progress")
        self.assertTrue(self.has(self.levels(), "fixable", "1 temp files left by interrupted writes"))
        self.assertTrue(self.has(self.levels(fix=True), "fixed", "temp files"))
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists())

    def testFixesSafeProblems(self):
        (self.brain / "memory" / "threads.md").unlink()
        (self.brain / ".agents" / "hooks.json").write_text("{}")
        found = self.levels()
        self.assertTrue(self.has(found, "fixable", "memory/threads.md"))
        self.assertTrue(self.has(found, "fixable", ".agents/hooks.json"))
        self.levels(fix=True)
        self.assertTrue((self.brain / "memory" / "threads.md").is_file())
        self.assertNotIn("fixable", [lv for lv, _ in self.levels()])

    def testMissingSystemFileIsError(self):
        (self.brain / ".brain" / "hooks" / "sessionStart.py").unlink()
        self.assertTrue(self.has(self.levels(), "error", ".brain/hooks/sessionStart.py"))
        r = run("doctor", "--brain", str(self.brain))
        self.assertNotEqual(r.returncode, 0)

    def testOldLayoutAndProjectNotes(self):
        self.assertFalse(self.has(self.levels(), "warn", "old brain layout"))
        (self.brain / "daily").mkdir()
        (self.brain / "projects" / "oldApp").mkdir()
        (self.brain / "projects" / "oldApp" / "README.md").write_text("x")
        (self.brain / "projects" / "newApp").mkdir()
        (self.brain / "projects" / "newApp" / "newApp.md").write_text("x")
        (self.brain / ".brain" / "manifest.json").unlink()  # no recorded format: taken from the layout
        found = self.levels()
        self.assertTrue(self.has(found, "warn", "old brain layout (format 0"))
        self.assertTrue(self.has(found, "warn", "project note missing: projects/oldApp/oldApp.md (has README.md"))
        self.assertFalse(self.has(found, "warn", "projects/newApp"))

    def testNewMemoryFilesAndKnowledgeIndex(self):
        (self.brain / "memory" / "soul.md").unlink()
        (self.brain / "knowledge" / "index.md").unlink()
        found = self.levels()
        self.assertTrue(self.has(found, "fixable", "missing memory/soul.md"))
        self.assertTrue(self.has(found, "fixable", "missing knowledge/index.md"))
        self.levels(fix=True)
        self.assertTrue((self.brain / "memory" / "soul.md").is_file())
        self.assertTrue((self.brain / "knowledge" / "index.md").is_file())

    def testNotes(self):
        (self.brain / "resources" / "a b.md").write_text(
            "---\nreviewAt: 2026-12-01\n---\n[[gone]] [[c]] [x](nope.md) `[[example]]`\n")
        (self.brain / "resources" / "c.md").write_text("x")
        (self.brain / "plans" / "today.md").write_text("x")
        (self.brain / "diary" / "2026-12-01.md").write_text("x")
        (self.brain / "attachments" / "Pasted image 1.png").write_bytes(b"x")
        (self.brain / "inbox" / ".raw" / "old.md").write_text("raw text")
        (self.brain / "inbox" / "old.md").write_text("---\ncaptured: 2026-11-01 10:00\n---\n")
        found = self.levels()
        self.assertTrue(self.has(found, "warn", "resources/a b.md"))
        self.assertTrue(self.has(found, "warn", "[[gone]]"))
        self.assertFalse(self.has(found, "warn", "[[c]]"))
        self.assertFalse(self.has(found, "warn", "example"))
        self.assertTrue(self.has(found, "warn", "(nope.md)"))
        self.assertTrue(self.has(found, "warn", "plans note not named YYYY-MM-DD.md: plans/today.md"))
        self.assertFalse(self.has(found, "warn", "diary/2026-12-01.md"))
        self.assertFalse(self.has(found, "warn", "Pasted image"))
        self.assertTrue(self.has(found, "info", "review due (2026-12-01)"))
        self.assertTrue(self.has(found, "warn", "inbox: 1 waiting, oldest from 2026-11-01"))

    def testPrivateAndTasks(self):
        (self.brain / "private" / "secretName.md").write_text("[[hiddenLink]]")
        (self.brain / "private" / "sub").mkdir()
        (self.brain / "private" / "sub" / "p.md").write_text("[[alsoHidden]]")
        (self.brain / "projects" / "t.md").write_text("---\ntype: task\nstatus: someday\n---\n")
        (self.brain / "projects" / "ok.md").write_text("---\ntype: task\nstatus: waiting\n---\n")
        found = self.levels()
        text = " ".join(m for _, m in found)
        for hidden in ["secretName", "hiddenLink", "alsoHidden"]:
            self.assertNotIn(hidden, text)
        self.assertTrue(self.has(found, "info", "2 private files"))
        self.assertTrue(self.has(found, "warn", "'someday'"))
        self.assertFalse(self.has(found, "warn", "projects/ok.md"))

    def testBudgetAndCards(self):
        (self.brain / "memory" / "profile.md").write_text("- fact\n" * 2000)
        (self.brain / "memory" / "lastSession.md").write_text("".join(f"## 2026-12-0{i} 10:00 · c{i}\n" for i in range(7, 0, -1)), encoding="utf-8")
        found = self.levels()
        self.assertTrue(self.has(found, "warn", "memory/profile.md: not all of it fits"))
        self.assertTrue(self.has(found, "fixable", "6 cards due"))  # 2026-12-07 is the last working day
        self.levels(fix=True)
        self.assertTrue((self.brain / "diary" / "2026-12-01.md").is_file())
        self.assertFalse(self.has(self.levels(), "fixable", "cards due"))

    def testGoneLinkRemovedOnFix(self):
        gone, kept = str(self.root / "gone"), str(self.root)
        doctor.LINKS_FILE.write_text(json.dumps({
            gone: {"brain": str(self.brain), "name": "gone"},
            kept: {"brain": str(self.brain), "name": "kept"},
            "other": {"brain": "elsewhere", "name": "x"}}))
        self.assertTrue(self.has(self.levels(), "fixable", gone))
        self.levels(fix=True)
        self.assertEqual(set(json.loads(doctor.LINKS_FILE.read_text())), {kept, "other"})

    def testOldHookPathsInLinkedFolder(self):
        project = self.root / "proj"
        old = f'python "{(self.brain / ".brain").as_posix()}/context.py" --project "proj"'
        settings = project / ".claude" / "settings.local.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": old}]}]},
                                        "permissions": {"additionalDirectories": [self.brain.as_posix()]}}))
        doctor.LINKS_FILE.write_text(json.dumps({str(project): {"brain": str(self.brain), "name": "proj",
                                                                "agents": ["claude"]}}))
        self.assertTrue(self.has(self.levels(), "fixable", "old brain hook paths (context.py)"))
        self.levels(fix=True)
        text = settings.read_text(encoding="utf-8")
        self.assertIn("/.brain/hooks/sessionStart.py", text)
        self.assertNotIn("context.py", text)
        self.assertFalse(self.has(self.levels(), "fixable", "old brain hook paths"))


if __name__ == "__main__":
    unittest.main()
