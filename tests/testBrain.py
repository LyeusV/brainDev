"""Run: python -m unittest discover tests"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BRAIN = Path(__file__).resolve().parent.parent / "src" / "brain.py"


def run(*args):
    return subprocess.run([sys.executable, str(BRAIN), *args], capture_output=True, text=True)


class TestBrain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target = Path(self.tmp.name) / "brain"

    def tearDown(self):
        self.tmp.cleanup()

    def testInitCreatesBrain(self):
        r = run("init", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        for path in ["AGENTS.md", "CLAUDE.md", "memory/profile.md", "templates/daily.md",
                     "inbox", ".brain/brain.py", ".brain/brain.cmd", ".brain/context.py", ".brain/version.txt",
                     ".claude/settings.json"]:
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
