"""Run: python -m unittest discover tests"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from tests.helpers import BRAIN, run

from install import init  # noqa: E402

class TestBrain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target = Path(self.tmp.name) / "brain"

    def tearDown(self):
        self.tmp.cleanup()

    def testInitCreatesBrain(self):
        r = run("init", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        for path in ["AGENTS.md", "CLAUDE.md", "memory/profile.md", "templates/plans.md", "templates/person.md", "templates/task.md",
                     "templates/diary.md", "templates/project.md", "templates/webClipper.json", ".brain/capture/window.py", "plans", "diary", "knowledge/index.md", "attachments",
                     "inbox/.raw", "memory/soul.md", "memory/journal.md",
                     "private", "areas/people", "skillsLocal",
                     "inbox", ".brain/brain.py", ".brain/brain.cmd", ".brain/hooks/sessionStart.py", ".brain/version.txt",
                     ".claude/settings.json", ".claude/skills/brain-check-memory/SKILL.md",
                     ".claude/skills/brain-weekly-review/SKILL.md", ".agents/skills/brain-check-memory/SKILL.md",
                     ".codex/hooks.json", ".agents/hooks.json", ".brain/clients/agents.py", ".brain/README.md"]:
            self.assertTrue((self.target / path).exists(), path)

    def testInitSaysWhatToDoNext(self):
        for system, hotkey in (("win32", True), ("linux", False)):
            with mock.patch.object(init.sys, "platform", system):
                text = init.nextSteps(self.target)
            self.assertIn(f"in the folder {self.target}\n", text)
            self.assertIn("Say: get to know me", text)
            self.assertLess(text.index("path on"), text.index("new terminal"))
            self.assertLess(text.index("new terminal"), text.index("brain sync init"))
            self.assertEqual("brain hotkey on" in text, hotkey)
        self.assertTrue(run("init", str(self.target)).stdout.rstrip().endswith(init.nextSteps(self.target.resolve()).rstrip()))

    def testInitThatFailsSaysHowToFinish(self):
        with mock.patch.object(init, "deploy", side_effect=SystemExit("error: disk full")), self.assertRaises(SystemExit) as e:
            init.init(self.target)
        self.assertIn("error: disk full\n", e.exception.code)
        self.assertIn(f'runtime/brain.py deploy "{self.target}"', e.exception.code)
        self.assertEqual(run("deploy", str(self.target)).returncode, 0)

    def testInitRefusesNonEmpty(self):
        self.target.mkdir()
        (self.target / "note.md").write_text("x")
        r = run("init", str(self.target))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.target / "AGENTS.md").exists())

    def testDeployKeepsNotesAndMemory(self):
        run("init", str(self.target))
        note = self.target / "inbox" / "idea.md"
        note.write_text("my idea")
        profile = self.target / "memory" / "profile.md"
        profile.write_text("my profile")
        (self.target / "AGENTS.md").write_text("old")
        r = run("deploy", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(note.read_text(), "my idea")
        self.assertEqual(profile.read_text(), "my profile")
        self.assertNotEqual((self.target / "AGENTS.md").read_text(), "old")

    def testDeployKeepsUserSkillsAndReplacesOurs(self):
        run("init", str(self.target))
        skills = self.target / ".claude" / "skills"
        (skills / "mySkill").mkdir()
        (skills / "mySkill" / "SKILL.md").write_text("mine")
        (skills / "brain-old").mkdir()
        (skills / "brain-check-memory" / "SKILL.md").write_text("edited")
        run("deploy", str(self.target))
        self.assertEqual((skills / "mySkill" / "SKILL.md").read_text(), "mine")
        self.assertFalse((skills / "brain-old").exists())
        self.assertNotEqual((skills / "brain-check-memory" / "SKILL.md").read_text(), "edited")

    def testOneDeployAtATime(self):
        from core import lock  # noqa: PLC0415
        from install import deploy  # noqa: PLC0415
        short = lambda brain, name, wait=None: held(brain, name, wait=0)  # noqa: E731
        held = lock.held
        with held(self.target, "deploy"), mock.patch.object(deploy.lock, "held", short), \
                mock.patch.object(deploy, "deployLocked", side_effect=AssertionError("two at once")), \
                self.assertRaisesRegex(SystemExit, "another deploy"):
            deploy.deploy(self.target)

    def testNoSyncTurnWhileFilesAreWritten(self):
        from core import lock  # noqa: PLC0415
        from install import deploy  # noqa: PLC0415
        run("init", str(self.target))

        def busy(*_):
            with self.assertRaises(lock.Busy), deploy.sync.held(self.target, 0):
                pass
            raise deploy.swap.Blocked("seen")
        with mock.patch.object(deploy.sync, "enabled", return_value=True), mock.patch.object(deploy, "sourceVersion", return_value="9.9.9"), \
                mock.patch.object(deploy.swap, "write", busy), self.assertRaisesRegex(SystemExit, "seen"):
            deploy.deploy(self.target, makeBackup=False)
        with deploy.sync.held(self.target, 0):  # and it goes on
            pass

    def testSkillFrontmatter(self):
        for skill in (BRAIN.parent.parent / "skills").iterdir():
            text = (skill / "SKILL.md").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), skill.name)
            head = text.split("---")[1]
            self.assertIn(f"name: {skill.name}\n", head)
            desc = [l for l in head.splitlines() if l.startswith("description: ")]
            self.assertTrue(desc and len(desc[0]) < 400, skill.name)
            self.assertRegex(skill.name, r"^brain-[a-z0-9-]+$")

    def testDeployRefusesNonBrain(self):
        self.target.mkdir()
        r = run("deploy", str(self.target))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((self.target / ".brain").exists())

    def testRefusesTargetInsideBrainDev(self):
        r = run("init", str(BRAIN.parent.parent / "tmpBrain"))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((BRAIN.parent.parent / "tmpBrain").exists())


if __name__ == "__main__":
    unittest.main()
