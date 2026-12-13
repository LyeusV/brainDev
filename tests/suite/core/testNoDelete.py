import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from tests import helpers  # noqa: F401

from capture import capture  # noqa: E402

RUNTIME = helpers.RUNTIME
DELETE = re.compile(r"(?<!links)\.(unlink|rmtree|rmdir)\(|\bos\.remove\(")
# Files that may delete, and why. Everything else in runtime/ must never delete.
ALLOW = {
    "trash/trash.py": "trash empty (user command)",
    "install/deploy.py": "deploy's own files, __pycache__, trial copy",
    "install/rollback.py": "undo of deploy: its own files",
    "install/update.py": "old backups of the system files",
    "core/fsUtil.py": "own temp file after a failed atomic write",
    "memory/cardReminder.py": "old session state files in %LOCALAPPDATA%",
    "clients/link.py": "files that brain link added to project folders and links.json",
    "capture/hotkey.py": "the hotkey shortcut file",
}


def sources():
    return {p.relative_to(RUNTIME).as_posix(): p.read_text(encoding="utf-8") for p in RUNTIME.rglob("*.py")}


class TestNoDelete(unittest.TestCase):
    def testOnlyAllowlistedFilesDelete(self):
        found = {rel for rel, text in sources().items() if DELETE.search(text)}
        self.assertEqual(found - set(ALLOW), set(), "delete call outside the allowlist: notes go to brain trash")

    def testAllowlistHasNoStaleEntries(self):
        found = {rel for rel, text in sources().items() if DELETE.search(text)}
        self.assertEqual(set(ALLOW) - found, set())

    def testNoShellUse(self):
        for rel, text in sources().items():
            self.assertNotIn("shell=True", text, rel)
            self.assertNotIn("os.system(", text, rel)
            self.assertNotIn("os.popen(", text, rel)
            self.assertIsNone(re.search(r"subprocess\.\w+\(\s*f?[\"']", text), f"{rel}: command must be an argv list")

    def testGitPathsAfterDoubleDash(self):
        text = (RUNTIME / "clients" / "link.py").read_text(encoding="utf-8")
        for call in re.findall(r"git\(project,[^\n]*", text):
            if "rel." in call:
                self.assertIn('"--", rel', call)

    def testCaptureNeverCallsAShellWithUserText(self):
        evil = "https://x.test/a & calc.exe | del *"
        for value in [evil, "text; rm -rf / && echo $(whoami) `id`"]:
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(subprocess, "run") as run, \
                    mock.patch.object(capture, "fetchTitle", return_value="t"):
                capture.capture(Path(tmp), value)
                for call in run.call_args_list:
                    self.assertNotIn(value, " ".join(map(str, call.args[0])))

    def testCaptureCardsAreUntrusted(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(capture, "fetchTitle", return_value="t"):
            brain = Path(tmp)
            for value in ["https://example.com/p", "some text"]:
                out = capture.capture(brain, value)
                rel = out.split(": ", 1)[1]
                self.assertIn("\ntrust: untrusted\n", (brain / rel).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
