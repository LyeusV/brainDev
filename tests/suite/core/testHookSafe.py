"""core/hookSafe.py: hooks never break the turn (fuzz), the secret block still blocks, BRAIN_SKIP,
UTF-8 output, hookError.json, doctor line, `python -I` in every hook command."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock
from tests.helpers import ROOT, run

from clients import agents, link as linkTool  # noqa: E402
from core import hookSafe  # noqa: E402
from doctor import doctor  # noqa: E402

HOOKS = ["sessionStart.py", "stop.py", "preToolUse.py", "userPrompt.py"]


class TestHookProcess(unittest.TestCase):
    """Real hook entry points of a fresh brain, run like the clients run them (python -I)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.brain = Path(cls.tmp.name) / "brain"
        cls.data = Path(cls.tmp.name) / "data"
        run("init", str(cls.brain), data=str(cls.data))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def hook(self, name, stdin=b"", *args, **env):
        full = {**os.environ, "LOCALAPPDATA": str(self.data), **env}
        for key in ("BRAIN_SKIP", "BRAIN_HOOK_RAISE"):
            if key not in env:
                full.pop(key, None)
        return subprocess.run([sys.executable, "-I", str(self.brain / ".brain" / "hooks" / name), *args],
                              cwd=self.brain, input=stdin, capture_output=True, env=full, timeout=60)

    def errors(self):
        file = self.data / "brain" / "hookError.json"
        return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else []

    def testFuzzNeverBreaks(self):
        inputs = [b"", b"{", b"garbage \xff\xfe", b"[]", b"null", b'{"transcript_path": 5, "tool_input": 7}',
                  b'{"tool_name": "Write", "tool_input": {"file_path": 5}}', b"x" * (5 * 1024 * 1024)]
        for name in HOOKS:
            for agentArgs in ([], ["--agent", "codex"], ["--agent", "antigravity"]):
                if name == "preToolUse.py" and agentArgs:
                    continue
                for stdin in inputs:
                    r = self.hook(name, stdin, *agentArgs)
                    self.assertEqual(r.returncode, 0, f"{name} {agentArgs} {stdin[:30]!r}: {r.stderr[-300:]!r}")
                    if agentArgs == ["--agent", "antigravity"] and name == "stop.py":
                        self.assertIn(r.stdout.strip(), (b"", b"{}"))

    def testModulesThemselvesSurviveFuzz(self):  # 4.2: not only hidden by hookSafe (BRAIN_HOOK_RAISE shows crashes)
        inputs = [b"[]", b"null", b"5", b'"text"', b'{"transcript_path": 5, "tool_input": 7}',
                  b'{"session_id": ["a"], "conversationId": {"x": 1}, "stop_hook_active": "yes"}',
                  b'{"session_id": "' + b"a" * 5000 + b'"}', b'{"tool_name": "Write", "tool_input": [1]}',
                  b'{"tool_name": "MultiEdit", "tool_input": {"file_path": "a.md", "edits": 5}, "cwd": 5}',
                  b"[" * 100000]
        for name in HOOKS:
            for agentArgs in ([], ["--agent", "codex"], ["--agent", "antigravity"]):
                if name == "preToolUse.py" and agentArgs:
                    continue
                for stdin in inputs:
                    r = self.hook(name, stdin, *agentArgs, BRAIN_HOOK_RAISE="1")
                    self.assertEqual(r.returncode, 0, f"{name} {agentArgs} {stdin[:30]!r}: {r.stderr[-300:]!r}")

    def testCrashIsRecordedWithoutText(self):
        before = len(self.errors())
        copy = Path(self.tmp.name) / "crashing"
        shutil.copytree(self.brain / ".brain", copy / ".brain")
        (copy / ".brain" / "memory" / "cardReminder.py").write_text(
            "def main():\n    raise TypeError('secret note text')\n", encoding="utf-8")
        full = {**os.environ, "LOCALAPPDATA": str(self.data)}
        for key in ("BRAIN_SKIP", "BRAIN_HOOK_RAISE"):
            full.pop(key, None)
        r = subprocess.run([sys.executable, "-I", str(copy / ".brain" / "hooks" / "stop.py")], input=b"{}",
                           capture_output=True, env=full, timeout=60)  # a real crash inside the hook module
        self.assertEqual((r.returncode, r.stdout), (0, b""))
        entries = self.errors()
        self.assertEqual(len(entries), before + 1)
        self.assertEqual(set(entries[-1]), {"time", "hook", "error", "brain"})
        self.assertEqual(entries[-1]["brain"], hookSafe.brainId(copy))  # a hash, not the path
        self.assertNotIn("secret note text", json.dumps(entries))
        self.assertEqual(entries[-1]["hook"], "stop")
        self.assertEqual(entries[-1]["error"], "TypeError")
        datetime.strptime(entries[-1]["time"], "%Y-%m-%d %H:%M")
        r = subprocess.run([sys.executable, "-I", str(copy / ".brain" / "hooks" / "stop.py"), "--agent", "antigravity"],
                           input=b"[]", capture_output=True, env=full, timeout=60)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, b"{}"))  # crash: Antigravity still gets valid JSON

    def testSecretStillBlocks(self):
        secret = json.dumps({"tool_name": "Write", "tool_input": {
            "file_path": str(self.brain / "inbox" / "a.md"), "content": "key AKIAABCDEFGHIJKLMNOP"}}).encode()
        r = self.hook("preToolUse.py", secret)
        self.assertEqual(r.returncode, 2)
        self.assertIn(b"AWS key", r.stderr)
        r = self.hook("preToolUse.py", secret, BRAIN_SKIP="1")  # the secret block ignores BRAIN_SKIP
        self.assertEqual(r.returncode, 2)

    def testSkipDoesNothing(self):
        for name in HOOKS:
            r = self.hook(name, b"{}", BRAIN_SKIP="1")
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""), name)
        r = self.hook("sessionStart.py", b"{}", BRAIN_SKIP="0")  # 0 means off
        self.assertIn(b"# brain context", r.stdout)
        for name in ("sessionStart.py", "stop.py"):  # Antigravity: `{}` on every "nothing to say" path
            r = self.hook(name, b"{}", "--agent", "antigravity", BRAIN_SKIP="1")
            self.assertEqual((r.returncode, r.stdout.strip()), (0, b"{}"), name)
        r = self.hook("stop.py", b'{"conversationId": "none"}', "--agent", "antigravity")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, b"{}"))

    def testBrokenCoreFailsOpen(self):
        hooks = self.brain / ".brain" / "hooks"
        copy = Path(self.tmp.name) / "broken" / ".brain"
        (copy / "core").mkdir(parents=True)
        (copy / "hooks").mkdir()
        (copy / "core" / "__init__.py").write_text("")
        (copy / "core" / "hookSafe.py").write_text("def broken(:\n")  # half-deployed file
        for name in HOOKS:
            (copy / "hooks" / name).write_bytes((hooks / name).read_bytes())
            for agentArgs in ([], ["--agent", "antigravity"]):
                r = subprocess.run([sys.executable, "-I", str(copy / "hooks" / name), *agentArgs],
                                   input=b"{}", capture_output=True, timeout=60)
                self.assertEqual(r.returncode, 0, f"{name}: {r.stderr[-300:]!r}")
                self.assertEqual(r.stdout, b"{}" if agentArgs else b"", name)

    def testUtf8Output(self):
        profile = self.brain / "memory" / "profile.md"
        old = profile.read_bytes()
        try:
            profile.write_text("# Profile\n- adı Şükrü çalışır\n", encoding="utf-8")
            r = self.hook("sessionStart.py", b"", PYTHONIOENCODING="cp1252")  # ignored under -I anyway
            self.assertIn("Şükrü", r.stdout.decode("utf-8"))
        finally:
            profile.write_bytes(old)


