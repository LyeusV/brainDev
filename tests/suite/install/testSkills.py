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

    def testReview5Wording(self):
        inbox = (SKILLS / "brain-process-inbox" / "SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("every processed inbox file", inbox)  # 15: filed cards are moved, not trashed
        self.assertIn("raw file's `usedIn:`", inbox)  # 16: usedIn lives in the raw file (brainFormat)
        self.assertIn("doctor` reminds", inbox)
        self.assertIn("link without page text", inbox)  # 14: Web Clipper cards are not fetched again
        dream = (SKILLS / "brain-dream" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("day after the end date", dream)  # 17a: the last day is not read twice
        self.assertIn("never overwrite", dream)  # 17b: a second run appends
        self.assertIn("## Decisions", dream)  # 19
        self.assertNotIn("type: note", dream)  # 18: not a brainFormat type
        self.assertIn("`inbox/dream-<YYYY-MM-DD>.md`", dream)  # K17: <kind>-<day>
