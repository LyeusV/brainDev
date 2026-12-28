"""tools/release.py: the text of a release is the version's part of CHANGELOG.md."""

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tests.helpers import ROOT

sys.path.insert(0, str(ROOT / "tools"))


@unittest.skipUnless((ROOT / "tools").is_dir(), "a deployed copy")
class TestRelease(unittest.TestCase):
    def testNotes(self):
        import release  # noqa: PLC0415
        text = "# Changelog\n\nintro\n\n## 1.2.10 (2026-01-02)\n\n- ten\n\n### More\n- x\n\n## 1.2.1 (2026-01-01)\n\n- one\n"
        self.assertEqual(release.notes("1.2.10", text), "- ten\n\n### More\n- x")
        self.assertEqual(release.notes("1.2.1", text), "- one")
        self.assertEqual(release.notes("1.2", text), "")
        text = "# Changelog\n\n## 1.3.0 (d)\n\nUpdate with it.\n\nNew:\n- c\n\n## 1.2.1 (d)\n\n- b\n\n## 1.2.0 (d)\n\n- a\n"
        self.assertEqual(release.since("1.2.0", "1.3.0", text), "Update with it.\n\n### 1.3.0\n\nNew:\n- c\n\n### 1.2.1\n\n- b")
        self.assertEqual(release.since("1.2.0", "1.2.1", text), "- b")
        self.assertEqual(release.since("", "1.3.0", text), "Update with it.\n\nNew:\n- c")

    def testThisVersionHasNotes(self):
        import release  # noqa: PLC0415
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertTrue(release.notes(version, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")), version)


    def testRefusedUntilGitHubIsGreenForThisCommit(self):
        """gh and git are stand-ins: nothing is asked or published."""
        import release  # noqa: PLC0415
        sha, run = "a" * 40, {"headSha": "a" * 40, "status": "completed", "conclusion": "success", "workflowName": release.WORKFLOW, "url": "u/1"}
        state = {"status --porcelain": "", "rev-list origin/main..HEAD": "", "rev-parse HEAD": sha, "tag --list v9.9.9": ""}
        answer = {}

        def gh(cmd, **kw):
            self.assertEqual(cmd[:3], ["gh", "run", "list"])
            self.assertEqual(cmd[cmd.index("--commit") + 1], sha)
            if isinstance(answer["now"], Exception):
                raise answer["now"]
            return subprocess.CompletedProcess(cmd, 0 if answer["now"] is not None else 1, json.dumps(answer["now"]), "not logged in")

        def problems():
            with mock.patch.object(release, "git", lambda *a: state.get(" ".join(a), "")), mock.patch.object(release.subprocess, "run", gh), \
                    mock.patch.object(release, "notes", return_value="- x"), mock.patch.object(release.updateCheck, "check", return_value=[]):
                return " ".join(release.problems("9.9.9"))
        for now, text in (([run], ""), ([], "no test run"), ([{**run, "headSha": "b" * 40}], "no test run"), ({}, "gh could not"),
                          ([{**run, "status": "in_progress", "conclusion": ""}], "still run"), ([{**run, "status": "queued"}, run], "still run"),
                          ([{**run, "conclusion": "failure"}], "are red"), ([{**run, "conclusion": "cancelled"}], "are red"),
                          ([run, {**run, "conclusion": "failure"}], ""),  # an older run of the same commit was red
                          ([run, {**run, "workflowName": "web", "conclusion": "failure"}], "are red"),
                          ([{**run, "workflowName": "web"}], "no test run"), (None, "not logged in"), (FileNotFoundError("gh"), "is gh installed")):
            answer["now"] = now
            self.assertIn(text, problems()) if text else self.assertEqual(problems(), "")
        self.assertIn(f"name: {release.WORKFLOW}\n", (ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8"))
        answer["now"] = [run]
        for what, text in (("status --porcelain", "uncommitted"), ("rev-list origin/main..HEAD", "not pushed"), ("tag --list v9.9.9", "published already")):
            with mock.patch.dict(state, {what: "x"}):
                self.assertIn(text, problems())

    def testPublishStopsAtAProblem(self):
        code = ("import runpy, subprocess, sys; sys.argv = ['release.py', '--publish']\n"
                "real = subprocess.run\n"
                "def run(cmd, **kw):\n"
                "    assert cmd[0] != 'gh' or cmd[1:3] == ['run', 'list'], cmd\n"
                "    if cmd[0] == 'gh' or 'fetch' in cmd: return subprocess.CompletedProcess(cmd, 0, '[]', '')\n"
                "    return subprocess.CompletedProcess(cmd, 0, {'show': '0.0.0', 'rev-parse': 'c' * 40}.get(cmd[3], ''), '')\n"
                "subprocess.run = run\n"
                "import pathlib; pathlib.Path.read_text = lambda *a, **k: '## 0.0.0\\n- x'\n"
                f"sys.path.insert(0, {str(ROOT / 'tools')!r}); runpy.run_path({str(ROOT / 'tools' / 'release.py')!r}, run_name='__main__')")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("error: GitHub has no test run of ccccccc", r.stderr)

    @unittest.skipUnless((ROOT / ".git").exists(), "no git history")
    def testZipName(self):
        import release  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as tmp:
            file = release.pack("1.2.3", Path(tmp))
            self.assertEqual(file.name, "LyeusV-brainDev-1.2.3.zip")
            with zipfile.ZipFile(file) as z:
                names = z.namelist()
        self.assertEqual({n.split("/")[0] for n in names}, {"LyeusV-brainDev-1.2.3"})
        self.assertIn("LyeusV-brainDev-1.2.3/runtime/brain.py", names)


if __name__ == "__main__":
    unittest.main()
