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

    def install(self, shell, target, before="", cwd=None):
        """As the user runs it: the script's text goes through a pipe. BRAIN_NO_PATH: the real PATH stays as it is."""
        env = self.env = {**os.environ, "LOCALAPPDATA": DATA.name, "BRAIN_RELEASE_API": f"{self.url}/latest", "BRAIN_NO_PATH": "1",
               "BRAIN_DIR": str(target), "TEMP": str(self.temp), "TMP": str(self.temp), "TMPDIR": str(self.temp)}
        if shell == "sh":
            cmd, text = ["sh"], (ROOT / "install.sh").read_text(encoding="utf-8")
        else:
            env.pop("PSModulePath", None)  # pwsh's own would hide Windows PowerShell's modules
            cmd, text = [shell, "-NoProfile", "-Command", f"{before}Get-Content -Raw '{ROOT / 'install.ps1'}' | ForEach-Object {{ try {{ iex $_ }} catch {{ \"error: $_\" }} }}; 'still open'"], None
        return subprocess.run(cmd, input=text, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=cwd)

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

    def testRunsNothingFromTheCurrentFolder(self):
        """Started in Downloads: a json.py somebody left there is not run."""
        downloads = self.root / "downloads"
        downloads.mkdir()
        for name in ("json", "zipfile", "os", "urllib", "shutil"):
            (downloads / f"{name}.py").write_text(f"open({str(self.root / 'ran')!r}, 'a').write('{name} ')\n", encoding="utf-8")
        for shell in SHELLS:
            with self.subTest(shell):
                r = self.install(shell, self.root / f"from downloads {shell}", cwd=downloads)
                self.assertFalse((self.root / "ran").exists())
                self.assertTrue((self.root / f"from downloads {shell}" / ".brain" / "brain.py").is_file(), r.stdout + r.stderr)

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

    def testAsksForTheFolder(self):
        """A full folder is asked again; the second answer is taken."""
        full = self.root / "asked full"
        full.mkdir()
        (full / "mine.txt").write_text("x", encoding="utf-8")
        for shell in SHELLS:
            with self.subTest(shell):
                target = self.root / f"asked {shell}"
                if shell == "sh":
                    out = self.inTerminal([str(full), str(target)])
                else:  # a function wins over the command of the same name
                    answers = f"$global:answers = [Collections.Queue]@('{full}', '\"{target}\"'); function Read-Host($text) {{ Write-Output $answers.Dequeue(); [Console]::WriteLine($text) }}; "
                    r = self.install(shell, "", answers)
                    out = r.stdout + r.stderr
                self.assertIn("is not empty, choose", out)
                home = Path.home()
                self.assertIn(f"[{home / 'brain' if shell == 'sh' else Path(home.drive + os.sep) / home.name / 'brain'}]", out)
                self.assertTrue((target / ".brain" / "brain.py").is_file(), out)
                self.assertEqual([p.name for p in full.iterdir()], ["mine.txt"])

    def inTerminal(self, answers):
        """curl | sh in a terminal of its own: the script through a pipe, the answers typed."""
        import pty  # noqa: PLC0415
        self.install("sh", self.root / "asked full")  # only for self.env
        env = {**self.env, "BRAIN_DIR": ""}
        pid, terminal = pty.fork()
        if pid == 0:
            os.execvpe("sh", ["sh", "-c", f"cat '{ROOT / 'install.sh'}' | sh"], env)
        os.write(terminal, "".join(a + "\n" for a in answers).encode())
        out = b""
        try:
            while part := os.read(terminal, 4096):
                out += part
        except OSError:  # Linux: the other end is closed
            pass
        os.waitpid(pid, 0)
        os.close(terminal)
        return out.decode("utf-8", "replace")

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
