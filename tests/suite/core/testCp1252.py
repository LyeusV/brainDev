"""6.1 a cp1252 console (no UTF-8 mode) must not crash hooks or CLI on Turkish text and the middle dot."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from tests.helpers import BRAIN, run


class TestCp1252(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.brain = Path(cls.tmp.name) / "brain"
        cls.data = Path(cls.tmp.name) / "data"
        run("init", str(cls.brain), data=str(cls.data))
        m = cls.brain / "memory"
        (m / "profile.md").write_text("# Profile\n- Türkçe: ğüşiöçİ ı Ğ\n- name: Lye\n- dev\n- likes order\n", encoding="utf-8")
        (cls.brain / "lastSessions" / "session-2026-12-12-1000-claude-abcd1234.md").write_text(
            "## 2026-12-12 10:00 · yazılım · abcd1234\n- zzKart ğüşiöç\n**Open:** yarın\n", encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def env(self, **extra):
        env = {**os.environ, "LOCALAPPDATA": str(self.data), "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0", **extra}
        env.pop("BRAIN_SKIP", None)
        return env

    def testHooks(self):
        hook = self.brain / ".brain" / "hooks"
        for name, args in (("sessionStart.py", []), ("sessionStart.py", ["--agent", "codex"]),
                           ("stop.py", []), ("userPrompt.py", [])):
            r = subprocess.run([sys.executable, "-I", str(hook / name), *args], cwd=self.brain, capture_output=True,
                               env=self.env(), input='{"session_id": "abcd1234", "prompt": "hayır, yanlış"}'.encode("utf-8"))
            self.assertEqual(r.returncode, 0, (name, r.stderr[-300:]))
            self.assertNotIn(b"Traceback", r.stderr, name)
        r = subprocess.run([sys.executable, "-I", str(hook / "sessionStart.py")], cwd=self.brain, capture_output=True,
                           env=self.env(), input=b"{}")
        self.assertIn("zzKart ğüşiöç".encode("utf-8"), r.stdout)  # the card, still real UTF-8, not replaced

    def testCli(self):
        for args in (["doctor", "--all"], ["doctor", "--tokenReport"], ["cards", "--preview"], ["links"], ["restore"],
                     ["task", "add", "Şişli ğüı → toplantı"], ["task", "list"], ["search", "zzKart"], ["search", "yazılım"], ["title", "Işık ğ → beyni"]):
            r = subprocess.run([sys.executable, str(BRAIN), *args, *(["--brain", str(self.brain)] if args[0] != "links" else [])],
                               capture_output=True, env=self.env())
            self.assertNotIn(b"Traceback", r.stderr, (args, r.stderr[-300:]))
            self.assertNotIn(b"UnicodeEncodeError", r.stderr, args)
            self.assertIn(r.returncode, (0, 1), args)
            if args[:2] == ["task", "list"] or args[0] == "title":
                self.assertEqual(r.returncode, 0, (args, r.stderr))
                self.assertIn("ğ".encode(), r.stdout, args)  # the real letter, not a ?


if __name__ == "__main__":
    unittest.main()
