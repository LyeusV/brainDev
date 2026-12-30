"""core/sections.py: text brain adds to a section never lands inside a block brain rewrites (found 2026-12-22: a session
card, a decision and a plan item were wiped by the next links pass)."""

import re
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from tests import ready
from tests.helpers import run

from core.sections import BLOCKS, appendTo, blockStart, closed, fences, section, withoutCode  # noqa: E402
from links import auto  # noqa: E402
from memory import cards  # noqa: E402
from tasks.planItems import addItem, items, putBack  # noqa: E402

START, END = BLOCKS["related"]
BLOCK = f"{START}\n## Related\n- [[shop]]\n{END}\n"


class TestSections(unittest.TestCase):
    def testSectionEndsBeforeABlock(self):
        text = f"# d\n\n## Sessions\n### one\n- x\n\n{BLOCK}"
        start, end = section(text, "Sessions")
        self.assertEqual(text[start:end], "## Sessions\n### one\n- x\n\n")
        new = appendTo(text, "Sessions", "### two\n- y\n")
        self.assertEqual(new, f"# d\n\n## Sessions\n### one\n- x\n### two\n- y\n\n{BLOCK}")

    def testHeadingInACodeBlockEndsNothing(self):
        text = "## Sessions\n### one\n```sh\n## not a heading\n```\n- x\n\n## Next\nz\n"
        self.assertTrue(text[slice(*section(text, "Sessions"))].endswith("- x\n\n"))
        self.assertEqual(section("## A\n```\n## B\n", "A"), (0, 9))  # a fence that is never closed hides nothing

    def testAFenceInAListItemEndsWithTheItem(self):
        text = "- [ ] deploy\n  ```\n  npm run deploy\n- [ ] call Ali\n- [ ] restart\n  ```\n  - [ ] no item\n  ```\n"
        self.assertEqual([b.text for b in items(text)], ["deploy", "call Ali", "restart"])
        self.assertEqual([text[a:b] for a, b in fences(text)[0]], ["  ```\n  npm run deploy\n", "  ```\n  - [ ] no item\n  ```"])
        self.assertEqual(closed("a\n  ```\n  b"), "a\n  ```\n  b\n  ```")
        start = time.process_time()
        for long in ("```a\n" * 50_000, "  ```a\n- x\n" * 30_000, "- a\n" * 100_000 + "```\n"):
            fences(long)
        self.assertLess(time.process_time() - start, 10)

    def testAnOpenFenceAboveTheSectionIsClosed(self):
        """Else a fence in the entry would close it, and the heading would be code: one more `## Sessions` per card."""
        text = "# d\n\n```\nls\n\n## Sessions\n### one\n"
        for n in range(3):
            text = appendTo(text, "Sessions", f"### {n}\n```\ncode\n```\n")
        self.assertEqual((text.count("## Sessions"), text.startswith("# d\n\n```\nls\n```\n\n## Sessions\n### one\n### 0\n")), (1, True), text)

    def testAMarkWithoutItsEndIsNoBlock(self):
        self.assertIsNone(blockStart(f"text {START}\n"))

    def testPlanItemStaysOutOfTheBlock(self):
        new = addItem(f"# p\n\n## Plan\n- [ ] a\n\n{BLOCK}", "b")
        self.assertEqual(new, f"# p\n\n## Plan\n- [ ] a\n- [ ] b\n\n{BLOCK}")
        self.assertIn("- [ ] b", auto.withBlock(new, "related", "Related", []))

    def testForeignTextInABlockIsMovedOutNotWiped(self):
        text = f"# d\n\n## Sessions\n### one\n\n{START}\n### two\n- **Open:** y\n\n## Related\n- [[shop]]\nmy line\n{END}\n"
        new = auto.withBlock(text, "related", "Related", ["- [[pg]]"])
        self.assertEqual(new, f"# d\n\n## Sessions\n### one\n### two\n- **Open:** y\n\nmy line\n\n{START}\n## Related\n- [[pg]]\n{END}\n")
        gone = auto.withBlock(text, "related", "Related", [])
        self.assertIn("### two\n- **Open:** y", gone)
        self.assertNotIn("brain:related", gone)


class TestArchiveThenLinks(unittest.TestCase):
    def testCardAndDecisionSurviveTheNextPass(self):
        with tempfile.TemporaryDirectory() as t:
            brain = Path(t) / "brain"
            ready.brain(brain)
            day = brain / "diary" / "diary-2026-12-04.md"
            day.write_bytes(f"# 2026-12-04\n\n## Sessions\n### 09:00 · old · abcd0001\n- a\n\n{BLOCK}".encode())
            note = brain / "projects" / "shop" / "shop.md"
            note.parent.mkdir(parents=True)
            note.write_bytes(f"# shop\n\n## Decisions\n- 2026-12-01: one\n\n{BLOCK.replace('related', 'contents').replace('Related', 'Contents')}".encode())
            for stamp, day_ in (("2026-12-04-1000", "2026-12-04 10:00"), ("2026-12-09-1000", "2026-12-09 10:00"),
                                ("2026-12-10-1000", "2026-12-10 10:00")):
                (brain / "lastSessions" / f"session-{stamp}-claude-abcd0002.md").write_bytes(
                    f"## {day_} · shop · abcd0002\n- did it\n**Decision:** use sqlite\n**Project:** shop\n".encode())
            self.assertEqual(cards.archive(brain, datetime(2026, 12, 10, 12)), 1)
            for path, kind, added in ((day, "related", "- did it"), (note, "contents", "2026-12-04: use sqlite")):
                text = path.read_text(encoding="utf-8")
                self.assertIn(added, text)
                self.assertIn(added, auto.withBlock(text, kind, kind.title(), []))

    def testAnItemComesBackAboveNoOthersChild(self):
        text = "## Plan\n- [ ] a\n  - [ ] new child of a\n- [ ] c\n"
        self.assertEqual(putBack(text, 2, "- [ ] b"), text + "- [ ] b\n")
        self.assertEqual(putBack(text, 3, "- [ ] b"), "## Plan\n- [ ] a\n  - [ ] new child of a\n- [ ] b\n- [ ] c\n")

    def testANewSectionStandsAboveTheBlock(self):
        text = f"# shop\n\nwords\n\n{BLOCK}"
        self.assertEqual(appendTo(text, "Decisions", "- one"), f"# shop\n\nwords\n\n## Decisions\n- one\n{BLOCK}")

    def testWithoutCode(self):
        text = "[[a]]\n- step:\n  ```md\n  [[no1]]\n  ```\n> ```\n> [[no2]]\n> ```\n> [[b]]\n`[[no3]]` [[c]]\n~~~\n[[no4]]\n~~~\n[[d]]\n"
        self.assertEqual(re.findall(r"\[\[(\w+)\]\]", withoutCode(text)), ["a", "b", "c", "d"])


if __name__ == "__main__":
    unittest.main()
