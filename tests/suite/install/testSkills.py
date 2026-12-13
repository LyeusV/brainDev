import re
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[3] / "skills"
MAX_DESCRIPTION = 300


class TestSkills(unittest.TestCase):
    def testFrontMatterAndNoDaily(self):
        files = sorted(SKILLS.glob("*/SKILL.md"))
        self.assertTrue(any(f.parent.name == "brain-dream" for f in files))
        for f in files:
            text = f.read_text(encoding="utf-8")
            m = re.match(r"---\nname: (.+)\ndescription: (.+)\n(?:[a-z-]+: .+\n)*---\n", text)
            self.assertIsNotNone(m, f)
            self.assertEqual(m.group(1), f.parent.name)
            self.assertLessEqual(len(m.group(2)), MAX_DESCRIPTION, f)
            self.assertNotIn("daily/", text, f)
