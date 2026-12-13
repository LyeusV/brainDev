"""Secret scan: patterns, Claude PreToolUse hook, doctor and capture."""

import json
import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from tests.helpers import run


from doctor import doctor  # noqa: E402
from safety import secretScan  # noqa: E402

FAKE_GH = "ghp_" + "a1B2c3D4e5" * 4  # built at runtime: no real-looking token in the source
GOLDEN = Path(__file__).with_name("secretGolden.txt")
ALPHABETS = {"R": "abcdefghijkmnopqrstuvwyzABCDEFGHJKLMNPQRSTUVWYZ23456789", "U": "ABCDEFGHJKLMNPQRSTUVWYZ234567",
             "H": "0123456789abcdef"}


def goldenCases():
    """(expected kind or None, text) from secretGolden.txt, {R:n}/{U:n}/{H:n} filled with fixed random characters."""
    rng = random.Random(7)

    def fill(m):
        while True:
            value = "".join(rng.choice(ALPHABETS[m.group(1)]) for _ in range(int(m.group(2))))
            if any(c.isdigit() for c in value):
                return value
    for line in GOLDEN.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            kind, text = (part.strip() for part in line.split("|", 1))
            yield (None if kind == "-" else kind), re.sub(r"\{([RUH]):(\d+)\}", fill, text).replace("\\n", "\n")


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
            "sk-ant-" + "x1" * 15: "Anthropic key",
            "AKIA" + "ABCDEFGHIJKLMNOP": "AWS key",
            "-----BEGIN OPENSSH PRIVATE KEY-----": "private key",
        }
        for text, kind in hits.items():
            self.assertIn(kind, secretScan.scan(text), text)
        for text in ["No secrets (passwords, keys, tokens) in notes.", "token: <in password manager>",
                     "password: short1", "secret: true", "the password is in Bitwarden",
                     "reviewAt: 2026-12-10", "sk-learn is a library"]:
            self.assertEqual(secretScan.scan(text), [], text)

    def testGolden(self):
        cases = list(goldenCases())
        self.assertGreater(len(cases), 40)
        for kind, text in cases:
            found = secretScan.scan(text)
            if kind is None:
                self.assertEqual(found, [], f"false positive: {text}")
            else:
                self.assertIn(kind, found, f"missed: {text}")

    def testEveryKindHasAGoldenCase(self):
        kinds = {kind for kind, _ in goldenCases()}
        self.assertEqual({name for name, _ in secretScan.PATTERNS} - kinds, set())

    def testHookIgnoresWrongShapes(self):
        note = str(self.brain / "inbox" / "x.md")
        for data in [[], 5, "x", None, {"tool_name": "Write", "tool_input": 7},
                     {"tool_name": "Write", "tool_input": {"file_path": 5, "content": FAKE_GH}},
                     {"tool_name": "Write", "cwd": 5, "tool_input": {"file_path": "x.md", "content": FAKE_GH}},
                     {"tool_name": "MultiEdit", "tool_input": {"file_path": note, "edits": 5}},
                     {"tool_name": "MultiEdit", "tool_input": {"file_path": note, "edits": [5, {"new_string": 7}]}}]:
            self.assertIsNone(secretScan.hook(data, self.brain.resolve()), data)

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
        self.assertEqual(settings["hooks"]["PreToolUse"][0]["matcher"], "Write|Edit|MultiEdit|Bash|PowerShell")

    def testShellWriteIntoBrain(self):  # 6.3 problem 1: a note written by a script skipped the check
        brain, other = str(self.brain), str(Path(self.tmp.name) / "app")
        def shell(command, cwd=brain, tool="Bash"):
            return secretScan.hook({"tool_name": tool, "cwd": cwd, "tool_input": {"command": command}},
                                   self.brain.resolve())
        self.assertIsNotNone(shell(f"echo 'key {FAKE_GH}' > inbox/x.md"))
        self.assertIsNotNone(shell(f"python - <<'EOF'\nopen('n.md','w').write('{FAKE_GH}')\nEOF"))
        self.assertIsNotNone(shell(f"Set-Content {brain}\\inbox\\x.md '{FAKE_GH}'", cwd=other, tool="PowerShell"))
        self.assertIsNone(shell(f"echo '{FAKE_GH}' > private/gh.md"))  # private/ is the place for secrets
        self.assertIsNone(shell(f"curl -H 'Authorization: token {FAKE_GH}' https://api.github.com"))  # no write
        self.assertIsNone(shell(f"echo 'key {FAKE_GH}' > .env", cwd=other))  # not the brain
        self.assertIsNone(shell("echo 'plain note' > inbox/x.md"))
        for data in [{"tool_name": "Bash"}, {"tool_name": "Bash", "tool_input": {"command": 5}},
                     {"tool_name": "Bash", "cwd": 5, "tool_input": {"command": f"echo {FAKE_GH} > x"}}]:
            self.assertIsNone(secretScan.hook(data, self.brain.resolve()), data)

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

    def testCaptureWarnsAndSavesSecretText(self):
        r = run("capture", f"my token {FAKE_GH}", "--brain", str(self.brain))
        self.assertIn("warning: possible GitHub token", r.stderr)
        self.assertNotIn(FAKE_GH, r.stderr + r.stdout)
        self.assertIn("captured text", r.stdout)
        self.assertTrue((self.brain / "inbox" / "textWithPossibleSecret.md").is_file())


if __name__ == "__main__":
    unittest.main()
