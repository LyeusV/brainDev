"""Secret scan: patterns, Claude PreToolUse hook, doctor and capture."""

import json
import random
import re
import subprocess
import sys
import tempfile
import time
import os
import unittest
from pathlib import Path
from tests.helpers import run


from doctor import doctor  # noqa: E402
from safety import secretScan  # noqa: E402

FAKE_GH = "ghp_" + "a1B2c3D4e5" * 4  # built at runtime: no real-looking token in the source
GOLDEN = Path(__file__).with_name("secretGolden.txt")
ALPHABETS = {"R": "abcdefghijkmnopqrstuvwyzABCDEFGHJKLMNPQRSTUVWYZ23456789", "U": "ABCDEFGHJKLMNPQRSTUVWYZ234567",
             "H": "0123456789abcdef", "D": "0123456789"}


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
            yield (None if kind == "-" else kind), re.sub(r"\{([RUHD]):(\d+)\}", fill, text).replace("\\n", "\n")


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
            "kart pini: 482913": "password or key", "PIN kodu 4821": "password or key",
            "Kapı pini: 4821#": "password or key", "BitLocker pin: Yaz2026!": "password or key", "PIN:4821": "password or key",
            "PIN: 4821/PUK 12345678": "password or key", "pin: D4!A2#xx": "password or key",
            "| Kart | Pin |\n|---|---|\n| banka | 482913 |": "password or key",
            "api_key=9f8e7d6c5b4a": "password or key",
            FAKE_GH: "GitHub token",
            "sk-ant-" + "x1" * 15: "Anthropic key",
            "AKIA" + "ABCDEFGHIJKLMNOP": "AWS key",
            "-----BEGIN OPENSSH PRIVATE KEY-----": "private key",
        }
        for text, kind in hits.items():
            self.assertIn(kind, secretScan.scan(text), text)
        for text in ["No secrets (passwords, keys, tokens) in notes.", "token: <in password manager>",
                     "password: short1", "secret: true",
                     "password: private/private-2026-12-22-nas.md", "password: [[private-2026-12-22]]", "Şifre private/nas-2026.md içinde",
                     "| NAS | password: private/nas-2026.md |", "Şifreleme: AES-256-GCM", "şifreleme: ChaCha20-Poly1305 v2",
                     "şifrelendi: 2026-12-22T10:00", "the password is in Bitwarden",
                     "- I2C pinleri: GPIO21/GPIO22", "SPI pinleri: SPI1_SCK, SPI1_MISO", "servo pin: PA8/TIM1_CH1",
                     "pin: gpio21/gpio22", "servo pini: GPIO18(PWM0)", "pin: D5=CLK", "LED_PIN:1234", "pin:GPIO21",
                     "| Signal | Pin |\n|---|---|\n| SCK | PA5/SPI1_SCK |\n| MOSI | GPIO23_MOSI |",
                     "reviewAt: 2026-12-10", "sk-learn is a library"]:
            self.assertEqual(secretScan.scan(text), [], text)

    def testInvisibleCharacters(self):
        for mark in ("\u200b", "\u200d", "\u2060", "\ufeff"):
            text = FAKE_GH[:4] + mark + FAKE_GH[4:]
            self.assertIn("GitHub token", secretScan.scan(text), repr(mark))

    def testGolden(self):
        cases = list(goldenCases())
        self.assertGreater(len(cases), 40)
        for kind, text in cases:
            found = secretScan.scan(text)
            if kind and kind[0] in "?!":
                continue  # a known limit: only counted (testGoldenNumbers)
            if kind == "*":
                self.assertTrue(found, f"missed: {text}")
            elif kind is None:
                self.assertEqual(found, [], f"false positive: {text}")
            else:
                self.assertIn(kind, found, f"missed: {text}")

    def testGoldenNumbers(self):
        """The whole list, known limits too: at least 90 % of the secrets found, at most 3 % false alarms."""
        cases = [(kind, secretScan.scan(text)) for kind, text in goldenCases()]
        secrets = [found for kind, found in cases if kind and not kind.startswith("!")]
        harmless = [found for kind, found in cases if not kind or kind.startswith("!")]
        self.assertGreaterEqual(len(secrets), 180)
        self.assertGreaterEqual(len(harmless), 220)
        self.assertGreaterEqual(sum(map(bool, secrets)) / len(secrets), 0.95)
        self.assertLessEqual(sum(map(bool, harmless)) / len(harmless), 0.01)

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
        self.assertEqual(settings["hooks"]["PreToolUse"][0]["matcher"], "Write|Edit|MultiEdit|NotebookEdit|Bash|PowerShell")

    @unittest.skipUnless(os.name == "nt", "Windows short names")
    def testShortNameOfTheBrain(self):
        import ctypes
        folder = Path(self.tmp.name) / "a long folder name"
        folder.mkdir()
        buf = ctypes.create_unicode_buffer(500)
        ctypes.windll.kernel32.GetShortPathNameW(str(folder), buf, 500)
        if "~" not in buf.value:
            self.skipTest("this drive makes no short names")
        for at in (buf.value, buf.value.replace("\\", "/"), "/" + buf.value.replace("\\", "/").replace(":", "", 1)):
            data = {"tool_name": "Bash", "cwd": "C:/", "tool_input": {"command": f"echo {FAKE_GH} >> '{at}/k.md'"}}
            self.assertIsNotNone(secretScan.hook(data, folder.resolve()), at)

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

    @unittest.skipUnless(os.name == "nt", "Windows only: Git Bash path forms")
    def testShellWriteTargets(self):  # review 6 risks 7, 8, nits 9, 10: decided by the write target, not by words
        brain, other = str(self.brain), str(Path(self.tmp.name) / "app")
        bash = "/" + brain[0].lower() + brain[2:].replace("\\", "/")  # C:\x\brain as Git Bash /c/x/brain
        def shell(command, cwd=brain, tool="Bash"):
            return secretScan.hook({"tool_name": tool, "cwd": cwd, "tool_input": {"command": command}},
                                   self.brain.resolve())
        token = "a1B2c3D4e5f6G7h8"
        quiet = [f"curl -s -H 'Authorization: token {FAKE_GH}' https://api.github.com/user 2>&1",
                 f"gh auth status 2>&1; echo {FAKE_GH} | gh auth login --with-token",
                 f'git commit -m "move api_key={token} to env and copy, write it"',
                 f"curl -H 'X: {FAKE_GH}' https://x.io > /dev/null 2>&1",
                 f"curl -H 'X: {FAKE_GH}' https://x.io | tee -a private/log.md",
                 f"cp {brain}/inbox/a.md {other}/b.md; echo {FAKE_GH}"]
        for command in quiet:
            self.assertIsNone(shell(command), command)
        loud = [f"echo '{FAKE_GH}' > notes/a.md; ls private/",  # a private/ mention elsewhere exempts nothing
                f"echo {FAKE_GH} | tee knowledge/k.md",
                f"echo {FAKE_GH} >> {bash}/knowledge/k.md",
                f"python - <<'EOF'\nwith open('k.md', 'w') as f:\n    print('{FAKE_GH}', file=f)\nEOF",
                f"python - <<'EOF'\nimport pathlib\npathlib.Path('k.md').write_text('{FAKE_GH}')\nEOF"]
        for command in loud:
            self.assertIsNotNone(shell(command), command)
        self.assertIsNotNone(shell(f"echo {FAKE_GH} > {bash}/knowledge/k.md", cwd=other))  # Git Bash path
        self.assertIsNotNone(shell(f"python -c \"open(r'{brain}/knowledge/k.md','w').write('{FAKE_GH}')\"", cwd=other))
        self.assertIsNone(shell(f"echo {FAKE_GH} > {brain}Backup/k.md", cwd=other))  # a sibling folder is no brain
        self.assertIsNone(shell(f"echo {FAKE_GH} > {brain}/private/k.md", cwd=other))
        self.assertIsNone(shell(f"python - <<'EOF'\nopen(p, 'w').write('{FAKE_GH}')  # {brain}/private/k.md\nEOF",
                                cwd=other))

    def testMoreWaysToWriteAndChangedFolder(self):
        s, brain = "'password: Hunter2024!'", self.brain.resolve()
        for command in (f"echo {s} &> notes/x.md", f"echo {s} &>> notes/x.md", f"echo {s} >| notes/x.md", f"tee notes/x.md <<< {s}",
                        f"PYTHONUTF8=1 python .brain/brain.py capture {s}", f"env A=1 brain capture {s}", f"brain.exe capture {s}",
                        f"ac notes/x.md {s}", f"cd notes && echo {s} > x.md", f"cd private && cd .. && echo {s} > x.md",
                        f"New-Item -Path notes/x.md -Value {s}", f"ni notes/x.md -Value {s}", f"New-Item -Value {s} -Path notes/x.md",
                        f"Set-Content -Value {s} -Encoding utf8 notes/x.md", f"{s} | Out-File -Append -Encoding utf8 notes/x.md",
                        f"New-Item notes -Name x.md -Value {s}", f"[IO.File]::AppendAllText('notes/x.md', {s})",
                        f"Set-Content -Value {s} -Path notes/private.md", f"{s} | Tee-Object -FilePath notes/x.md",
                        f"(cd private && ls); echo {s} > notes/x.md", f"cd $X; echo {s} > notes/x.md",
                        f"cd private && python -c \"open(p, 'w').write({s})\" && cd ../notes && echo {s} > x.md"):
            self.assertTrue(secretScan.writesIntoBrain(command, str(brain), brain), command)
        for command in (f"cd private && echo {s} > nas.md", f"cd private\necho {s} >> nas.md",
                        f"New-Item -Path private/nas.md -Value {s}", f"New-Item -ItemType File -Path private/nas.md -Value {s}",
                        f"{s} | Out-File -Encoding utf8 private/nas.md", f"Set-Content -Encoding utf8 -Path private/nas.md -Value {s}",
                        f"Set-Content -Value {s} -LiteralPath 'private/nas.md' -Force", f"New-Item -ItemType File private/nas.md -Value {s}",
                        f"New-Item -Path private -Name nas.md -Value {s}",
                        f"New-Item -ItemType Directory -Force private | Out-Null; Set-Content private/wifi.md {s}",
                        f"New-Item -Type Directory notes/new; Set-Content private/wifi.md {s}", f"Add-Content -Path:private/nas.md {s}", f"cd '{brain.parent}'; echo {s} > nas.md",
                        f"cd private && python -c \"open(p, 'w').write({s})\""):
            self.assertFalse(secretScan.writesIntoBrain(command, str(brain), brain), command)
        self.assertTrue(secretScan.writesIntoBrain(f"cd '{brain}' && echo {s} > notes/x.md", str(brain.parent), brain))

    def testWaysAroundTheCheck(self):
        """brain's own write commands, in-place edits, node, notebooks and odd spellings of a path are checked too."""
        brain, other = self.brain.resolve().as_posix(), Path(self.tmp.name).resolve() / "app"
        other.mkdir()

        def check(tool, toolInput, cwd=brain):
            return secretScan.hook({"tool_name": tool, "cwd": str(cwd), "tool_input": toolInput}, self.brain.resolve())

        for command, cwd in [(f'python .brain/brain.py capture "{FAKE_GH}"', brain), (f'brain capture "{FAKE_GH}"', other),
                             (f'python .brain/brain.py task add "rotate {FAKE_GH}"', brain),
                             (f"sed -i 's/x/{FAKE_GH}/' inbox/a.md", brain), (f"sed -i 's/a/b/; s|x|{FAKE_GH}|' inbox/a.md", brain),
                             (f"perl -pi -e 's/x/{FAKE_GH}/' inbox/a.md", brain),
                             (f"sed -i.bak -e 's/x/{FAKE_GH}/' {brain}/inbox/a.md", other),
                             (f"node -e \"require('fs').writeFileSync('inbox/a.md','{FAKE_GH}')\"", brain),
                             (f"node -e \"require('fs').appendFileSync('{brain}/inbox/a.md','{FAKE_GH}')\"", other),
                             (f"echo {FAKE_GH} > {brain}/private/../inbox/a.md", other)]:
            self.assertIsNotNone(check("Bash", {"command": command}, cwd), command)
        for command, cwd in [(f"echo {FAKE_GH} | clip", brain), (f"sed 's/x/{FAKE_GH}/' inbox/a.md", brain),
                             (f"sed -i 's/x/{FAKE_GH}/' {other.as_posix()}/a.md", brain),
                             (f'brain capture --brain {other.as_posix()} "{FAKE_GH}"', other),
                             (f'echo "run brain capture {FAKE_GH}"', brain)]:
            self.assertIsNone(check("Bash", {"command": command}, cwd), command)
        self.assertIsNotNone(check("NotebookEdit", {"notebook_path": f"{brain}/inbox/a.ipynb", "new_source": FAKE_GH}))

    def testScanIsLinear(self):  # review 6 bug 11: quadratic regexes stalled the hook on long runs
        import base64
        import time
        cases = ["-" * 400_000, "." * 400_000, "a." * 200_000, "token=" * 70_000, "eyJ-" * 100_000, "sk-" * 130_000,
                 "x://a:" * 70_000, "token_a" * 60_000, "bearer " * 60_000,
                 "password " * 40_000, "şifre: " * 50_000, "password for " * 30_000, "password is " * 30_000,
                 "curl -u " * 40_000, "mysql -p" * 40_000, "api_key" * 50_000, "a_pass" * 60_000, "sig=?" * 70_000,
                 "| password " * 40_000, "**password" * 40_000, "|-" * 200_000, "password (" * 40_000, "password|\n|-|\n|x|\n" * 20_000,
                 "data:image/png;base64," + base64.urlsafe_b64encode(bytes(range(256)) * 1200).decode()]
        for text in cases:
            best = 9.0
            for _ in range(3):  # CPU time, best of 3: a busy machine must not fail it, a quadratic regex still does
                start = time.process_time()
                secretScan.scan(text)
                best = min(best, time.process_time() - start)
                if best < 5:
                    break
            self.assertLess(best, 5, text[:12])
        self.assertEqual(secretScan.scan("x" * 5000 + f" {FAKE_GH} " + "y" * 5000), ["GitHub token"])
        cut = secretScan.CHUNK - 10  # a token across the first piece's end is still found whole in the next one
        self.assertEqual(secretScan.scan(" " * cut + FAKE_GH + " " * secretScan.CHUNK), ["GitHub token"])

    def testLongCommandsAreQuick(self):
        brain = self.brain.resolve()
        for command in ("cd a;echo x >b;" * 5000, "(cd a;>b;" * 5000, "(" * 100_000 + "cd a", "cd " * 60_000, "A=1 " * 50_000, "tee " * 50_000,
                        "Set-Content " * 30_000, "ac -Path 'x" * 30_000):
            start = time.process_time()
            secretScan.writesIntoBrain(command, str(brain.parent), brain)
            self.assertLess(time.process_time() - start, 6, command[:12])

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
        card = next((self.brain / "inbox").glob("capture-*.md"))
        self.assertIn("# Text with possible secret", card.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
