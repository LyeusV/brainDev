"""Run: python -m unittest discover tests"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BRAIN = Path(__file__).resolve().parent.parent / "runtime" / "brain.py"
DATA = tempfile.TemporaryDirectory()  # backups and state go here, never to the real %LOCALAPPDATA%


def run(*args, data=None, input=None):
    env = {**os.environ, "LOCALAPPDATA": data or DATA.name}
    return subprocess.run([sys.executable, str(BRAIN), *args], capture_output=True, text=True,
                          encoding="utf-8", env=env, input=input)


class TestBrain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target = Path(self.tmp.name) / "brain"

    def tearDown(self):
        self.tmp.cleanup()

    def testInitCreatesBrain(self):
        r = run("init", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        for path in ["AGENTS.md", "CLAUDE.md", "memory/profile.md", "templates/daily.md", "templates/person.md", "templates/task.md",
                     "private", "areas/people", "skillsLocal",
                     "inbox", ".brain/brain.py", ".brain/brain.cmd", ".brain/hooks/sessionStart.py", ".brain/version.txt",
                     ".claude/settings.json", ".claude/skills/brain-check-memory/SKILL.md",
                     ".claude/skills/brain-weekly-review/SKILL.md", ".agents/skills/brain-check-memory/SKILL.md",
                     ".codex/hooks.json", ".agents/hooks.json", ".brain/clients/agents.py"]:
            self.assertTrue((self.target / path).exists(), path)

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
