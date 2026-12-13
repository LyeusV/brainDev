import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "runtime"))
from context import build as context  # noqa: E402

NOW = datetime(2026, 12, 6, 21, 40)


class TestContext(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name)
        (self.brain / "memory").mkdir()
        (self.brain / "daily").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        (self.brain / rel).write_text(text, encoding="utf-8")

    def testIncludesMemoryAndToday(self):
        self.write("memory/profile.md", "likes Python")
        self.write("daily/2026-12-06.md", "plan: çalış")
        self.write("daily/2026-12-05.md", "yesterday")
        out = context.build(self.brain, NOW)
        self.assertIn("Now: 2026-12-06 21:40", out)
        self.assertIn("likes Python", out)
        self.assertIn("plan: çalış", out)
        self.assertNotIn("yesterday", out)

    def testOnboardingOnlyWhenProfileThin(self):
        self.write("memory/profile.md", "# Profile\n\nWho the user is.")
        self.assertIn("## Onboarding", context.build(self.brain, NOW))
        self.write("memory/profile.md", "# Profile\n- name: Lye\n- dev\n- likes order")
        self.assertNotIn("## Onboarding", context.build(self.brain, NOW))

    def testSkipsPrivateFolderOnly(self):
        self.write("memory/rules.md", "---\nprivate: true\n---\nplain rule")  # frontmatter flag no longer hides
        self.assertIn("plain rule", context.build(self.brain, NOW))
        (self.brain / "projects" / "private").mkdir(parents=True)
        self.write("projects/private/README.md", "secret project")
        self.assertNotIn("secret project", context.build(self.brain, NOW, project="private"))

    def testBudgets(self):
        self.write("memory/profile.md", "a" * 5000)
        out = context.build(self.brain, NOW)
        self.assertIn("[truncated", out)
        for name in ["rules", "threads", "lastSession"]:
            self.write(f"memory/{name}.md", "b" * 2400)
        out = context.build(self.brain, NOW)
        self.assertLessEqual(len(out), context.TOTAL_BUDGET + 200)
        self.assertIn("[budget reached", out)


if __name__ == "__main__":
    unittest.main()
