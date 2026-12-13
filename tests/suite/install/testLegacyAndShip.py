"""Legacy hook shims, what deploy ships, trial hook checks, doctor fix of old hook paths."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import RUNTIME, run

from clients import link as linkTool  # noqa: E402
from install import deploy  # noqa: E402


class TestLegacyAndShip(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.brain = self.root / "brain"
        self.data = str(self.root / "data")
        run("init", str(self.brain), data=self.data)

    def tearDown(self):
        self.tmp.cleanup()

    def testLegacyShimsRunAndAreDeployed(self):
        for old in ("context.py", "cardReminder.py", "secretScan.py"):
            self.assertTrue((self.brain / ".brain" / old).is_file(), old)
            r = subprocess.run([sys.executable, str(self.brain / ".brain" / old)], input="{}", cwd=self.brain,
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run([sys.executable, str(self.brain / ".brain" / "context.py")], cwd=self.brain, input="",
                           capture_output=True, text=True, encoding="utf-8")
        self.assertIn("# brain context", r.stdout)

    def testDeployShipsOnlyPyAndCmd(self):
        src = self.root / "runtimeCopy"
        (src / "sub" / "__pycache__").mkdir(parents=True)
        for rel in ("a.py", "run.cmd", "notes.txt", ".env", "sub/b.py", "sub/b.py.bak", "sub/__pycache__/b.pyc"):
            (src / rel).write_text("x")
        with mock.patch.object(deploy, "SOURCE", src):
            files = {k for k, v in deploy.wanted(self.brain).items() if v is not None and k.startswith(".brain/")}
        self.assertEqual(files, {".brain/a.py", ".brain/run.cmd", ".brain/sub/b.py"})

    def testSweepRemovesOrphanPycache(self):
        orphan = self.brain / ".brain" / "gone" / "__pycache__"
        orphan.mkdir(parents=True)
        (orphan / "x.cpython-312.pyc").write_bytes(b"")
        (self.brain / "AGENTS.md").write_text("old")
        self.assertEqual(run("deploy", str(self.brain), data=self.data).returncode, 0)
        self.assertFalse((self.brain / ".brain" / "gone").exists())

    def testTrialRunsAllHooks(self):
        r = run("deploy", str(self.brain), "--trial", data=self.data)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("trial ok", r.stdout)
        calls = []
        real = subprocess.run
        with mock.patch.object(deploy.subprocess, "run", side_effect=lambda c, **k: calls.append(c) or real(c, **k)):
            with tempfile.TemporaryDirectory() as t:
                deploy.trial(self.brain, Path(t) / "trialCopy", False)
        names = {Path(c[-1]).name for c in calls if len(c) > 1 and "hooks" in c[-1]}
        self.assertTrue(all("-I" in c for c in calls if "hooks" in c[-1]))
        self.assertEqual(names, {"sessionStart.py", "stop.py", "preToolUse.py", "userPrompt.py"})

    def linkOld(self, project):
        project.mkdir()
        cmd = f'python "{(self.brain / ".brain").as_posix()}/secretScan.py"'
        (project / ".claude").mkdir()
        (project / ".claude" / "settings.local.json").write_text(json.dumps(
            {"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": cmd}]}]}}))

    def testStaleLegacyShimAndRewrite(self):
        project = self.root / "proj"
        self.linkOld(project)
        self.assertEqual(linkTool.staleHooks(project, self.brain), ["secretScan.py"])
        self.assertEqual(linkTool.staleFound(project, self.brain), [("claude", "secretScan.py")])
        self.assertEqual(linkTool.rewriteHooks(project, self.brain, "proj", ["claude"]), ["claude"])
        self.assertEqual(linkTool.staleHooks(project, self.brain), [])

    def testRewriteSkipsTrackedFile(self):
        project = self.root / "proj"
        self.linkOld(project)
        with mock.patch.object(linkTool, "gitTracked", return_value=True):
            self.assertEqual(linkTool.rewriteHooks(project, self.brain, "proj", ["claude"]), [])


if __name__ == "__main__":
    unittest.main()
