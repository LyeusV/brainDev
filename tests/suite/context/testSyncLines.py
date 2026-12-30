"""context/build.py: sync's warnings stand at the top, where nothing is cut, and the whole still fits the agent's limit."""

import tempfile
import unittest
from pathlib import Path

from tests import ready
from tests.helpers import run

from context import build  # noqa: E402


class TestSyncLines(unittest.TestCase):
    def testNeverCut(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            ready.brain(brain)
            (brain / "memory" / "rules.md").write_text("".join("- " + "\u015f" * 90 + f" {n}\n" for n in range(60)), encoding="utf-8")
            line = "brain sync: the last 3 turns failed"
            for agent in ("claude", "codex", "antigravity"):
                text = build.output(build.build(brain, agent=agent, warnings=[line]), agent)
                self.assertIn(line, text, agent)
                self.assertNotIn(build.TRUNCATED, text, agent)


if __name__ == "__main__":
    unittest.main()