class TestHookSafeInProcess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(hookSafe, "HOOK_ERRORS", Path(self.tmp.name) / "hookError.json")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ)  # restored after the test
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("BRAIN_SKIP", None)
        os.environ.pop("BRAIN_HOOK_RAISE", None)

    def fake(self, main):
        name = "fakeHookModule"
        sys.modules[name] = types.SimpleNamespace(main=main)
        self.addCleanup(sys.modules.pop, name, None)
        return name

    def code(self, module, block=False, argv=("hook.py",)):
        with mock.patch.object(sys, "argv", list(argv)), mock.patch.object(sys, "stdout") as out:
            out.reconfigure = lambda **k: None
            with self.assertRaises(SystemExit) as e:
                hookSafe.run("test", module, block)
        return e.exception.code, "".join(c.args[0] for c in out.write.call_args_list)

    def testDeliberateBlockOnlyWhenAllowed(self):
        mod = self.fake(lambda: sys.exit(2))
        self.assertEqual(self.code(mod, block=True)[0], 2)
        self.assertEqual(self.code(mod, block=False)[0], 0)  # argparse-style exit 2 elsewhere fails open

    def testCrashFailsOpen(self):
        mod = self.fake(lambda: 1 / 0)
        self.assertEqual(self.code(mod), (0, ""))
        self.assertEqual(self.code(mod, argv=("hook.py", "--agent", "antigravity")), (0, "{}"))
        self.assertEqual(self.code("noSuchModuleAnywhere"), (0, ""))
        self.assertEqual([e["error"] for e in hookSafe.errors()],
                         ["ZeroDivisionError", "ZeroDivisionError", "ModuleNotFoundError"])

    def testKeepsLastErrors(self):
        for _ in range(hookSafe.KEEP_ERRORS + 5):
            hookSafe.record("stop", ValueError("secret note text"))
        entries = hookSafe.errors()
        self.assertEqual(len(entries), hookSafe.KEEP_ERRORS)
        self.assertNotIn("secret note text", hookSafe.HOOK_ERRORS.read_text(encoding="utf-8"))

    def testRaiseModeForTrial(self):
        mod = self.fake(lambda: 1 / 0)
        os.environ["BRAIN_HOOK_RAISE"] = "1"
        with self.assertRaises(ZeroDivisionError):
            hookSafe.run("test", mod)

    def testDoctorReportsRecentErrors(self):
        brain = Path(self.tmp.name) / "brain"
        (brain / "memory").mkdir(parents=True)
        today = date.today()
        old = f"{today - timedelta(days=doctor.HOOK_ERROR_DAYS + 3):%Y-%m-%d} 10:00"
        hookSafe.HOOK_ERRORS.write_text(json.dumps([{"time": old, "hook": "stop", "error": "KeyError"}]))
        self.assertFalse([m for _, m in doctor.check(brain) if "hook errors" in m])
        with mock.patch.object(hookSafe.paths, "ROOT", Path(self.tmp.name) / "otherBrain"):
            hookSafe.record("stop", KeyError())  # another brain (a test brain) on this machine
        self.assertFalse([m for _, m in doctor.check(brain) if "hook errors" in m])
        with mock.patch.object(hookSafe.paths, "ROOT", brain):
            hookSafe.record("sessionStart", TypeError())
        lines = [(lv, m) for lv, m in doctor.check(brain) if "hook errors" in m]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0][0], "warn")
        self.assertIn("1 hook errors", lines[0][1])
        self.assertIn("sessionStart: TypeError", lines[0][1])


class TestIsolatedCommands(unittest.TestCase):
    def testEveryHookCommandUsesDashI(self):
        brain = Path("C:/b/brain")
        commands = [h["command"] for groups in json.loads(
            (ROOT / "adapters" / "claude" / "settings.json").read_text(encoding="utf-8"))["hooks"].values()
            for g in groups for h in g["hooks"]]
        commands += list(linkTool.hookCommands(brain, "proj").values())
        files = agents.brainFiles(brain)
        for groups in json.loads(files[".codex/hooks.json"])["hooks"].values():
            commands += [h["command"] for g in groups for h in g["hooks"]]
        for handlers in json.loads(files[".agents/hooks.json"])["brain"].values():
            commands += [h["command"] for h in handlers]
        self.assertEqual(len(commands), 13)  # Claude 4 + link 4 + Codex 3 (UserPromptSubmit) + Antigravity 2
        for c in commands:
            self.assertTrue(c.startswith("python -I "), c)


if __name__ == "__main__":
    unittest.main()
