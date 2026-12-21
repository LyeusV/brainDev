"""Codex / Antigravity: generated hook files, context output format, state-based card reminder."""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from tests import helpers  # noqa: F401

import host  # noqa: E402
from clients import agents  # noqa: E402
from context import build as context  # noqa: E402
from memory import cardReminder  # noqa: E402


class TestAgentFiles(unittest.TestCase):
    def testBrainFiles(self):
        files = agents.brainFiles(Path("C:/b/brain"))
        codex = json.loads(files[".codex/hooks.json"])
        start = codex["hooks"]["SessionStart"][0]["hooks"][0]
        self.assertEqual(start["command"], f'{host.PYTHON} -I "C:/b/brain/.brain/hooks/sessionStart.py" --agent codex')
        self.assertEqual(start["commandWindows"], start["command"])
        self.assertEqual(codex["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"],
                         f'{host.PYTHON} -I "C:/b/brain/.brain/hooks/userPrompt.py" --agent codex')
        agy = json.loads(files[".agents/hooks.json"])
        self.assertEqual(agy["brain"]["Stop"][0]["command"],
                         f'{host.PYTHON} -I "C:/b/brain/.brain/hooks/stop.py" --agent antigravity')

    def testAntigravityOutputIsInjectSteps(self):
        out = json.loads(context.output("hello ç", "antigravity"))
        self.assertEqual(out["injectSteps"][0]["systemMessage"]["systemMessage"], "hello ç")
        self.assertEqual(context.output("hello", "codex"), "hello")


class TestStateReminder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.brain = root / "brain"
        (self.brain / "memory").mkdir(parents=True)
        (self.brain / ".brain").mkdir()
        (self.brain / "lastSessions").mkdir()
        self.note = self.brain / "memory" / "profile.md"
        self.note.write_text("x")
        os.utime(self.note, (1, 1))
        saved = (cardReminder.BRAIN, cardReminder.STATE_DIR)
        cardReminder.BRAIN, cardReminder.STATE_DIR = self.brain, root / "state"
        self.addCleanup(lambda: setattr(cardReminder, "BRAIN", saved[0]) or setattr(cardReminder, "STATE_DIR", saved[1]))

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, agent, data):
        cardReminder.markStart(agent, data)
        # pretend the session started a minute ago
        path = cardReminder.statePath(agent, data)
        path.write_text(json.dumps({"start": time.time() - 60, "reminded": False}), encoding="utf-8")

    def testQuietWithoutChanges(self):
        data = {"conversationId": "c1"}
        self.start("antigravity", data)
        self.assertFalse(cardReminder.shouldRemindState("antigravity", data))

    def testRemindsOnceAfterBrainChange(self):
        data = {"conversationId": "c1", "continuationActive": False}
        self.start("antigravity", data)
        self.note.write_text("changed")
        self.assertTrue(cardReminder.shouldRemindState("antigravity", data))
        self.assertFalse(cardReminder.shouldRemindState("antigravity", data))  # Antigravity loops otherwise

    def testQuietWhenCardWritten(self):
        data = {"session_id": "s1"}
        self.start("codex", data)
        self.note.write_text("changed")
        (self.brain / "lastSessions" / "session-2026-01-01-1000-codex-s1.md").write_text("## 2026-01-01 10:00 · x · s1\n")
        self.assertFalse(cardReminder.shouldRemindState("codex", data))

    def testCodexStopHookActive(self):
        data = {"session_id": "s1"}
        self.start("codex", data)
        self.note.write_text("changed")
        self.assertFalse(cardReminder.shouldRemindState("codex", {**data, "stop_hook_active": True}))

    def testHiddenFoldersIgnoredAndNoStateNoReminder(self):
        data = {"session_id": "s2"}
        self.start("codex", data)
        (self.brain / ".brain" / "x.py").write_text("code")
        self.assertFalse(cardReminder.shouldRemindState("codex", data))
        self.assertFalse(cardReminder.shouldRemindState("codex", {"session_id": "unknown"}))

    def testMarkStartKeepsFirstStartAndCleansOld(self):
        cardReminder.STATE_DIR.mkdir(parents=True)
        old = cardReminder.STATE_DIR / "codex-old.json"
        old.write_text("{}")
        os.utime(old, (1, 1))
        cardReminder.markStart("codex", {"session_id": "s3"})
        first = cardReminder.statePath("codex", {"session_id": "s3"}).read_text()
        cardReminder.markStart("codex", {"session_id": "s3"})
        self.assertEqual(cardReminder.statePath("codex", {"session_id": "s3"}).read_text(), first)
        self.assertFalse(old.exists())


if __name__ == "__main__":
    unittest.main()
