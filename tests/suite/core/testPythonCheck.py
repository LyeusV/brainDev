"""core/pythonCheck.py: the python that hook files start must exist, run and be new enough."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import BRAIN, run

import host  # noqa: E402
from core import pythonCheck  # noqa: E402
from doctor import doctor  # noqa: E402


class TestPythonCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        pythonCheck.problem.cache_clear()

    def tearDown(self):
        pythonCheck.problem.cache_clear()
        self.tmp.cleanup()

    def fake(self, output: str, code: int = 0) -> dict:
        """Only a python that prints output is on the PATH."""
        if sys.platform == "win32":
            (self.bin / f"{host.PYTHON}.cmd").write_text(f"@echo {output}\n@exit /b {code}\n")
        else:
            file = self.bin / host.PYTHON
            file.write_text(f"#!/bin/sh\necho '{output}'\nexit {code}\n")
            file.chmod(0o755)
        return {"PATH": str(self.bin)}

    def testRealOneIsFine(self):
        self.assertEqual(pythonCheck.problem(host.PYTHON), "")
        self.assertEqual(pythonCheck.warning(), "")

    def testMissing(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            self.assertIn("not found", pythonCheck.problem(host.PYTHON))

    def testPlaceholder(self):
        with mock.patch.dict(os.environ, self.fake("Python was not found; run without arguments to install", 49)):
            self.assertIn("does not run Python", pythonCheck.problem(host.PYTHON))

    def testTooOld(self):
        with mock.patch.dict(os.environ, self.fake("3 9")):
            self.assertIn("is Python 3.9", pythonCheck.problem(host.PYTHON))

    def testOtherProgramIsNeverRun(self):
        with mock.patch("subprocess.run") as ran:
            self.assertEqual(pythonCheck.problem(sys.executable), "")
        ran.assert_not_called()

    def testInitSetupAndDoctorSayIt(self):
        brain = self.root / "brain"
        self.assertNotIn("warning", run("init", str(brain)).stdout)
        env = {**os.environ, **self.fake("no", 1)}
        for args in (["init", str(self.root / "second")], ["setup", "--brain", str(brain)]):
            r = subprocess.run([sys.executable, str(BRAIN), *args], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("the AI remembers nothing by itself", r.stdout, args)
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            self.assertEqual([e for e, _ in doctor.hookProblems(brain, brain)["python"]], [host.PYTHON])


if __name__ == "__main__":
    unittest.main()
