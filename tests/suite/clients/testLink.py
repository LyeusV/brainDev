import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date, datetime
from pathlib import Path
from tests.helpers import ROOT, run

from clients import agents as agentsModule, hookFile, link  # noqa: E402
from context import build as context  # noqa: E402
from doctor import doctor  # noqa: E402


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

    def testOneMoreAgentKeepsTheOthers(self):
        link.link(self.project, self.brain, "shop", ["claude"])
        link.link(self.project, self.brain, None, ["antigravity"])
        self.assertEqual(link.loadLinks()[str(self.project)]["name"], "shop")
        self.assertEqual(link.loadLinks()[str(self.project)]["agents"], ["claude", "antigravity"])
        name = link.loadLinks()[str(self.project)]["name"]
        self.assertTrue(any(f"'--project','{name}'" in c for c in self.commands()), (name, self.commands()))  # one name in all hook files

    def testCodexConfigWithBom(self):
        config = self.project / ".codex" / "config.toml"
        config.parent.mkdir()
        config.write_bytes(b"\xef\xbb\xbf[sandbox_workspace_write]\nnetwork_access = true\n")
        before = config.read_bytes()
        link.link(self.project, self.brain, None, ["codex"])
        self.assertEqual(config.read_bytes(), before)  # a second table of the same name would break the file

    def testLinkWritesHooksDirAndList(self):
        link.link(self.project, self.brain, None)
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertIn(self.brain.as_posix(), data["permissions"]["additionalDirectories"])
        self.assertEqual(data["permissions"]["ask"], link.askRule(self.brain))
        self.assertRegex(data["permissions"]["ask"][0], r"^Read\(//[a-z][^:]*/brain/\*\*/private/\*\*\)$")
        cmds = self.commands()
        self.assertEqual(len(cmds), 5)  # SessionStart, UserPromptSubmit, Stop, SessionEnd, PreToolUse
        self.assertTrue(any("hooks/sessionStart.py';sys.argv+=['--project','myApp'];" in c for c in cmds))
        self.assertEqual(data["hooks"]["PreToolUse"][0]["matcher"], "Write|Edit|MultiEdit|NotebookEdit")
        self.assertIn(str(self.project), json.loads(link.LINKS_FILE.read_text()))
        self.assertEqual(json.loads(link.LINKS_FILE.read_text())[str(self.project)]["hookSet"], link.HOOK_SET)
        self.assertTrue(any(hookFile.script(c).endswith("/hooks/userPrompt.py") for c in cmds))

    def testLinkTwiceIsIdempotent(self):
        link.link(self.project, self.brain, None)
        link.link(self.project, self.brain, "other")
        cmds = self.commands()
        self.assertEqual(len(cmds), 5)  # SessionStart, UserPromptSubmit, Stop, SessionEnd, PreToolUse
        self.assertTrue(any("'--project','other'" in c for c in cmds))

    def testTwoFoldersOfOneName(self):
        other = Path(self.tmp.name) / "old" / self.project.name
        other.mkdir(parents=True)
        for project, name, said in ((self.project, None, 0), (other, None, 1), (other, "second", 0)):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                link.link(project, self.brain, name)
            self.assertEqual(out.getvalue().count("is linked under this name too"), said)

    def testUnlinkMovesProjectOnlyWhenAsked(self):  # decision 2026-12-13
        note = self.brain / "projects" / "myApp" / "myApp.md"
        note.parent.mkdir(parents=True)
        note.write_text("# myApp\n")
        with contextlib.redirect_stdout(io.StringIO()):
            link.link(self.project, self.brain, None)
            link.unlink(self.project, self.brain)
            self.assertTrue(note.is_file())  # plain unlink: the notes stay
            self.assertTrue(link.moveProject(self.brain, "myapp", "archive"))
            self.assertTrue((self.brain / "archive" / "myApp" / "myApp.md").is_file())
            self.assertFalse(note.parent.exists())
            self.assertFalse(link.moveProject(self.brain, "myApp", "trash"))  # nothing left to move
            (self.brain / "projects" / "old").mkdir()
            self.assertTrue(link.moveProject(self.brain, "old", "trash"))
        self.assertEqual(len(list((self.brain / "trash").glob("*/projects/old"))), 1)

    @unittest.skipUnless(sys.platform == "win32", "Windows only: an open file cannot be moved")
    def testUnlinkMovesAllOrNothing(self):
        folder = self.brain / "projects" / "shop"
        folder.mkdir(parents=True)
        for n in "ab":
            (folder / f"{n}.md").write_text(n, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            with open(folder / "b.md", encoding="utf-8"):
                for where in ("archive", "trash"):
                    self.assertFalse(link.moveProject(self.brain, "shop", where))
            self.assertIn("Close it, then run `brain unlink shop --archive`", out.getvalue())
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["a.md", "b.md"])
            self.assertFalse((self.brain / "archive" / "shop").exists())
            self.assertTrue(link.moveProject(self.brain, "shop", "archive"))
        self.assertEqual(sorted(p.name for p in (self.brain / "archive" / "shop").iterdir()), ["a.md", "b.md"])

    def testUnlinkCliArchive(self):
        brain = Path(self.tmp.name) / "b"
        self.assertEqual(run("init", str(brain)).returncode, 0)
        (brain / "projects" / "myApp").mkdir()
        (brain / "projects" / "myApp" / "myApp.md").write_text("# myApp\n")
        self.assertEqual(run("link", str(self.project), "--brain", str(brain)).returncode, 0)
        r = run("unlink", str(self.project), "--archive", "--brain", str(brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((brain / "archive" / "myApp" / "myApp.md").is_file())
        (brain / "projects" / "gone").mkdir()
        r = run("unlink", "gone", "--trash", "--brain", str(brain))  # by name, not linked
        self.assertIn("-> trash/", r.stdout)

    def testUnlinkByTheProjectsName(self):
        """What the instructions tell the agent: `brain unlink <name> --archive`, from any folder."""
        brain = Path(self.tmp.name) / "b"
        self.assertEqual(run("init", str(brain)).returncode, 0)
        other = Path(self.tmp.name) / "other" / "myApp"
        other.mkdir(parents=True)
        (self.project / "myApp").mkdir()  # the package folder of the same name is not what is linked
        for folder in (self.project, other):
            self.assertEqual(run("link", str(folder), "--brain", str(brain)).returncode, 0)
        r = run("unlink", "myApp", "--brain", str(brain), cwd=self.project)
        self.assertEqual((r.returncode, "2 folders are linked as myApp" in r.stderr), (1, True))
        (brain / "projects" / "myApp").mkdir(exist_ok=True)
        (brain / "projects" / "myApp" / "myApp.md").write_text("# myApp\n", encoding="utf-8")
        r = run("unlink", "MyApp", "--archive", "--brain", str(brain), cwd=self.project)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((brain / "archive" / "myApp" / "myApp.md").is_file())
        self.assertEqual(run("links", "--brain", str(brain)).stdout.strip(), "no links")
        self.assertFalse((self.project / ".claude").exists() or (other / ".claude").exists())
        self.assertEqual(run("link", str(other), "--brain", str(brain)).returncode, 0)
        (brain / "archive" / "myApp").rename(brain / "projects" / "myApp")
        (brain / "projects" / "myApp" / "log.md").write_text("log\n", encoding="utf-8")
        self.assertEqual(run("moc", "projects/myApp", "--brain", str(brain)).returncode, 0)
        r = run("unlink", "myApp", "--archive", "--brain", str(brain), cwd=brain)  # the agent works in the brain
        self.assertEqual((r.returncode, (brain / "archive" / "myApp" / "log.md").is_file()), (0, True), r.stderr)
        hub = (brain / "archive" / "myApp" / "myApp.md").read_text(encoding="utf-8")
        self.assertIn("log]]", hub)
        self.assertNotIn("projects/myApp", hub)
        self.assertEqual(run("link", str(other), "--brain", str(brain)).returncode, 0)
        shutil.rmtree(other)
        r = run("unlink", "myApp", "--brain", str(brain), cwd=self.project)  # the folder is gone, the link is not
        self.assertEqual((r.returncode, run("links", "--brain", str(brain)).stdout.strip()), (0, "no links"), r.stderr)

    def testUnlinkRemovesEverythingWeCreated(self):
        link.link(self.project, self.brain, None)
        link.unlink(self.project, self.brain)
        self.assertEqual(list(self.project.iterdir()), [])
        self.assertFalse(link.LINKS_FILE.parent.exists())

    def testUnlinkKeepsUserSettings(self):
        own = {"permissions": {"allow": ["Bash(npm test)"], "additionalDirectories": ["D:/data"], "ask": ["Read(x)"]},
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

    def repo(self):
        """A repo that tracks a team hook file, at its top and in apps/web, and a worktree of it."""
        root = Path(self.tmp.name)
        top, tree = root / "team", root / "tree"
        git = lambda *a: subprocess.run(["git", "-C", str(top), "-c", "user.name=a", "-c", "user.email=a@b", *a], check=True, capture_output=True)  # noqa: E731
        for folder in (top, top / "apps" / "web"):
            (folder / ".codex").mkdir(parents=True)
            (folder / ".codex" / "hooks.json").write_text('{"hooks": {}}')
        subprocess.run(["git", "init", "-q", str(top)], check=True)
        git("add", ".")
        git("commit", "-qm", "x")
        git("worktree", "add", "-q", str(tree))
        return top, tree, lambda at: subprocess.run(["git", "-C", str(at), "status", "--porcelain", "-uall"], capture_output=True, text=True).stdout

    def testWorktreeAndSubfolderKeepTeamFiles(self):
        with unittest.mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name, "HOME": self.tmp.name, "USERPROFILE": self.tmp.name}):
            top, tree, status = self.repo()
            exclude = top / ".git" / "info" / "exclude"
            before = exclude.read_text(encoding="utf-8")
            places = [tree, top / "apps" / "web", top]
            for at in places:
                link.link(at, self.brain, None)
                self.assertTrue((at / ".claude" / "settings.local.json").is_file())
                self.assertEqual((at / ".codex" / "hooks.json").read_text(), '{"hooks": {}}')
            self.assertEqual((status(top), status(tree)), ("", ""))  # nothing changed, nothing new to commit
            link.unlink(tree, self.brain)
            self.assertEqual((status(top), status(tree)), ("", ""))  # top has the same lines and still needs them
            for at in places[1:]:
                link.unlink(at, self.brain)
            self.assertEqual(exclude.read_text(encoding="utf-8"), before)
            self.assertEqual((status(top), status(tree)), ("", ""))

    def testAllAgentsLinkAndUnlinkClean(self):
        link.link(self.project, self.brain, None)
        codex = json.loads((self.project / ".codex" / "hooks.json").read_text(encoding="utf-8"))
        cmds = [h["command"] for gs in codex["hooks"].values() for g in gs for h in g["hooks"]]
        self.assertTrue(any("['--agent','codex','--project','myApp']" in c for c in cmds))
        toml = (self.project / ".codex" / "config.toml").read_text(encoding="utf-8")
        self.assertIn(f'writable_roots = ["{self.brain.as_posix()}"]', toml)
        agy = json.loads((self.project / ".agents" / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("'--agent','antigravity'", agy["brain"]["SessionStart"][0]["command"])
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

    # ---- 4.2 guards ----

    def writeSettings(self, text):
        self.settings.parent.mkdir(exist_ok=True)
        self.settings.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def testInvalidJsonIsNeverTouched(self):
        for bad in ['{"hooks": ', "[1, 2]", '{"hooks": []}', '{"hooks": {"Stop": {"x": 1}}}',
                    '{"permissions": []}', '{"permissions": {"additionalDirectories": "D:/x"}}', b"\xff\xfe{"]:
            self.writeSettings(bad)
            before = self.settings.read_bytes()
            link.link(self.project, self.brain, None)
            self.assertEqual(self.settings.read_bytes(), before, bad)
            self.assertFalse(link.backupPath(self.settings).exists())
            self.assertTrue((self.project / ".codex" / "hooks.json").is_file())  # other agents still linked
            link.unlink(self.project, self.brain)
            self.assertEqual(self.settings.read_bytes(), before, bad)
            self.assertIn(str(self.project), json.loads(link.LINKS_FILE.read_text()))  # not fully unlinked
            self.settings.unlink()
            link.unlink(self.project, self.brain)
        self.assertFalse(link.LINKS_FILE.exists())

    def testSkipMessage(self):
        self.writeSettings('{"hooks": ')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            link.link(self.project, self.brain, None, ["claude"])
        self.assertIn("skipped claude: .claude/settings.local.json is not valid JSON; not changed", out.getvalue())
        self.assertIn("nothing linked", out.getvalue())

    def testUserEntriesKeepOrderAndOursKeepPlace(self):
        user1 = {"hooks": [{"type": "command", "command": "echo first"}]}
        user2 = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo second"}]}
        self.writeSettings(json.dumps({"model": "opus", "hooks": {"Stop": [user1]}, "env": {"A": "1"}}))
        link.link(self.project, self.brain, None, ["claude"])
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        data["hooks"]["Stop"].append(user2)  # the user adds an entry after ours
        self.writeSettings(json.dumps(data, indent=4))
        link.link(self.project, self.brain, "renamed", ["claude"])
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(list(data), ["model", "hooks", "env", "permissions"])
        stop = data["hooks"]["Stop"]
        self.assertEqual(stop[0], user1)
        self.assertTrue(link.isOurs(stop[1]["hooks"][0]["command"], self.brain))
        self.assertEqual(stop[2], user2)
        self.assertIn('    "model"', self.settings.read_text(encoding="utf-8"))  # the file's own indent
        link.unlink(self.project, self.brain)
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8")),
                         {"model": "opus", "hooks": {"Stop": [user1, user2]}, "env": {"A": "1"}})

    def testMixedGroupKeepsUserHandler(self):
        ours = link.hookCommands(self.brain, "myApp")["Stop"]
        group = {"hooks": [{"type": "command", "command": "echo mine"}, {"type": "command", "command": ours}]}
        self.writeSettings(json.dumps({"hooks": {"Stop": [group]}}))
        link.unlink(self.project, self.brain)
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8")),
                         {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}})

    @unittest.skipUnless(os.name == "nt", "Windows only: paths without case")
    def testOursFoundWithOtherCaseAndSlashes(self):
        old = f'python -I "{self.brain.as_posix()}/.brain/hooks/stop.py"'  # as until 0.24.1, edited by hand
        variant = old.replace("/", "\\").upper().replace("PYTHON -I", "python -I")
        self.assertTrue(link.isOurs(variant, self.brain))
        self.assertFalse(link.isOurs(old.replace("brain/.brain", "brain2/.brain"), self.brain))
        self.assertFalse(link.isOurs(5, self.brain))
        self.writeSettings(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": variant}]}]},
                                       "permissions": {"additionalDirectories": [str(self.brain).upper()]}}))
        link.link(self.project, self.brain, None, ["claude"])
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(len(data["hooks"]["Stop"]), 1)
        self.assertEqual(len(data["permissions"]["additionalDirectories"]), 1)

    def testNoChangeNoWrite(self):
        link.link(self.project, self.brain, None, ["claude"])
        stamp = 1000000000
        os.utime(self.settings, (stamp, stamp))
        link.link(self.project, self.brain, None, ["claude"])
        self.assertEqual(self.settings.stat().st_mtime, stamp)
        self.assertFalse(link.backupPath(self.settings).exists())  # only our entries: no backup

    def testBackupBeforeChangingUserFile(self):
        self.writeSettings('{"model": "opus"}')
        link.link(self.project, self.brain, None, ["claude"])
        bak = link.backupPath(self.settings)
        self.assertEqual(bak.read_text(encoding="utf-8"), '{"model": "opus"}')
        linked = self.settings.read_bytes()
        link.link(self.project, self.brain, "other", ["claude"])
        self.assertEqual(bak.read_text(encoding="utf-8"), '{"model": "opus"}')  # only brain wrote since: still the user's own file
        self.writeSettings(linked.replace(b"opus", b"mine"))
        link.link(self.project, self.brain, "third", ["claude"])
        self.assertEqual(bak.read_text(encoding="utf-8"), '{"model": "opus"}')  # never over it with a file that has brain's hooks
        self.assertEqual(sorted(p.name for p in self.settings.parent.iterdir()),
                         ["settings.local.json", "settings.local.json.bak"])

    def testJsonCrlfAndBomKept(self):
        self.writeSettings(b'\xef\xbb\xbf{\r\n  "model": "opus"\r\n}\r\n')
        link.link(self.project, self.brain, None, ["claude"])
        data = self.settings.read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))

    def testAgyKeyThatIsNotBrainsIsSkipped(self):
        other = {"brain": {"Stop": [{"type": "command", "command": "npm run brain"}]}}
        agy = self.project / ".agents" / "hooks.json"
        agy.parent.mkdir()
        agy.write_text(json.dumps(other), encoding="utf-8")
        link.link(self.project, self.brain, None, ["antigravity"])
        self.assertEqual(json.loads(agy.read_text(encoding="utf-8")), other)
        link.unlink(self.project, self.brain)
        self.assertEqual(json.loads(agy.read_text(encoding="utf-8")), other)

    # ---- one project, one brain ----

    def hookTexts(self):
        return "".join(f.read_text(encoding="utf-8") for f in sorted(self.project.rglob("*")) if f.is_file() and f.suffix != ".bak")

    def testLinkingToAnotherBrainMovesTheProject(self):
        other = Path(self.tmp.name) / "otherBrain"
        (other / "memory").mkdir(parents=True)
        for forget in (False, True):  # also when links.json is lost (it is disposable) or the brain was moved
            link.link(self.project, other, None)
            if forget:
                link.LINKS_FILE.unlink()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                link.link(self.project, self.brain, None)
            self.assertIn("otherBrain", out.getvalue())
            self.assertNotIn("otherBrain", self.hookTexts())
            self.assertEqual(len(self.commands()), 5)
            self.assertEqual(link.loadLinks()[str(self.project)]["brain"], str(self.brain))
            link.unlink(self.project, self.brain)
            self.assertEqual(list(self.project.iterdir()), [], forget)

    def testUnlinkOfTheFirstBrainLeavesTheSecond(self):  # links made before 0.26.0: both brains' hooks in one file
        other = Path(self.tmp.name) / "otherBrain"
        (other / "memory").mkdir(parents=True)
        (other / "AGENTS.md").write_text("x")
        link.link(self.project, self.brain, None, ["claude"])
        both = json.loads(self.settings.read_text(encoding="utf-8"))
        for event, groups in link.claudeGroups(other, "myApp").items():
            both["hooks"][event] += groups
        both["permissions"]["additionalDirectories"].append(other.as_posix())
        self.settings.write_text(json.dumps(both), encoding="utf-8")
        links = link.loadLinks()
        links[str(self.project)] = {"brain": str(other), "name": "myApp", "agents": ["claude"]}
        link.LINKS_FILE.write_text(json.dumps(links), encoding="utf-8")
        self.assertEqual(link.linksOf(self.brain), {})
        self.assertEqual(link.projectsOf(self.brain), [str(self.project)])  # brain delete finds it
        self.assertTrue(link.unlink(self.project, self.brain))
        self.assertEqual({hookFile.brainOf(c) for c in self.commands()}, {other})
        self.assertNotIn(f'"{self.brain.as_posix()}"', self.hookTexts())
        self.assertEqual(link.loadLinks()[str(self.project)]["brain"], str(other))

    def testLinkAgainAfterTheBrainMovedKeepsTheName(self):
        link.link(self.project, self.brain, "shop", ["claude"])
        new = self.brain.with_name("movedBrain")
        self.brain.rename(new)
        link.link(self.project, new, None)
        self.assertEqual(link.loadLinks()[str(self.project)]["name"], "shop")
        self.assertIn("'--project','shop'", self.hookTexts().replace(" ", ""))

    def testUnlinkAfterTheBrainMoved(self):
        self.writeSettings('{"model": "opus"}')
        link.link(self.project, self.brain, None)
        new = self.brain.with_name("movedBrain")
        self.brain.rename(new)
        d = doctor.Doctor(new, False, date.today())
        doctor.checkLinks(d)
        self.assertTrue(any(str(self.project) in text and "not there any more" in text for text in (i["message"] for i in d.items)), d.items)
        self.assertEqual(link.projectsOf(new), [str(self.project)])  # brain delete takes it out too
        self.assertTrue(link.unlink(self.project, new))
        self.assertEqual({p.relative_to(self.project).as_posix(): p.read_text() for p in self.project.rglob("*") if p.is_file()},
                         {".claude/settings.local.json": '{"model": "opus"}'})
        self.assertEqual(link.loadLinks(), {})

    # ---- unlink gives the files back byte for byte ----

    ODD_FILES = {".claude/settings.local.json": [b'{"model":"opus" ,"hooks":{}}', b"{}", b"", b" \r\n", b'\xef\xbb\xbf{\r\n\t"a": [ 1,2 ]\r\n}',
                                                 b'{"hooks": {"Stop": []}, "permissions": {"additionalDirectories": []}}'],
                 ".codex/hooks.json": [b'{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo \xc3\xa7"}]}]}}\n\n'],
                 ".codex/config.toml": [b'model = "x"', b"", b"\n\n", b'model = "x"\r\n\r\n\r\n', b"[sandbox_workspace_write]\n"],
                 ".agents/hooks.json": [b'{ "lint" : {} }', b'{"brain": {}}']}

    def testUnlinkGivesTheSameBytes(self):
        for n in range(max(map(len, self.ODD_FILES.values()))):
            files = {rel: texts[n % len(texts)] for rel, texts in self.ODD_FILES.items()}
            for relink in (False, True):
                with self.subTest(n=n, relink=relink):
                    for rel, data in files.items():
                        (self.project / rel).parent.mkdir(exist_ok=True)
                        (self.project / rel).write_bytes(data)
                    link.link(self.project, self.brain, None)
                    if relink:
                        link.link(self.project, self.brain, "renamed")
                    self.assertTrue(link.unlink(self.project, self.brain))
                    self.assertEqual({f.relative_to(self.project).as_posix(): f.read_bytes() for f in self.project.rglob("*") if f.is_file()}, files)

    def testFeatureHooksComeAndGo(self):
        """brain feature on notify: one more event in the linked project's files; off: as before, the user's own hooks untouched."""
        from core import features  # noqa: PLC0415
        for agent, event in (("claude", "Notification"), ("codex", "PermissionRequest")):
            rel = link.FILES[agent][0]
            with self.subTest(agent):
                link.link(self.project, self.brain, None, [agent])
                f = self.project / rel
                data = json.loads(f.read_text("utf-8"))
                own = f'python "{self.brain.as_posix()}/.brain/brain.py" sync now'  # the user's own, with a script of this brain
                data["hooks"][event] = [{"hooks": [{"type": "command", "command": "echo mine"}, {"type": "command", "command": own}]}, {"matcher": "x"}]
                f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
                before = json.loads(f.read_text("utf-8"))
                (self.brain / "settings.json").write_text('{"features": {"notify": true}}', encoding="utf-8")
                self.assertEqual(features.on(self.brain), ["notify", "panel"])
                for _ in range(2):
                    link.followFeatures(self.brain)
                    now = json.loads(f.read_text("utf-8"))["hooks"][event]
                    self.assertEqual(sum("asks.py" in h["command"] for g in now for h in g.get("hooks", [])), 1)
                    self.assertEqual(now[:2], before["hooks"][event])
                self.assertEqual([p for p in link.addNewHooks(self.project, self.brain, "x", {agent: []})], [[], []])
                (self.brain / "settings.json").write_text("{}", encoding="utf-8")
                link.followFeatures(self.brain)
                self.assertEqual(json.loads(f.read_text("utf-8")), before)

    def testFeaturesFollowWhatCanBeRead(self):
        """settings.json held by another program is not "off"; a project that cannot be changed is tried again, and the others go on."""
        from core import features, settings  # noqa: PLC0415
        link.link(self.project, self.brain, None, ["claude"])
        gone = self.project.parent / "gone"
        gone.mkdir()
        link.link(gone, self.brain, None, ["claude"])
        gone.rename(gone.with_name("away"))
        asks = lambda p: "asks.py" in (p / link.FILES["claude"][0]).read_text("utf-8")  # noqa: E731
        self.assertEqual(features.switch(self.brain, "notify", True), [str(gone)])
        self.assertTrue(asks(self.project))
        whole = (self.brain / "settings.json").read_bytes()
        (self.brain / "settings.json").write_bytes(b"<<<<<<< x\n" + whole)
        features.follow(self.brain)
        self.assertTrue(asks(self.project))
        with self.assertRaises(settings.SettingsError):
            settings.put(self.brain, "title", "x")
        (self.brain / "settings.json").write_bytes(whole)
        gone.with_name("away").rename(gone)
        features.follow(self.brain)
        self.assertFalse(asks(gone))  # not looked at again at once
        with unittest.mock.patch.object(features, "AGAIN", 0):
            self.assertEqual(features.follow(self.brain), [])
        self.assertTrue(asks(gone))
        self.assertEqual(features.switch(self.brain, "notify", False), [])
        self.assertFalse(asks(self.project) or asks(gone) or features.followed(self.brain).exists())

    def testUnlinkKeepsEmptyFoldersOfTheUser(self):
        (self.project / ".claude").mkdir()
        link.link(self.project, self.brain, None)
        link.unlink(self.project, self.brain)
        self.assertEqual([p.name for p in self.project.iterdir()], [".claude"])

    def testUnlinkKeepsWhatTheUserChangedSince(self):
        self.writeSettings('{\n   "model": "opus"\n}')
        link.link(self.project, self.brain, None, ["claude"])
        self.writeSettings(self.settings.read_text(encoding="utf-8").replace('"opus"', '"fable",\n   "mine": [1,2]'))
        link.unlink(self.project, self.brain)
        self.assertEqual(self.settings.read_text(encoding="utf-8"), '{\n   "model": "fable",\n   "mine": [1,2]\n}')

    def testExcludeWithoutLastLineEnd(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        exclude = self.project / ".git" / "info" / "exclude"
        with unittest.mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name, "HOME": self.tmp.name, "USERPROFILE": self.tmp.name}):
            for text in (b"*.log", b"", b"\n\n", b"caf\xe9.txt\n", b"a\r\nb"):
                exclude.write_bytes(text)
                link.link(self.project, self.brain, None)
                self.assertTrue(link.gitIgnored(self.project), text)
                link.unlink(self.project, self.brain)
                self.assertEqual(exclude.read_bytes(), text)

    # ---- old links ----

    def testRefreshBringsOldLinksUpToDate(self):  # until 0.24.1 a missing brain blocked the agent (exit 2)
        runtime = f"{self.brain.as_posix()}/.brain"
        old = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": f'python -I "{runtime}/hooks/stop.py"'},
                                             {"type": "command", "command": f'python "{runtime}/brain.py" sync now'}]}]}}
        (self.brain / ".brain").mkdir()
        (self.brain / ".brain" / "brain.py").write_text("")
        self.writeSettings(json.dumps(old))
        link.LINKS_FILE.parent.mkdir(parents=True)
        link.LINKS_FILE.write_text(json.dumps({str(self.project): {"brain": str(self.brain), "name": "myApp", "agents": ["claude"]},
                                               str(self.project / "gone"): {"brain": str(self.brain), "name": "x"}}))
        self.assertEqual(len(link.refresh(self.brain)), 1)
        self.assertEqual(self.commands(), [link.hookCommands(self.brain, "myApp")["Stop"], f'python "{runtime}/brain.py" sync now'])
        self.assertEqual(link.refresh(self.brain), [])

    def testCodexInvalidHooksLeavesTomlAlone(self):
        (self.project / ".codex").mkdir()
        (self.project / ".codex" / "hooks.json").write_text("{broken", encoding="utf-8")
        link.link(self.project, self.brain, None, ["codex"])
        self.assertFalse((self.project / ".codex" / "config.toml").exists())
        self.assertEqual((self.project / ".codex" / "hooks.json").read_text(encoding="utf-8"), "{broken")

    def testRefusedFolders(self):
        home = Path(self.tmp.name) / "home"
        home.mkdir()
        self.assertIsNone(link.refused(self.project, self.brain, home))
        self.assertIn("root", link.refused(Path(self.project.anchor), self.brain, home))
        self.assertIn("home", link.refused(home, self.brain, home))
        self.assertIn("brain itself", link.refused(self.brain, self.brain, home))
        self.assertIn("inside the brain", link.refused(self.brain / "memory", self.brain, home))
        self.assertIn("holds the brain", link.refused(self.brain.parent, self.brain, home))
        r = run("link", str(self.brain.parent), "--brain", str(self.brain), data=str(Path(self.tmp.name) / "d"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("holds the brain", r.stderr)
        self.assertFalse((self.brain.parent / ".claude").exists())

    def testDoctorFixRewriteSkipsInvalidJson(self):
        self.writeSettings('{"hooks": ')
        self.assertEqual(link.rewriteHooks(self.project, self.brain, "myApp", ["claude", "codex"]), [])  # nothing to fix
        self.assertEqual(self.settings.read_text(encoding="utf-8"), '{"hooks": ')

    def testBrokenLinksListIsDisposable(self):
        link.LINKS_FILE.parent.mkdir(parents=True)
        link.LINKS_FILE.write_text("[broken", encoding="utf-8")
        link.link(self.project, self.brain, None, ["claude"])
        self.assertIn(str(self.project), json.loads(link.LINKS_FILE.read_text()))

    def testContextLinkedMode(self):
        (self.brain / "projects" / "myApp").mkdir(parents=True)
        (self.brain / "projects" / "myApp" / "myApp.md").write_text("uses Flutter", encoding="utf-8")
        out = context.build(self.brain, datetime(2026, 12, 6, 12, 0), project="myApp")
        self.assertIn("## Linked project: myApp", out)
        self.assertIn("uses Flutter", out)
        self.assertIn(".claude/skills/brain-", out)
        self.assertIn("project note myApp.md", out)
        self.assertEqual(out.count("/.brain/README.md"), 1)  # "what can you do": the brain's AGENTS.md says it only there
        self.assertIn(f"{self.brain.as_posix()}/.brain/README.md", out)
        self.assertNotIn("Linked project", context.build(self.brain, datetime(2026, 12, 6, 12, 0)))

    def testProjectPutAwayOnAnotherComputer(self):
        """Sync took projects/<p>/ away; the folder linked here went on writing there, and the project was born again."""
        def head() -> str:
            return context.build(self.brain, datetime(2026, 12, 6, 12, 0), project="myApp")
        note = self.brain / "projects" / "myApp" / "myApp.md"
        with contextlib.redirect_stdout(io.StringIO()):
            link.link(self.project, self.brain, None, ["claude"])
        self.assertNotIn("put away", head())  # linked a moment ago: no notes yet
        for where, folder in (("archive", "archive/myApp"), ("trash", None)):
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text("uses Flutter", encoding="utf-8")
            self.assertNotIn("put away", head())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(link.moveProject(self.brain, "myApp", where))
            folder = folder or next((self.brain / "trash").glob("*/projects/myApp")).relative_to(self.brain).as_posix()
            note.parent.mkdir()  # git leaves the empty folder
            self.assertEqual(link.putAway(self.brain, "MYAPP"), folder)
            out = head()
            self.assertIn("## Linked project: myApp (put away)\n", out)
            self.assertIn(f"its notes are in {folder}/ there", out)
            self.assertNotIn("Save there on your own", out)
            self.assertIn("/.brain/README.md", out)
            d = doctor.Doctor(self.brain, True, date(2026, 12, 6))
            d.current = "links"
            doctor.checkLinks(d)
            self.assertTrue([i for i in d.items if i["level"] == "remind" and f"put away ({folder}/)" in i["message"]], d.items)
            with contextlib.redirect_stdout(io.StringIO()) as said:
                link.listLinks(self.brain)
            self.assertIn(f"[put away: {folder}/]", said.getvalue())
            note.parent.rmdir()
            (self.brain / folder).rename(note.parent)  # going on
            self.assertIn("uses Flutter", head())
        single = self.brain / "trash" / "2026-12-06-1000" / "projects" / "myApp" / "idea.md"  # one note of it in the trash
        single.parent.mkdir(parents=True)
        note.rename(single)
        for stamp in ("2026-12-06-1100-undo", "2026-12-06-1100-replaced"):  # brain undo took it back: not the user
            old = self.brain / "trash" / stamp / "projects" / "myApp" / "myApp.md"
            old.parent.mkdir(parents=True)
            old.write_text("x", encoding="utf-8")
        self.assertIsNone(link.putAway(self.brain, "myApp"))

    def testCliNeedsBrainFromDev(self):
        r = subprocess.run([sys.executable, str(ROOT / "runtime" / "brain.py"), "link", str(self.project)],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--brain", r.stderr)


    # ---- review 4 ----

    def testRewriteOnlyOursAndExcludesBackup(self):  # risk 15, bug 2
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        old = f'python "{self.brain.as_posix()}/.brain/context.py" --project "myApp"'
        self.writeSettings(json.dumps({"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": "echo mine"}, {"type": "command", "command": old}]}]}}))
        self.assertEqual(link.rewriteHooks(self.project, self.brain, "myApp", ["claude"], dry=True), ["claude"])
        self.assertEqual(link.rewriteHooks(self.project, self.brain, "myApp", ["claude"]), ["claude"])
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(list(data), ["hooks"])
        self.assertEqual(list(data["hooks"]), ["SessionStart"])
        exclude = (self.project / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertIn(".claude/settings.local.json.bak", exclude)
        self.assertEqual(link.rewriteHooks(self.project, self.brain, "myApp", ["claude"]), [])  # nothing left

    def testCodexDottedSandboxKeyIsNotDuplicated(self):  # risk 16
        toml = self.project / ".codex" / "config.toml"
        for own in ('sandbox_workspace_write.writable_roots = ["D:/x"]\n',
                    'sandbox_workspace_write = { writable_roots = ["D:/x"] }\n',
                    '[sandbox_workspace_write.extra]\nx = 1\n'):
            toml.parent.mkdir(exist_ok=True)
            toml.write_bytes(own.encode())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                link.link(self.project, self.brain, None, ["codex"])
            self.assertEqual(toml.read_bytes().decode(), own)
            self.assertIn("already has [sandbox_workspace_write]", out.getvalue())

    def testHomeInOtherSpellingIsRefused(self):  # nit 17: compared by file id too
        home = Path(self.tmp.name) / "home"
        home.mkdir()
        other = Path(self.tmp.name) / "homeOtherSpelling"
        other.mkdir()
        self.assertIsNone(link.refused(other, self.brain, home))
        with unittest.mock.patch.object(link.os.path, "samefile", side_effect=lambda a, b: True):
            self.assertIn("home", link.refused(other, self.brain, home))

    def testUnquotedCommandIsNotStale(self):  # nit 18
        cmd = f"python -I {self.brain.as_posix()}/.brain/hooks/stop.py --x"
        (self.brain / ".brain" / "hooks").mkdir(parents=True)
        (self.brain / ".brain" / "hooks" / "stop.py").write_text("")
        self.writeSettings(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": cmd}]}]}}))
        self.assertEqual(link.staleFound(self.project, self.brain), [])

    def testLoadLinksShapes(self):  # bug 3
        link.LINKS_FILE.parent.mkdir(parents=True)
        for text in ("{bad", "[1, 2]", '"x"', '{"p": 5}', '{"p": {"brain": 123}}'):
            link.LINKS_FILE.write_text(text, encoding="utf-8")
            self.assertEqual(link.loadLinks(), {}, text)
        link.LINKS_FILE.write_text(json.dumps({"p": {"brain": str(self.brain)}, "q": {"brain": "elsewhere"}}))
        self.assertEqual(list(link.linksOf(self.brain)), ["p"])

if __name__ == "__main__":
    unittest.main()
