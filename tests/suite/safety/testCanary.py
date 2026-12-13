"""6.1 canary: a unique marker in private/ and trash/ files never shows up in any output the agent sees."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from tests.helpers import ROOT, run

MARK = "zzCanaryQ7x9Kd2"


class TestCanary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.brain = Path(cls.tmp.name) / "brain"
        cls.data = Path(cls.tmp.name) / "data"
        run("init", str(cls.brain), data=str(cls.data))
        (cls.brain / "private").mkdir(exist_ok=True)
        (cls.brain / "private" / "secretNote.md").write_text(f"# {MARK}\n- {MARK}\n", encoding="utf-8")
        stamp = cls.brain / "trash" / "2026-12-01_1000" / "notes"
        stamp.mkdir(parents=True)
        (stamp / "old.md").write_text(f"# {MARK}\n", encoding="utf-8")
        (cls.brain / "trash" / f"{MARK}.md").write_text(MARK, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def hook(self, name, stdin=b"{}", *args):
        env = {**os.environ, "LOCALAPPDATA": str(self.data)}
        env.pop("BRAIN_SKIP", None)
        return subprocess.run([sys.executable, "-I", str(self.brain / ".brain" / "hooks" / name), *args],
                              cwd=self.brain, input=stdin, capture_output=True, env=env, timeout=60)

    def testSessionStartAllClients(self):
        for args in ([], ["--agent", "codex"], ["--agent", "antigravity"]):
            r = self.hook("sessionStart.py", b'{"session_id": "abcd1234"}', *args)
            self.assertEqual(r.returncode, 0)
            self.assertTrue(r.stdout.strip(), args)  # real output, so the check below means something
            self.assertNotIn(MARK.encode(), r.stdout + r.stderr, args)

    def workTranscript(self, name):
        """A transcript with enough work and a Write to a brain note, so the Stop hook really answers."""
        tr = Path(self.tmp.name) / name
        tr.write_text(json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00.000Z", "message": {"content": [
            {"type": "tool_use", "name": "Write",
             "input": {"file_path": str(self.brain / "knowledge" / "x.md"), "content": "y" * 400}}]}}),
            encoding="utf-8")
        return tr

    def testStopAndPromptHooks(self):  # review 6 nit 14: the hooks must really answer, else the check means nothing
        stop = self.hook("stop.py", json.dumps({"session_id": "abcd1234",
                                                "transcript_path": str(self.workTranscript("s.jsonl"))}).encode())
        self.assertIn(b'"decision": "block"', stop.stdout)
        prompt = self.hook("userPrompt.py", b'{"session_id": "abcd1234", "prompt": "no, wrong"}')
        self.assertEqual(prompt.returncode, 0, prompt.stderr)
        for r in (stop, prompt):
            self.assertNotIn(MARK.encode(), r.stdout + r.stderr)

    def testDoctorOutputs(self):
        for args in ([], ["--all"], ["--json"], ["--tokenReport"]):
            r = run("doctor", *args, "--brain", str(self.brain), data=str(self.data))
            self.assertNotIn(MARK, r.stdout + r.stderr, args)
            if args == ["--json"]:
                json.loads(r.stdout)

    def testRestoreListNamesNoContent(self):
        r = run("restore", "--brain", str(self.brain), data=str(self.data))
        # the canary also sits in a trash file name, so only a file body (`# <mark>`) must not leak
        self.assertNotIn(f"# {MARK}", r.stdout)

    def testCardReminderOutput(self):
        for args in ([], ["--agent", "codex"]):
            if args:  # Codex: the state file and a changed note decide
                self.hook("sessionStart.py", b'{"session_id": "cdef5678"}', *args)
                note = self.brain / "knowledge" / "y.md"
                note.write_text("y", encoding="utf-8")
                later = note.stat().st_mtime + 10
                os.utime(note, (later, later))
            r = self.hook("stop.py", json.dumps({"session_id": "abcd1234" if not args else "cdef5678",
                                                 "transcript_path": str(self.workTranscript("t.jsonl"))}).encode(), *args)
            self.assertIn(b"this session did meaningful work", r.stdout, args)  # the reminder is printed
            self.assertNotIn(MARK.encode(), r.stdout + r.stderr, args)

if __name__ == "__main__":
    unittest.main()
