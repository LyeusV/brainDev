"""memory/corrections.py and hooks/userPrompt.py: cue table, no text stored, next-session line, flags cleared,
fail-open, BRAIN_SKIP."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from tests.helpers import run

from core import hookSafe  # noqa: E402
from memory import corrections  # noqa: E402

POSITIVE = [
    "No, I said the other file", "no. use tabs", "I told you to use LF", "I already said that",
    "that's wrong", "That’s not what I asked for", "not what I meant", "Don't do that again.",
    "Never do that", "From now on reply shorter", "I prefer short answers", "I don't want you to commit",
    "Always use English names.", "ok. never push without asking", "You should always run the tests",
    "Hayır, öyle değil", "HAYIR, yanlış anladın", "bu yanlış",
    "ÖYLE DEĞİL", "bunu yapma", "bir daha yapma lütfen", "bundan sonra Türkçe yaz",
    "asla push etme", "Her zaman kısa yaz.", "Tamam. Hiçbir zaman silme", "demiştim bunu",
    "söylemiştim", "dedim ya", "bunu istemiyorum", "kısa cevap tercih ederim",
]
NEGATIVE = [
    "", "   ", "fix the bug in link.py", "no worries, thanks", "Never mind, go on", "what did I say yesterday?",
    "it always fails on Windows", "bundan sonra ne yapalım?", "is that wrong?",
    "know the nothing node", "hayırlı olsun", "do the next step", "yanlışlıkla sildim, geri al",
    "her zamanki gibi devam", "<task-notification>no, I said</task-notification>", "No, I said " + "x" * 600,
    "Stop hook feedback: never", None, 5, ["no,"],
    "No, go ahead", "No. Proceed with step 2.", "Hayır, devam et.", "no, that's fine", "Nope, thanks",  # review 5/20
]


class TestCues(unittest.TestCase):
    def testTable(self):
        for text in POSITIVE:
            self.assertTrue(corrections.isCorrection(text), text)
        for text in NEGATIVE:
            self.assertFalse(corrections.isCorrection(text), text)

    def testFold(self):
        self.assertEqual(corrections.fold("IİıŞğÜöÇ ’"), "iiisguoc '")


class TestFlags(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.brain = root / "brain"
        (self.brain / "memory").mkdir(parents=True)
        (self.brain / "projects" / "p").mkdir(parents=True)
        self.rules = self.brain / "memory" / "rules.md"
        self.rules.write_text("- rule\n", encoding="utf-8")
        os.utime(self.rules, (1, 1))
        self.saved = corrections.BRAIN, corrections.STATE_DIR
        corrections.BRAIN, corrections.STATE_DIR = self.brain, root / "state"

    def tearDown(self):
        corrections.BRAIN, corrections.STATE_DIR = self.saved
        self.tmp.cleanup()

    def flags(self):
        return sorted(corrections.STATE_DIR.glob("*.json")) if corrections.STATE_DIR.is_dir() else []

    def say(self, prompt, sid="sessionA1", agent="claude"):
        key = "conversationId" if agent == "antigravity" else "session_id"
        return corrections.record(agent, {key: sid, "prompt": prompt})

    def testNoTextStored(self):
        self.assertTrue(self.say("No, I said zzSecretWord"))
        self.assertTrue(self.say("from now on zzOther"))
        self.assertFalse(self.say("just a zzQuestion"))
        [flag] = self.flags()
        text = flag.read_text(encoding="utf-8")
        self.assertNotIn("zz", text)
        data = json.loads(text)
        self.assertEqual(set(data), {"time", "count", "session"})
        self.assertEqual((data["count"], data["session"]), (2, "sessionA"))
        self.assertTrue(flag.name.startswith(hookSafe.brainId(self.brain) + "-claude-"))

    def testNextSessionLineOnceThenCleared(self):
        self.say("no, I said tabs")
        line = corrections.pending("claude", {"session_id": "sessionB2"})
        self.assertTrue(line.startswith("correction: the last session ("), line)
        self.assertIn("sessionA", line)
        self.assertIn("1 likely user corrections", line)
        self.assertLess(len(line), 260)
        self.assertIn("no rules file changed since", line)  # review 5/22: project rules count too
        self.assertEqual(self.flags(), [])
        self.assertEqual(corrections.pending("claude", {"session_id": "sessionC3"}), "")

    def testShowKeepsFlag(self):
        self.say("no, I said tabs")
        self.assertTrue(corrections.pending("claude", {}, clear=False))
        self.assertEqual(len(self.flags()), 1)

    def testOwnSessionIsNotTheLastSession(self):
        self.say("no, I said tabs")
        self.assertEqual(corrections.pending("claude", {"session_id": "sessionA1"}), "")
        self.assertEqual(len(self.flags()), 1)  # kept for a real next session

    def testRulesChangedMeansSaved(self):
        self.say("no, I said tabs")
        self.rules.write_text("- rule\n- tabs\n", encoding="utf-8")
        os.utime(self.rules, (time.time() + 1, time.time() + 1))
        self.assertEqual(corrections.pending("claude", {"session_id": "sessionB2"}), "")
        self.assertEqual(self.flags(), [])  # saved: dropped without a line

    def testProjectRulesCountToo(self):
        self.say("no, I said tabs")
        rules = self.brain / "projects" / "p" / "rules.md"
        rules.write_text("- tabs\n", encoding="utf-8")
        os.utime(rules, (time.time() + 1, time.time() + 1))
        self.assertEqual(corrections.pending("claude", {"session_id": "sessionB2"}), "")

    def testRulesChangedBeforeTheCueStillWarns(self):
        os.utime(self.rules, (time.time() - 60, time.time() - 60))
        self.say("no, I said tabs")
        self.assertTrue(corrections.pending("claude", {"session_id": "sessionB2"}))

    def testSeveralSessionsOneLine(self):
        self.say("no, I said tabs", "sessionA1")
        self.say("hayır, öyle değil", "sessionX9", agent="codex")
        self.say("asla push etme", "sessionX9", agent="codex")
        line = corrections.pending("claude", {"session_id": "sessionB2"})
        self.assertEqual(line.count("\n"), 0)
        self.assertIn("2 earlier sessions", line)
        self.assertIn("3 likely user corrections", line)

    def testOldAndBrokenFlagsDropped(self):
        self.say("no, I said tabs")
        [flag] = self.flags()
        data = json.loads(flag.read_text(encoding="utf-8"))
        flag.write_text(json.dumps({**data, "time": time.time() - (corrections.MAX_AGE_DAYS + 1) * 86400}))
        broken = flag.with_name(f"{hookSafe.brainId(self.brain)}-claude-bad.json")
        broken.write_text("{not json")
        (flag.with_name(f"{hookSafe.brainId(self.brain)}-claude-odd.json")).write_text('{"time": true, "count": "x"}')
        self.assertEqual(corrections.pending("claude", {"session_id": "sessionB2"}), "")
        self.assertEqual(self.flags(), [])

    def testOtherBrainUntouched(self):
        other = corrections.STATE_DIR / "0123abcd-claude-s.json"
        corrections.STATE_DIR.mkdir(parents=True)
        other.write_text(json.dumps({"time": time.time(), "count": 1, "session": "s"}))
        self.assertEqual(corrections.pending("claude", {"session_id": "sessionB2"}), "")
        self.assertTrue(other.is_file())

    def testNoSessionId(self):
        self.say("no, I said tabs", sid="")
        line = corrections.pending("claude", {})
        self.assertIn("correction:", line)
        self.assertNotIn("--------", line)


class TestHookProcess(unittest.TestCase):
    """Real entry points of a fresh brain (python -I), with their own LOCALAPPDATA."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.brain = Path(cls.tmp.name) / "brain"
        cls.data = Path(cls.tmp.name) / "data"
        run("init", str(cls.brain), data=str(cls.data))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def hook(self, name, payload, *args, **env):
        full = {**os.environ, "LOCALAPPDATA": str(self.data), **env}
        for key in ("BRAIN_SKIP", "BRAIN_HOOK_RAISE"):
            if key not in env:
                full.pop(key, None)
        stdin = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return subprocess.run([sys.executable, "-I", str(self.brain / ".brain" / "hooks" / name), *args],
                              cwd=self.brain, input=stdin, capture_output=True, env=full, timeout=60)

    def flags(self):
        folder = self.data / "brain" / "corrections"
        return list(folder.glob("*.json")) if folder.is_dir() else []

    def testShowDoesNotWaitForInput(self):
        """An agent's shell may keep stdin open for ever (Antigravity): the look by hand must still end."""
        p = subprocess.Popen([sys.executable, "-I", str(self.brain / ".brain" / "hooks" / "sessionStart.py"), "--show"], cwd=self.brain,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, "LOCALAPPDATA": str(self.data)})
        try:
            self.assertEqual(p.wait(timeout=40), 0)
            self.assertIn(b"brain context", p.stdout.read())
        finally:
            p.kill()
            p.stdin.close()
            p.stdout.close()

    def testFlagThenLineThenCleared(self):
        r = self.hook("userPrompt.py", {"session_id": "aaaa1111", "prompt": "Hayır, yanlış anladın zzWord"},
                      BRAIN_HOOK_RAISE="1")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))  # nothing to the agent
        [flag] = self.flags()
        self.assertNotIn("zzWord", flag.read_text(encoding="utf-8"))
        r = self.hook("sessionStart.py", {"session_id": "bbbb2222"}, "--show")
        self.assertIn(b"correction: the last session", r.stdout)
        self.assertEqual(len(self.flags()), 1)  # --show only prints
        r = self.hook("sessionStart.py", {"session_id": "bbbb2222"})
        self.assertIn(b"correction: the last session", r.stdout)
        self.assertEqual(self.flags(), [])
        r = self.hook("sessionStart.py", {"session_id": "cccc3333"})
        self.assertNotIn(b"correction:", r.stdout)

    def testCodexCountsToo(self):
        r = self.hook("userPrompt.py", {"session_id": "dddd4444", "prompt": "from now on use LF"}, "--agent", "codex")
        self.assertEqual((r.returncode, r.stdout), (0, b""))
        self.assertEqual(len(self.flags()), 1)
        r = self.hook("sessionStart.py", {"session_id": "eeee5555"}, "--agent", "codex")
        self.assertIn(b"correction:", r.stdout)

    def testSkipRecordsNothing(self):
        r = self.hook("userPrompt.py", {"session_id": "ffff6666", "prompt": "no, I said tabs"}, BRAIN_SKIP="1")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        self.assertEqual(self.flags(), [])

    def testFailsOpen(self):
        state = self.data / "brain" / "corrections"
        state.parent.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(state, ignore_errors=True)
        state.write_text("a file where the folder should be")  # writing the flag fails
        try:
            r = self.hook("userPrompt.py", {"session_id": "gggg7777", "prompt": "no, I said tabs"})
            self.assertEqual((r.returncode, r.stdout), (0, b""))
            errors = json.loads((self.data / "brain" / "hookError.json").read_text(encoding="utf-8"))
            self.assertEqual(errors[-1]["hook"], "userPrompt")
            self.assertNotIn("tabs", json.dumps(errors))
            r = self.hook("sessionStart.py", {"session_id": "hhhh8888"})  # session start still works
            self.assertIn(b"# brain context", r.stdout)
        finally:
            state.unlink()
            (self.data / "brain" / "hookError.json").unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
