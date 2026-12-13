import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime
from pathlib import Path
from tests.helpers import ROOT, run

from clients import link  # noqa: E402
from context import build as context  # noqa: E402


class TestLink(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.brain = root / "brain"
        (self.brain / "memory").mkdir(parents=True)
        (self.brain / "AGENTS.md").write_text("x")
        self.project = root / "myApp"
        self.project.mkdir()
        self.settings = self.project / ".claude" / "settings.local.json"
        link.LINKS_FILE = root / "local" / "brain" / "links.json"

    def tearDown(self):
        self.tmp.cleanup()

    def commands(self):
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        return [h["command"] for groups in data["hooks"].values() for g in groups for h in g["hooks"]]

    def testLinkWritesHooksDirAndList(self):
        link.link(self.project, self.brain, None)
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertIn(self.brain.as_posix(), data["permissions"]["additionalDirectories"])
        cmds = self.commands()
        self.assertEqual(len(cmds), 3)  # SessionStart, Stop, PreToolUse
        self.assertTrue(any('hooks/sessionStart.py" --project "myApp"' in c for c in cmds))
        self.assertEqual(data["hooks"]["PreToolUse"][0]["matcher"], "Write|Edit|MultiEdit")
        self.assertIn(str(self.project), json.loads(link.LINKS_FILE.read_text()))

    def testLinkTwiceIsIdempotent(self):
        link.link(self.project, self.brain, None)
        link.link(self.project, self.brain, "other")
        cmds = self.commands()
        self.assertEqual(len(cmds), 3)  # SessionStart, Stop, PreToolUse
        self.assertTrue(any('--project "other"' in c for c in cmds))

    def testUnlinkRemovesEverythingWeCreated(self):
        link.link(self.project, self.brain, None)
        link.unlink(self.project, self.brain)
        self.assertEqual(list(self.project.iterdir()), [])
        self.assertFalse(link.LINKS_FILE.parent.exists())

    def testUnlinkKeepsUserSettings(self):
        own = {"permissions": {"allow": ["Bash(npm test)"], "additionalDirectories": ["D:/data"]},
               "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo done"}]}]},
               "model": "opus"}
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps(own), encoding="utf-8")
        link.link(self.project, self.brain, None)
        link.unlink(self.project, self.brain)
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8")), own)

    def testGitExcludeAddedAndRemoved(self):
        # hide the user's global git ignore so the result does not depend on this machine
        with unittest.mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name,
                                                   "HOME": self.tmp.name, "USERPROFILE": self.tmp.name}):
            self.gitExcludeCheck()

    def testGitExcludeSkippedWhenAlreadyIgnored(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        (self.project / ".gitignore").write_text(".claude/settings.local.json\n")
        exclude = self.project / ".git" / "info" / "exclude"
        before = exclude.read_text(encoding="utf-8")
        link.link(self.project, self.brain, None, ["claude"])
        self.assertEqual(exclude.read_text(encoding="utf-8"), before)

    def gitExcludeCheck(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        exclude = self.project / ".git" / "info" / "exclude"
        before = exclude.read_text(encoding="utf-8")
        link.link(self.project, self.brain, None)
        self.assertIn(".claude/settings.local.json", exclude.read_text(encoding="utf-8"))
        self.assertTrue(link.gitIgnored(self.project))
        link.unlink(self.project, self.brain)
        self.assertEqual(exclude.read_text(encoding="utf-8"), before)

    def testAllAgentsLinkAndUnlinkClean(self):
        link.link(self.project, self.brain, None)
        codex = json.loads((self.project / ".codex" / "hooks.json").read_text(encoding="utf-8"))
        cmds = [h["command"] for gs in codex["hooks"].values() for g in gs for h in g["hooks"]]
        self.assertTrue(any("--agent codex" in c and '--project "myApp"' in c for c in cmds))
        toml = (self.project / ".codex" / "config.toml").read_text(encoding="utf-8")
        self.assertIn(f'writable_roots = ["{self.brain.as_posix()}"]', toml)
        agy = json.loads((self.project / ".agents" / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("--agent antigravity", agy["brain"]["SessionStart"][0]["command"])
        link.unlink(self.project, self.brain)
        self.assertEqual(list(self.project.iterdir()), [])

    def testUnlinkKeepsUserCodexAndAgyFiles(self):
        (self.project / ".codex").mkdir()
        (self.project / ".agents").mkdir()
        ownHooks = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
        ownToml = 'model = "gpt-5"\n'
        ownAgy = {"lint": {"Stop": [{"type": "command", "command": "npm run lint"}]}}
        (self.project / ".codex" / "hooks.json").write_text(json.dumps(ownHooks), encoding="utf-8")
        (self.project / ".codex" / "config.toml").write_text(ownToml, encoding="utf-8")
        (self.project / ".agents" / "hooks.json").write_text(json.dumps(ownAgy), encoding="utf-8")
        link.link(self.project, self.brain, None)
        link.link(self.project, self.brain, None)  # twice: still one block, one set of hooks
        toml = (self.project / ".codex" / "config.toml").read_text(encoding="utf-8")
        self.assertEqual(toml.count(link.TOML_START), 1)
        link.unlink(self.project, self.brain)
        self.assertEqual(json.loads((self.project / ".codex" / "hooks.json").read_text(encoding="utf-8")), ownHooks)
        self.assertEqual((self.project / ".codex" / "config.toml").read_text(encoding="utf-8"), ownToml)
        self.assertEqual(json.loads((self.project / ".agents" / "hooks.json").read_text(encoding="utf-8")), ownAgy)

    def testUserCrlfFilesKeepTheirLineEnds(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        (self.project / ".codex").mkdir()
        toml = self.project / ".codex" / "config.toml"
        exclude = self.project / ".git" / "info" / "exclude"
        toml.write_bytes(b'model = "gpt-5"\r\napproval = "never"\r\n')
        exclude.write_bytes(b"# mine\r\n*.log\r\n")
        before = {f: f.read_bytes() for f in (toml, exclude)}
        with unittest.mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name,
                                                   "HOME": self.tmp.name, "USERPROFILE": self.tmp.name}):
            link.link(self.project, self.brain, None)
            for f in before:
                data = f.read_bytes()
                self.assertEqual(data.count(b"\n"), data.count(b"\r\n"), f)  # no lone LF
            link.unlink(self.project, self.brain)
        self.assertEqual({f: f.read_bytes() for f in before}, before)

    def testExistingSandboxSectionIsNotTouched(self):
        (self.project / ".codex").mkdir()
        own = '[sandbox_workspace_write]\nwritable_roots = ["D:/x"]\n'
        (self.project / ".codex" / "config.toml").write_text(own, encoding="utf-8")
        link.link(self.project, self.brain, None, ["codex"])
        self.assertEqual((self.project / ".codex" / "config.toml").read_text(encoding="utf-8"), own)

    def testTrackedTeamFileIsSkipped(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        (self.project / ".agents").mkdir()
        team = self.project / ".agents" / "hooks.json"
        team.write_text('{"team": {}}', encoding="utf-8")
        subprocess.run(["git", "-C", str(self.project), "add", ".agents/hooks.json"], check=True)
        link.link(self.project, self.brain, None)
        self.assertEqual(team.read_text(encoding="utf-8"), '{"team": {}}')
        self.assertTrue((self.project / ".codex" / "hooks.json").exists())

    def testContextLinkedMode(self):
        (self.brain / "projects" / "myApp").mkdir(parents=True)
        (self.brain / "projects" / "myApp" / "myApp.md").write_text("uses Flutter", encoding="utf-8")
        out = context.build(self.brain, datetime(2026, 12, 6, 12, 0), project="myApp")
        self.assertIn("## Linked project: myApp", out)
        self.assertIn("uses Flutter", out)
        self.assertIn(".claude/skills/brain-", out)
        self.assertIn("project note myApp.md", out)
        self.assertNotIn("Linked project", context.build(self.brain, datetime(2026, 12, 6, 12, 0)))

    def testCliNeedsBrainFromDev(self):
        r = subprocess.run([sys.executable, str(ROOT / "runtime" / "brain.py"), "link", str(self.project)],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--brain", r.stderr)


if __name__ == "__main__":
    unittest.main()
