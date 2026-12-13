import json
import os
import subprocess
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

    def testSessionCardDecidesNotFileTime(self):  # review 3 bug 3: another write of the file is no card
        sid = "0123abcd-1111-2222-3333-444455556666"
        data = {**self.data(self.editSession()), "session_id": sid}
        os.utime(self.card, (time.time(), time.time()))  # archive or another session rewrote the file
        self.assertTrue(cardReminder.shouldRemind(data))
        self.card.write_text("# Last Sessions\n\n## 2026-12-13 10:00 · fix · 0123abcd\n- x\n", encoding="utf-8")
        os.utime(self.card, (0, 0))
        self.assertFalse(cardReminder.shouldRemind(data))

    def testStateReminderSurvivesArchiveAtStart(self):  # review 3 bug 3 (Codex / Antigravity)
        root = Path(self.tmp.name)
        brain = root / "brain"
        (brain / "memory").mkdir(parents=True)
        card = brain / "memory" / "lastSession.md"
        card.write_text("# Last Sessions\n", encoding="utf-8")
        saved = (cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR)
        cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = brain, card, root / "state"
        try:
            data = {"session_id": "abcdef01-2222-3333-4444-555566667777"}
            cardReminder.markStart("codex", data)
            card.write_text("# Last Sessions\n\n## 2026-12-13 09:00 · other · 99999999\n- y\n", encoding="utf-8")
            note = brain / "note.md"
            note.write_text("work", encoding="utf-8")
            later = time.time() + 5
            os.utime(note, (later, later))
            os.utime(card, (later, later))
            self.assertTrue(cardReminder.shouldRemindState("codex", data))
            self.assertFalse(cardReminder.shouldRemindState("codex", data))  # once
        finally:
            cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = saved

    def testStateQuietWithOwnCard(self):
        root = Path(self.tmp.name)
        brain = root / "brain2"
        (brain / "memory").mkdir(parents=True)
        card = brain / "memory" / "lastSession.md"
        card.write_text("# Last Sessions\n", encoding="utf-8")
        saved = (cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR)
        cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = brain, card, root / "state2"
        try:
            data = {"conversationId": "fedcba98-0000"}
            cardReminder.markStart("antigravity", data)
            note = brain / "note.md"
            note.write_text("work", encoding="utf-8")
            later = time.time() + 5
            os.utime(note, (later, later))
            card.write_text("# Last Sessions\n\n## 2026-12-13 09:00 · mine · fedcba98 [keep]\n- y\n", encoding="utf-8")
            self.assertFalse(cardReminder.shouldRemindState("antigravity", data))
        finally:
            cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = saved

    def testQuietWhenHookActive(self):
        data = self.data(self.editSession(), stop_hook_active=True)
        self.assertFalse(cardReminder.shouldRemind(data))


class TestArchiveBeforeStart(unittest.TestCase):
    """review 3 bug 3, end to end: the archive at session start must not count as "card written"."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        r = helpers.run("init", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def hook(self, name, sid):
        env = {**os.environ, "BRAIN_HOOK_RAISE": "1"}
        return subprocess.run([sys.executable, "-I", str(self.brain / ".brain" / "hooks" / name), "--agent", "codex"],
                              input=json.dumps({"session_id": sid}), capture_output=True, text=True, encoding="utf-8",
                              env=env, cwd=self.brain)

    def testFirstSessionOfDayStillReminded(self):
        card = self.brain / "memory" / "lastSession.md"
        card.write_text(card.read_text(encoding="utf-8") + "\n## 2020-01-01 10:00 · old · 11111111\n- x\n"
                        "\n## 2020-01-02 10:00 · older day kept · 22222222\n- y\n"
                        "\n## 2020-01-03 10:00 · last day · 33333333\n- z\n", encoding="utf-8")
        sid = "4444aaaa-0000-0000-0000-000000000000"
        r = self.hook("sessionStart.py", sid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.brain / "diary" / "2020-01-01.md").is_file())  # the archive ran
        self.assertEqual(self.hook("stop.py", sid).stdout.strip(), "")  # no work yet: no reminder
        note = self.brain / "inbox" / "idea.md"
        note.write_text("idea", encoding="utf-8")
        later = time.time() + 5
        os.utime(note, (later, later))
        self.assertIn('"decision": "block"', self.hook("stop.py", sid).stdout)


if __name__ == "__main__":
    unittest.main()
