import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from tests import helpers  # noqa: F401

from memory import cardReminder  # noqa: E402


def entry(kind, content, ts="2026-01-01T00:00:00.000Z"):
    return json.dumps({"type": kind, "timestamp": ts, "message": {"content": content}})


class TestCardReminder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.card = root / "lastSession.md"
        self.card.write_text("cards")
        os.utime(self.card, (0, 0))  # old card
        cardReminder.CARD_FILE = self.card
        self.transcript = root / "t.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def data(self, lines, **extra):
        self.transcript.write_text("\n".join(lines), encoding="utf-8")
        return {"session_id": "s1", "transcript_path": str(self.transcript), **extra}

    def editSession(self):
        return [entry("user", "fix it"),
                entry("assistant", [{"type": "tool_use", "name": "Edit", "input": {}}])]

    def testRemindsAfterEdit(self):
        self.assertTrue(cardReminder.shouldRemind(self.data(self.editSession())))

    def testQuietForShortChat(self):
        lines = [entry("user", "hi"), entry("assistant", [{"type": "text", "text": "hello"}])]
        self.assertFalse(cardReminder.shouldRemind(self.data(lines)))

    def testRemindsAfterLongChat(self):
        lines = [entry("user", f"q{i}") for i in range(cardReminder.MIN_PROMPTS)]
        self.assertTrue(cardReminder.shouldRemind(self.data(lines)))

    def testQuietWhenCardWritten(self):
        os.utime(self.card, (time.time(), time.time()))
        self.assertFalse(cardReminder.shouldRemind(self.data(self.editSession())))

    def testOncePerSession(self):
        lines = self.editSession() + [entry("user", "Stop hook feedback:\n" + cardReminder.reason())]
        self.assertFalse(cardReminder.shouldRemind(self.data(lines)))

    def testHookFeedbackIsNotAPrompt(self):
        lines = [entry("user", f"q{i}") for i in range(cardReminder.MIN_PROMPTS - 1)]
        lines.append(entry("user", "Stop hook feedback:\nother hook"))
        self.assertFalse(cardReminder.shouldRemind(self.data(lines)))

    def testTempFilesAreNoBrainChange(self):
        brain = Path(self.tmp.name) / "b"
        (brain / "daily").mkdir(parents=True)
        start = time.time() - 10
        (brain / "daily" / ".bt1234abcd.tmp").write_text("left over")
        self.assertFalse(cardReminder.brainChangedSince(brain, start))
        (brain / "daily" / "2026-12-13.md").write_text("note")
        self.assertTrue(cardReminder.brainChangedSince(brain, start))

    def testQuietWhenHookActive(self):
        data = self.data(self.editSession(), stop_hook_active=True)
        self.assertFalse(cardReminder.shouldRemind(data))


if __name__ == "__main__":
    unittest.main()
