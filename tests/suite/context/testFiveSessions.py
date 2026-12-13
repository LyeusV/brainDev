"""6.1 five sessions over five days: archive + context build each day; day 5 still remembers what matters."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from tests import helpers  # noqa: F401

from context import build as context  # noqa: E402
from memory import cards  # noqa: E402

DAYS = [f"2026-12-{d:02d}" for d in range(9, 14)]


class TestFiveSessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name)
        for d in ("memory", "plans", "projects/notesApp"):
            (self.brain / d).mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        (self.brain / rel).write_text(text, encoding="utf-8")

    def testDayFiveStillRemembers(self):
        self.write("memory/profile.md", "# Profile\n- name: Lye, writes Python\n- likes short answers\n")
        self.write("memory/soul.md", "# Soul\nCalm and direct.")
        self.write("memory/rules.md", "# Rules\n- always ask before pushing. Why: pushes are outward-facing.\n")
        self.write("projects/notesApp/notesApp.md", "# notesApp\n\n## Next\n- [ ] sync\n\n## Decisions\n")
        outputs = {}
        for i, day in enumerate(DAYS):
            now = datetime.fromisoformat(f"{day} 21:00")
            old = (self.brain / "memory" / "lastSession.md")
            text = old.read_text(encoding="utf-8") if old.is_file() else "# Last Sessions\n\n"
            head, rest = text.split("\n\n", 1)[0], text.split("\n\n", 1)[1] if "\n\n" in text else ""
            card = (f"## {day} 20:00 · topic{i} · abcd000{i}\n- did thing{i}\n"
                    f"**Decision:** decision{i}\n**Open:** open{i}\n**Project:** notesApp\n\n")
            self.write("memory/lastSession.md", head + "\n\n" + card + rest)
            self.write(f"plans/{day}.md", f"# {day}\n\n## Plan\n- [ ] planItem{i}\n")
            if i == 1:  # a rule and a thread appear on day 2
                self.write("memory/threads.md", "# Open Threads\n\n### syncThread\nStatus: open (2026-12-10)\nNext step: pick a tool\n")
            cards.archive(self.brain, now)
            outputs[i] = context.build(self.brain, now, agent="claude")
        day5 = outputs[4]
        for must in ("Lye, writes Python", "Calm and direct", "always ask before pushing", "planItem4",
                     "syncThread", "pick a tool", "Now: 2026-12-13 21:00"):
            self.assertIn(must, day5)
        for i in range(0, 4):  # unfinished items of earlier plans stay visible
            self.assertIn(f"planItem{i}", day5)
        live = (self.brain / "memory" / "lastSession.md").read_text(encoding="utf-8")
        self.assertIn("topic4", live)  # today's card stays live
        for i in range(0, 3):  # old cards are archived to diary/, not lost
            self.assertNotIn(f"topic{i}", live)
            diary = (self.brain / "diary" / f"{DAYS[i]}.md").read_text(encoding="utf-8")
            self.assertIn(f"did thing{i}", diary)
        decisions = (self.brain / "projects" / "notesApp" / "notesApp.md").read_text(encoding="utf-8")
        self.assertEqual(decisions.count("decision0"), 1)  # archived once, never twice
        before = {p: p.read_bytes() for p in self.brain.rglob("*") if p.is_file()}
        cards.archive(self.brain, datetime.fromisoformat("2026-12-13 21:00"))
        self.assertEqual(before, {p: p.read_bytes() for p in self.brain.rglob("*") if p.is_file()})  # idempotent


if __name__ == "__main__":
    unittest.main()
