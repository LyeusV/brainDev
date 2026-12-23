"""Codex / Antigravity: generated hook files, context output format, state-based card reminder."""

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from tests import helpers  # noqa: F401

import host  # noqa: E402
from clients import agents, hookFile  # noqa: E402
from context import build as context  # noqa: E402
from memory import cardReminder  # noqa: E402


class TestAgentFiles(unittest.TestCase):
    def testBrainFiles(self):
        files = agents.brainFiles(Path("C:/b/brain"))
        codex = json.loads(files[".codex/hooks.json"])
        start = codex["hooks"]["SessionStart"][0]["hooks"][0]
        self.assertTrue(start["command"].startswith(f'{host.PYTHON} -I -c "'))
        self.assertEqual(hookFile.script(start["command"]), "C:/b/brain/.brain/hooks/sessionStart.py")
        self.assertIn("sys.argv+=['--agent','codex'];", start["command"])
        self.assertEqual(start["commandWindows"], start["command"])
        self.assertEqual(hookFile.script(codex["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]),
                         "C:/b/brain/.brain/hooks/userPrompt.py")
        agy = json.loads(files[".agents/hooks.json"])
        self.assertEqual(hookFile.script(agy["brain"]["Stop"][0]["command"]), "C:/b/brain/.brain/hooks/stop.py")
        self.assertTrue(agy["brain"]["Stop"][0]["command"].endswith("else print('{}')\""))  # agy: "nothing to say"

    def testAntigravityOutputIsInjectSteps(self):
        out = json.loads(context.output("hello ç", "antigravity"))
        self.assertEqual(out["injectSteps"][0]["systemMessage"]["systemMessage"], "hello ç")
        self.assertEqual(context.output("hello", "codex"), "hello")


def shells() -> dict:
    """The shells an agent may start a hook with on this computer: name -> how it runs one line."""
    found = {}
    if os.name == "nt":
        found["cmd"] = lambda line: f'cmd /d /s /c "{line}"'
        found["cmdOfCodex"] = lambda line: f'cmd /Q /D /C "{line}"'
        for name in ("powershell", "pwsh"):
            if exe := shutil.which(name):
                found[name] = lambda line, exe=exe: [exe, "-NoProfile", "-NonInteractive", "-Command", line + "; exit $LASTEXITCODE"]
        git = shutil.which("git")
        bash = Path(git).parent.parent / "bin" / "bash.exe" if git else None  # not System32's bash: that one is WSL
        if bash and bash.is_file():
            found["gitBash"] = lambda line: [str(bash), "-c", line]
    else:
        for name in ("sh", "bash"):
            if exe := shutil.which(name):
                found[name] = lambda line, exe=exe: [exe, "-c", line]
    return found


class TestHookCommand(unittest.TestCase):
    """The hook commands run in every shell, and a brain that is not there never blocks the agent (exit 2 would)."""

    NAMES = ["brain", "a b & c's %PATH% $HOME `x` (1);{2}=,^!~#@+ \u015f\u0131\u011e"]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def runIn(self, shell, line, **env):
        r = subprocess.run(shell(line), input="stdin text", capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8", **env})
        return r.returncode, r.stdout.strip(), r.stderr

    def testEveryShellAndFolderName(self):
        name = self.NAMES[1]
        brain = Path(self.tmp.name) / name
        script = brain / ".brain" / "hooks" / "stop.py"
        script.parent.mkdir(parents=True)
        code = "import sys\nprint(ascii(sys.argv[1:]), sys.stdin.read(), __file__ == sys.argv[0])\nsys.exit(2)\n"
        commands = {"linked": agents.command(brain, "stop.py", "codex", name), "agy": agents.command(brain, "stop.py", "antigravity"),
                    "own": agents.claudeHooks()["Stop"][0]["hooks"][0]["command"]}
        for shellName, shell in shells().items():
            for kind, line in commands.items():
                with self.subTest(shell=shellName, kind=kind):
                    script.write_text(code, encoding="utf-8")
                    status, out, err = self.runIn(shell, line, CLAUDE_PROJECT_DIR=str(brain))
                    args = {"linked": ["--agent", "codex", "--project", name], "agy": ["--agent", "antigravity"], "own": []}[kind]
                    self.assertEqual((status, out == f"{ascii(args)} stdin text True"), (2, True), (out, err))
                    script.unlink()
                    status, out, err = self.runIn(shell, line, CLAUDE_PROJECT_DIR=str(brain))
                    self.assertEqual((status, out, err), (0, "{}" if kind == "agy" else "", ""))

    def testMissingBrainIsSaidOnceAtTheStart(self):
        line = agents.claudeHooks(Path(self.tmp.name) / "gone", "app")["SessionStart"][0]["hooks"][0]["command"]
        shell = next(iter(shells().values()))
        self.assertEqual(self.runIn(shell, line)[:2], (0, agents.GONE))

    def testNothingAShellReads(self):
        for name in self.NAMES:
            line = agents.command(Path("C:/") / name, "stop.py", "codex", "$(whoami)`x`\"; calc")
            self.assertRegex(line.split(' -I -c "')[1], r"^[^\"$%`^!&|<>~#]*\"$")
            self.assertEqual(hookFile.script(line), f"C:/{name}/.brain/hooks/stop.py")
            self.assertTrue(hookFile.runs(line, Path("C:/") / name))


class TestBrainFilesKeepTheUsers(unittest.TestCase):
    """.claude/settings.json of the brain is the user's file too (permissions, own hooks); 0.24.1 and before replaced it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.brain = Path(self.tmp.name) / "brain"
        (self.brain / ".claude").mkdir(parents=True)
        self.file = self.brain / ".claude" / "settings.json"

    def testUserEntriesStayAsWritten(self):
        self.file.write_bytes(b'{\r\n    "permissions": { "allow": ["Bash(ls)"] },\r\n    "hooks": {"Stop": [\r\n        {"hooks": [{"type": "command", '
                              b'"command": "echo mine"}]},\r\n        {"hooks": [{"type": "command", "command": "python -I '
                              b'\\"$CLAUDE_PROJECT_DIR/.brain/hooks/stop.py\\""}]}]}\r\n}')
        self.assertEqual(agents.writeBrainFiles(self.brain), [agents.CLAUDE, agents.CODEX, agents.AGY])
        raw = self.file.read_bytes()
        self.assertTrue(raw.startswith(b'{\r\n    "permissions": { "allow": ["Bash(ls)"]'))
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))
        data = json.loads(raw)
        self.assertEqual(data["hooks"]["Stop"], [{"hooks": [{"type": "command", "command": "echo mine"}]}, *agents.claudeHooks()["Stop"]])
        self.assertEqual(data["permissions"], {"allow": ["Bash(ls)"], "ask": agents.ASK})
        self.assertEqual(agents.writeBrainFiles(self.brain), [])

    def testClaudeAsksBeforePrivate(self):
        """The user's own rules stay; one of ours that the user wrote under "allow" is off for good."""
        agents.writeBrainFiles(self.brain)
        self.assertEqual(json.loads(self.file.read_text())["permissions"], {"ask": agents.ASK})
        for perms, after in (({"ask": ["Bash(rm *)"], "deny": ["Read(x)"]}, {"ask": ["Bash(rm *)", *agents.ASK], "deny": ["Read(x)"]}),
                             ({"allow": agents.ASK, "ask": agents.ASK}, {"allow": agents.ASK}), ({"allow": agents.ASK[1:]}, {"allow": agents.ASK[1:], "ask": agents.ASK[:1]}),
                             ([], []), ({"ask": "x"}, {"ask": "x"})):
            self.file.write_text(json.dumps({"permissions": perms}))
            agents.writeBrainFiles(self.brain)
            self.assertEqual(json.loads(self.file.read_text())["permissions"], after)
            self.assertEqual(agents.writeBrainFiles(self.brain), [])

    def testRollbackTakesTheQuestionOut(self):
        old = self.brain / "old"
        (old / ".claude").mkdir(parents=True)
        (old / ".claude/settings.json").write_text(json.dumps({"hooks": agents.claudeHooks()}))
        agents.writeBrainFiles(self.brain)
        self.assertEqual(json.loads(agents.asIn(self.brain, old)[agents.CLAUDE]), {"hooks": agents.claudeHooks()})

    def testBrainMovedAndUserEntries(self):
        old = agents.codexHooks(Path("C:/old/brain"))
        mine = {"hooks": [{"type": "command", "command": "echo mine"}]}
        (self.brain / ".codex").mkdir()
        (self.brain / ".codex" / "hooks.json").write_text(json.dumps({"hooks": {**old, "Stop": [mine, *old["Stop"]]}}))
        (self.brain / ".agents").mkdir()
        (self.brain / ".agents" / "hooks.json").write_text(json.dumps({"lint": {}, "brain": agents.agyHooks(Path("C:/old/brain"))}))
        agents.writeBrainFiles(self.brain)
        new = agents.codexHooks(self.brain)
        self.assertEqual(json.loads((self.brain / ".codex" / "hooks.json").read_text()), {"hooks": {**new, "Stop": [mine, *new["Stop"]]}})
        self.assertEqual(json.loads((self.brain / ".agents" / "hooks.json").read_text()), {"lint": {}, "brain": agents.agyHooks(self.brain)})

    def testBrokenFileGoesToTrash(self):
        self.file.write_text('{"permissions": ')
        agents.writeBrainFiles(self.brain)
        self.assertEqual(json.loads(self.file.read_text()), {"hooks": agents.claudeHooks(), "permissions": {"ask": agents.ASK}})
        self.assertEqual([f.read_text() for f in self.brain.glob("trash/*/.claude/settings.json")], ['{"permissions": '])


class TestStateReminder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.brain = root / "brain"
        (self.brain / "memory").mkdir(parents=True)
        (self.brain / ".brain").mkdir()
        (self.brain / "lastSessions").mkdir()
        self.note = self.brain / "memory" / "profile.md"
        self.note.write_text("x")
        os.utime(self.note, (1, 1))
        saved = (cardReminder.BRAIN, cardReminder.STATE_DIR)
        cardReminder.BRAIN, cardReminder.STATE_DIR = self.brain, root / "state"
        self.addCleanup(lambda: setattr(cardReminder, "BRAIN", saved[0]) or setattr(cardReminder, "STATE_DIR", saved[1]))

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, agent, data):
        cardReminder.markStart(agent, data)
        # pretend the session started a minute ago
        path = cardReminder.statePath(agent, data)
        path.write_text(json.dumps({"start": time.time() - 60, "reminded": False}), encoding="utf-8")

    def testQuietWithoutChanges(self):
        data = {"conversationId": "c1"}
        self.start("antigravity", data)
        self.assertFalse(cardReminder.shouldRemindState("antigravity", data))

    def testRemindsOnceAfterBrainChange(self):
        data = {"conversationId": "c1", "continuationActive": False}
        self.start("antigravity", data)
        self.note.write_text("changed")
        self.assertTrue(cardReminder.shouldRemindState("antigravity", data))
        self.assertFalse(cardReminder.shouldRemindState("antigravity", data))  # Antigravity loops otherwise

    def testQuietWhenCardWritten(self):
        data = {"session_id": "s1"}
        self.start("codex", data)
        self.note.write_text("changed")
        (self.brain / "lastSessions" / "session-2026-01-01-1000-codex-s1.md").write_text("## 2026-01-01 10:00 · x · s1\n")
        self.assertFalse(cardReminder.shouldRemindState("codex", data))

    def testCodexStopHookActive(self):
        data = {"session_id": "s1"}
        self.start("codex", data)
        self.note.write_text("changed")
        self.assertFalse(cardReminder.shouldRemindState("codex", {**data, "stop_hook_active": True}))

    def testHiddenFoldersIgnoredAndNoStateNoReminder(self):
        data = {"session_id": "s2"}
        self.start("codex", data)
        (self.brain / ".brain" / "x.py").write_text("code")
        self.assertFalse(cardReminder.shouldRemindState("codex", data))
        self.assertFalse(cardReminder.shouldRemindState("codex", {"session_id": "unknown"}))

    def testMarkStartKeepsFirstStartAndCleansOld(self):
        cardReminder.STATE_DIR.mkdir(parents=True)
        old = cardReminder.STATE_DIR / "codex-old.json"
        old.write_text("{}")
        os.utime(old, (1, 1))
        cardReminder.markStart("codex", {"session_id": "s3"})
        first = cardReminder.statePath("codex", {"session_id": "s3"}).read_text()
        cardReminder.markStart("codex", {"session_id": "s3"})
        self.assertEqual(cardReminder.statePath("codex", {"session_id": "s3"}).read_text(), first)
        self.assertFalse(old.exists())


if __name__ == "__main__":
    unittest.main()
