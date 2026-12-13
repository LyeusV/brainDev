import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from tests.helpers import run

from context import build as context  # noqa: E402
from memory import cardReminder, cards  # noqa: E402


class TestCardHeading(unittest.TestCase):
    def testNewAndOldHeadings(self):
        self.assertEqual(cards.parse("## 2026-12-13 14:05 · user block · ab12cd34"),
                         {"date": "2026-12-13", "time": "14:05", "topic": "user block", "session": "ab12cd34"})
        self.assertEqual(cards.parse("## 2026-12-13 14:05 · deploy fix"),
                         {"date": "2026-12-13", "time": "14:05", "topic": "deploy fix", "session": None})
        self.assertEqual(cards.parse("## 2026-12-13 14:05 · a · b · --------")["session"], "--------")
        self.assertEqual(cards.parse("## 2026-12-13 14:05 · a · b · --------")["topic"], "a · b")
        self.assertIsNone(cards.parse("## Notes"))
        self.assertIsNone(cards.parse("# Last Sessions"))

    def testNewCardArchivedWithSession(self):
        with tempfile.TemporaryDirectory() as t:
            brain = Path(t)
            (brain / "memory").mkdir()
            body = "".join(f"## 2026-12-{d:02d} 10:00 · task {d} · abcd{d:04d}\n- x{d}\n**Decision:** d{d}\n\n"
                           for d in range(9, 3, -1))
            (brain / "memory" / "lastSession.md").write_text("# Last Sessions\n\n" + body, encoding="utf-8")
            self.assertEqual(cards.archive(brain), 1)
            day = (brain / "diary" / "2026-12-04.md").read_text(encoding="utf-8")
            self.assertIn("### 10:00 · task 4 · abcd0004\n- x4\n**Decision:** d4", day)


class TestSessionId(unittest.TestCase):
    def testFromHookInput(self):
        sid = "0f3c9a7e-1111-2222-3333-444455556666"
        self.assertEqual(cardReminder.session8("claude", {"session_id": sid}), "0f3c9a7e")
        self.assertEqual(cardReminder.session8("codex", {"session_id": sid}), "0f3c9a7e")
        self.assertEqual(cardReminder.session8("antigravity", {"conversationId": sid}), "0f3c9a7e")

    def testUnknown(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": ""}):
            self.assertEqual(cardReminder.session8("claude", {}), cards.UNKNOWN_SESSION)
        self.assertEqual(cardReminder.session8("codex", {"session_id": "<>"}), cards.UNKNOWN_SESSION)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "feedbeef-aa"}):
            self.assertEqual(cardReminder.session8("claude", {}), "feedbeef")

    def testContextLine(self):
        with tempfile.TemporaryDirectory() as t:
            out = context.build(Path(t), datetime(2026, 12, 13, 9, 0), session="ab12cd34")
            self.assertIn("Now: 2026-12-13 09:00\nSession: ab12cd34\n", out)
            self.assertIn("Session: -------- (unknown)", context.build(Path(t), session=cards.UNKNOWN_SESSION))
            self.assertNotIn("Session:", context.build(Path(t)))

    def testReminderNamesSession(self):
        self.assertIn("· ab12cd34`", cardReminder.reason("ab12cd34"))
        self.assertIn("only made a plan", cardReminder.reason())

    def testHookPrintsSession(self):
        with tempfile.TemporaryDirectory() as t:
            brain, data = Path(t) / "brain", str(Path(t) / "data")
            self.assertEqual(run("init", str(brain), data=data).returncode, 0)
            env = {**os.environ, "LOCALAPPDATA": data}
            env.pop("BRAIN_SKIP", None)
            r = subprocess.run([sys.executable, "-I", str(brain / ".brain" / "hooks" / "sessionStart.py")], cwd=brain,
                               input=b'{"session_id": "9a8b7c6d-0000"}', capture_output=True, env=env, timeout=60)
            self.assertIn(b"Session: 9a8b7c6d\n", r.stdout)


if __name__ == "__main__":
    unittest.main()
