"""Secret scan: patterns, Claude PreToolUse hook, doctor and capture."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from testBrain import BRAIN, run

sys.path.insert(0, str(BRAIN.parent))
from doctor import doctor  # noqa: E402
from safety import secretScan  # noqa: E402

FAKE_GH = "ghp_" + "a1B2c3D4e5" * 4  # built at runtime: no real-looking token in the source


class TestSecretScan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        run("init", str(self.brain))
        doctor.LINKS_FILE = Path(self.tmp.name) / "links.json"

    def tearDown(self):
        self.tmp.cleanup()

    def testPatterns(self):
        hits = {
            "password: Hunter2xyz": "password or key",
            "şifre = abc12345XY": "password or key",
            "api_key=9f8e7d6c5b4a": "password or key",
            FAKE_GH: "GitHub token",
            "sk-ant-" + "x1" * 15: "API key (sk-)",
            "AKIA" + "ABCDEFGHIJKLMNOP": "AWS key",
            "-----BEGIN OPENSSH PRIVATE KEY-----": "private key",
        }
        for text, kind in hits.items():
            self.assertIn(kind, secretScan.scan(text), text)
        for text in ["No secrets (passwords, keys, tokens) in notes.", "token: <in password manager>",
                     "password: short1", "secret: true", "the password is in Bitwarden",
                     "reviewAt: 2026-12-10", "sk-learn is a library"]:
            self.assertEqual(secretScan.scan(text), [], text)

    def hookRun(self, data):
        return subprocess.run([sys.executable, str(self.brain / ".brain" / "hooks" / "preToolUse.py")],
                              input=json.dumps(data).encode(), capture_output=True)

    def testHookBlocksOnlyBrainWrites(self):
        note = str(self.brain / "inbox" / "x.md")
        r = self.hookRun({"tool_name": "Write", "tool_input": {"file_path": note, "content": f"key {FAKE_GH}"}})
        self.assertEqual(r.returncode, 2)
        self.assertIn(b"GitHub token", r.stderr)
        self.assertNotIn(FAKE_GH.encode(), r.stderr)
        r = self.hookRun({"tool_name": "Edit", "tool_input": {"file_path": note, "new_string": "fine text"}})
        self.assertEqual(r.returncode, 0)
        outside = str(Path(self.tmp.name) / "project" / ".env")
        r = self.hookRun({"tool_name": "Write", "tool_input": {"file_path": outside, "content": FAKE_GH}})
        self.assertEqual(r.returncode, 0)
        secret = str(self.brain / "private" / "bank.md")
        r = self.hookRun({"tool_name": "Write", "tool_input": {"file_path": secret, "content": f"key {FAKE_GH}"}})
        self.assertEqual(r.returncode, 0)
        r = self.hookRun({"tool_name": "MultiEdit", "tool_input": {
            "file_path": note, "edits": [{"old_string": "a", "new_string": "password: Hunter2xyz"}]}})
        self.assertEqual(r.returncode, 2)
        r = subprocess.run([sys.executable, str(self.brain / ".brain" / "hooks" / "preToolUse.py")],
                           input=b"not json", capture_output=True)
        self.assertEqual(r.returncode, 0)

    def testHookInSettings(self):
        settings = json.loads((self.brain / ".claude" / "settings.json").read_text())
        self.assertEqual(settings["hooks"]["PreToolUse"][0]["matcher"], "Write|Edit|MultiEdit")

    def testDoctor(self):
        (self.brain / "resources" / "aws.md").write_text("password: Hunter2xyz", encoding="utf-8")
        (self.brain / "private" / "bank.md").write_text("password: Hunter2xyz", encoding="utf-8")
        found = doctor.check(self.brain)
        msgs = " ".join(m for _, m in found)
        self.assertIn("looks like a secret (password or key) in resources/aws.md", msgs)
        self.assertIn("in resources/aws.md: move it to private/", msgs)
        self.assertIn("1 private files", msgs)
        self.assertNotIn("bank", msgs)
        self.assertNotIn("Hunter2xyz", msgs)

    def testCaptureRefusesSecretText(self):
        r = run("capture", f"my token {FAKE_GH}", "--brain", str(self.brain))
        self.assertIn("looks like a secret", r.stdout)
        self.assertEqual([p.name for p in (self.brain / "inbox").iterdir()], [".gitkeep"])


if __name__ == "__main__":
    unittest.main()
