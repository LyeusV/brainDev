import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import context  # noqa: E402
import link  # noqa: E402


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
        self.assertEqual(len(cmds), 2)
        self.assertTrue(any('context.py" --project "myApp"' in c for c in cmds))
        self.assertIn(str(self.project), json.loads(link.LINKS_FILE.read_text()))

    def testLinkTwiceIsIdempotent(self):
        link.link(self.project, self.brain, None)
        link.link(self.project, self.brain, "other")
        cmds = self.commands()
        self.assertEqual(len(cmds), 2)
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
        link.link(self.project, self.brain, None)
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

    def testContextLinkedMode(self):
        (self.brain / "projects" / "myApp").mkdir(parents=True)
        (self.brain / "projects" / "myApp" / "README.md").write_text("uses Flutter", encoding="utf-8")
        out = context.build(self.brain, datetime(2026, 12, 6, 12, 0), project="myApp")
        self.assertIn("## Linked project: myApp", out)
        self.assertIn("uses Flutter", out)
        self.assertIn(".claude/skills/brain-", out)
        self.assertNotIn("Linked project", context.build(self.brain, datetime(2026, 12, 6, 12, 0)))

    def testCliNeedsBrainFromDev(self):
        r = subprocess.run([sys.executable, str(ROOT / "src" / "brain.py"), "link", str(self.project)],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--brain", r.stderr)


if __name__ == "__main__":
    unittest.main()
