"""tools/agentScenario.py: every assistant message of the session is recorded (6.3 problem 9)."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from tests import helpers

spec = importlib.util.spec_from_file_location("agentScenario", helpers.ROOT / "tools" / "agentScenario.py")
agentScenario = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agentScenario)


class TestAgentScenario(unittest.TestCase):
    def testAllAssistantMessagesAndReminder(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / ".claude" / "projects" / "C--x"
            folder.mkdir(parents=True)
            lines = [{"type": "user", "message": {"content": "hi"}},
                     {"type": "assistant", "message": {"content": [{"type": "text", "text": "first answer"},
                                                                    {"type": "tool_use", "name": "Bash"}]}},
                     {"type": "attachment", "attachment": {"type": "hook_blocking_error",
                                                           "blockingError": agentScenario.MARK + " ..."}},
                     {"type": "assistant", "message": {"content": [{"type": "text", "text": "card written"}]}}]
            (folder / "abc.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n5\n",
                                              encoding="utf-8")
            path = agentScenario.transcriptOf("abc", home=tmp)
            self.assertEqual(agentScenario.readTranscript(path), (["first answer", "card written"], True))
            self.assertEqual(agentScenario.readTranscript(agentScenario.transcriptOf("none", home=tmp)), ([], False))
            self.assertIsNone(agentScenario.transcriptOf(None, home=tmp))


if __name__ == "__main__":
    unittest.main()
