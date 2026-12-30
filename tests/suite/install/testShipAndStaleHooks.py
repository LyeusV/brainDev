"""What deploy ships, trial hook checks, stale hook paths in linked folders and their rewrite."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import ready
from tests.helpers import RUNTIME, run

from clients import link as linkTool  # noqa: E402
from install import deploy  # noqa: E402


class TestShipAndStaleHooks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.brain = self.root / "brain"
        self.data = str(self.root / "data")
        ready.brain(self.brain)

    def tearDown(self):
        self.tmp.cleanup()

    def testRuntimeIsPackages(self):  # hooks run .brain/hooks/*.py; no loose scripts in .brain/
        for old in ("context.py", "cardReminder.py", "secretScan.py"):
            self.assertFalse((self.brain / ".brain" / old).exists(), old)
        for pkg in ("context", "core", "memory", "hooks"):
            self.assertTrue((self.brain / ".brain" / pkg / "__init__.py").is_file(), pkg)

    def testDeployShipsOnlyPyAndCmd(self):
        src = self.root / "runtimeCopy"
        (src / "sub" / "__pycache__").mkdir(parents=True)
        for rel in ("a.py", "run.cmd", "notes.txt", ".env", "sub/b.py", "sub/b.py.bak", "sub/__pycache__/b.pyc"):
            (src / rel).write_text("x")
        with mock.patch.object(deploy, "SOURCE", src):
            files = {k for k, v in deploy.wanted(self.brain).items() if v is not None and k.startswith(".brain/")}
        self.assertEqual(files, {".brain/a.py", ".brain/run.cmd", ".brain/sub/b.py", ".brain/README.md"})  # README: from brainDev root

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
        """A linked folder whose hook runs a brain script that no longer exists."""
        project.mkdir()
        cmd = f'python "{(self.brain / ".brain").as_posix()}/secretScan.py"'
        (project / ".claude").mkdir()
        (project / ".claude" / "settings.local.json").write_text(json.dumps(
            {"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": cmd}]}]}}))

    def testStaleHookPathAndRewrite(self):
        project = self.root / "proj"
        self.linkOld(project)
        self.assertEqual(linkTool.staleHooks(project, self.brain), ["secretScan.py"])
        self.assertEqual(linkTool.staleFound(project, self.brain), [("claude", "secretScan.py")])
        self.assertEqual(linkTool.rewriteHooks(project, self.brain, "proj", ["claude"]), ["claude"])
        self.assertEqual(linkTool.staleHooks(project, self.brain), [])

    def testUpdateBringsOldLinksUpToDate(self):  # K24: hooks written before 0.26.0 block the agent once the brain is gone
        project = self.root / "proj"
        project.mkdir()
        run("link", str(project), "--brain", str(self.brain), data=self.data)
        settings, before = project / ".claude" / "settings.local.json", {}
        for f in (settings, project / ".codex" / "hooks.json", project / ".agents" / "hooks.json"):
            before[f] = f.read_bytes()
            data = json.loads(before[f])
            for groups in data.get("hooks", data.get("brain")).values():
                for h in (h for g in groups for h in g.get("hooks", [g])):
                    script = linkTool.hookFile.script(h["command"])
                    for key in ("command", "commandWindows"):
                        if key in h:
                            h[key] = f'python -I "{script}" --agent x'
            f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        (self.brain / "AGENTS.md").write_text("old")
        r = run("deploy", str(self.brain), data=self.data)
        self.assertIn("proj: brain's hooks brought up to date (claude, codex, antigravity)", r.stdout)
        self.assertEqual({f: f.read_bytes().replace(b"\r\n", b"\n") for f in before}, before)

    def testRewriteSkipsTrackedFile(self):
        project = self.root / "proj"
        self.linkOld(project)
        with mock.patch.object(linkTool, "gitTracked", return_value=True):
            self.assertEqual(linkTool.rewriteHooks(project, self.brain, "proj", ["claude"]), [])


if __name__ == "__main__":
    unittest.main()
