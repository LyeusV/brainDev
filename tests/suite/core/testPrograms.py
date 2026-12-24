"""Programs that lie in the current folder (a cloned project's) are never started by brain in place of the real ones."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import helpers

from core import programs
from install import pathSetup

VAR = "NoDefaultCurrentDirectoryInExePath"


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class TestPlanted(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        shutil.copytree(helpers.ROOT / "template", self.root / "brain")
        shutil.copytree(helpers.RUNTIME, self.root / "brain" / ".brain", ignore=shutil.ignore_patterns("__pycache__", "static"))
        self.runtime = self.root / "brain" / ".brain"
        self.mark = self.root / "ran.txt"
        # a user's own terminal: this variable is not set there (Claude Code sets it for what it starts)
        self.env = {k: v for k, v in os.environ.items() if k.upper() != VAR.upper()}

    def plant(self, *names: str) -> None:
        """Programs that say they ran: real .exe files (a copy of cmd.exe would not) and .bat files."""
        for name in names:
            if name.endswith(".bat"):
                (self.project / name).write_text(f'@echo {name}>> "{self.mark}"\n')
                continue
            with mock.patch.object(pathSetup, "MAIN", f"open({str(self.mark)!r}, 'a').write({name!r})\n"):
                self.assertTrue(pathSetup.makeExe(self.project))
            (self.project / pathSetup.EXE).rename(self.project / name)
        self.mark.unlink(missing_ok=True)  # makeExe tries what it made

    def run_(self, *args, **kw) -> subprocess.CompletedProcess:
        return subprocess.run(*args, cwd=self.project, env=self.env, capture_output=True, text=True, stdin=subprocess.DEVNULL, **kw)

    def testPlantedProgramWouldRun(self):
        """Without the variable Windows does take it: the other tests test something."""
        self.plant("git.exe")
        code = f"import os, subprocess; os.environ.pop({VAR!r}, None); subprocess.run(['git', '--version'])"
        self.run_([sys.executable, "-I", "-c", code])
        self.assertTrue(self.mark.exists())

    def testBrainStartsNoProgramOfTheProject(self):
        self.plant("git.exe", "python.exe", "powershell.exe", "taskkill.exe", "schtasks.exe", "curl.exe", "rclone.exe", "python.bat")
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        for args in (["link"], ["doctor"], ["sync", "status"], ["unlink"]):
            r = self.run_([sys.executable, str(self.runtime / "brain.py"), *args])
            self.assertFalse(self.mark.exists(), (args, self.mark.exists() and self.mark.read_text(), r.stderr))
        for hook in ("sessionStart", "userPrompt", "stop", "sessionEnd", "preToolUse"):
            self.run_([sys.executable, "-I", str(self.runtime / "hooks" / f"{hook}.py")])
            self.assertFalse(self.mark.exists(), hook)

    def testBrainCmd(self):
        """Also: the exit code comes through, and the variable does not stay in the user's window."""
        self.plant("python.exe", "python.bat")
        (self.runtime / "brain.py").write_text("import os, sys\nprint(os.environ.get('%s'), sys.argv[1:])\nsys.exit(7)\n" % VAR)
        r = self.run_(f'cmd /d /v:on /c ""{self.runtime / "brain.cmd"}" "a b" c & echo !errorlevel! [%{VAR}%!{VAR}!]"')  # cmd shows the name of one that is not set
        self.assertEqual([x.strip() for x in r.stdout.splitlines()], ["1 ['a b', 'c']", f"7 [%{VAR}%!{VAR}!]"], r.stderr)
        self.assertFalse(self.mark.exists())

    def testBrainExe(self):
        self.assertTrue(pathSetup.makeExe(self.runtime))
        self.plant("python.exe", "python.bat")
        r = self.run_([str(self.runtime / pathSetup.EXE), "--help"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.mark.exists())

    def testWhichIgnoresTheCurrentFolder(self):
        self.plant("curl.exe", "rclone.exe")
        old = os.getcwd()
        os.chdir(self.project)
        self.addCleanup(os.chdir, old)
        system = f"{os.environ['SystemRoot']}\\System32"
        with mock.patch.dict(os.environ, {"PATH": f".;;{system}"}):
            self.assertEqual(os.path.normcase(programs.which("curl")), os.path.normcase(f"{system}\\curl.exe"))
            self.assertEqual(programs.which("curl"), programs.which("curl.EXE"))
            self.assertIsNone(programs.which("rclone"))


if __name__ == "__main__":
    unittest.main()
