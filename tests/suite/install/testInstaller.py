"""install.ps1 and install.sh: the one-line install, with a release served from this computer."""

import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from tests.helpers import DATA, ROOT

sys.path.insert(0, str(ROOT / "tools"))
SHELLS = [s for s in (("powershell", "pwsh") if sys.platform == "win32" else ("sh",)) if shutil.which(s)]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipUnless((ROOT / ".git").exists(), "no git history")
class TestInstaller(unittest.TestCase):
    def setUp(self):
        import release  # noqa: PLC0415
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.served, self.temp = self.root / "served", self.root / "temp"
        self.served.mkdir()
        self.temp.mkdir()
        file = release.pack("9.9.9", self.served)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(self.served)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.answer([{"name": file.name, "browser_download_url": f"{self.url}/{file.name}"}])

    def answer(self, assets):
        (self.served / "latest").write_text(json.dumps({"assets": assets}), encoding="utf-8")

    def install(self, shell, target):
        """As the user runs it: the script's text goes through a pipe. BRAIN_NO_PATH: the real PATH stays as it is."""
        env = {**os.environ, "LOCALAPPDATA": DATA.name, "BRAIN_RELEASE_API": f"{self.url}/latest", "BRAIN_NO_PATH": "1",
               "BRAIN_DIR": str(target), "TEMP": str(self.temp), "TMP": str(self.temp), "TMPDIR": str(self.temp)}
        if shell == "sh":
            cmd, text = ["sh"], (ROOT / "install.sh").read_text(encoding="utf-8")
        else:
            env.pop("PSModulePath", None)  # pwsh's own would hide Windows PowerShell's modules
            cmd, text = [shell, "-NoProfile", "-Command", f"Get-Content -Raw '{ROOT / 'install.ps1'}' | ForEach-Object {{ try {{ iex $_ }} catch {{ \"error: $_\" }} }}; 'still open'"], None
        return subprocess.run(cmd, input=text, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)

    def failed(self, shell, r):
        """An error is told, and in PowerShell the user's terminal stays open."""
        self.assertIn("error: ", r.stdout + r.stderr)
        self.assertNotEqual(r.returncode, 0) if shell == "sh" else self.assertIn("still open", r.stdout)

    def testInstallsAndLeavesNothing(self):
        self.assertTrue(SHELLS)
        for shell in SHELLS:
            with self.subTest(shell):
                target = self.root / f"my brain {shell}"
                r = self.install(shell, target)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertTrue((target / ".brain" / "brain.py").is_file(), r.stdout + r.stderr)
                self.assertTrue((target / "AGENTS.md").is_file())
                self.assertEqual(list(self.temp.iterdir()), [])

    def testFullFolderStaysAsItIs(self):
        for shell in SHELLS:
            with self.subTest(shell):
                target = self.root / f"full {shell}"
                target.mkdir()
                (target / "mine.txt").write_text("x", encoding="utf-8")
                r = self.install(shell, target)
                self.assertIn("is not empty", r.stdout + r.stderr)
                self.failed(shell, r)
                self.assertEqual([p.name for p in target.iterdir()], ["mine.txt"])
                self.assertEqual(list(self.temp.iterdir()), [])

    def testReleaseWithoutZip(self):
        self.answer([])
        for shell in SHELLS:
            with self.subTest(shell):
                r = self.install(shell, self.root / "none")
                self.failed(shell, r)
                self.assertFalse((self.root / "none").exists())
                self.assertEqual(list(self.temp.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
