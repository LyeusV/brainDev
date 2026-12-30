import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from tests import helpers  # noqa: F401

from capture import capture  # noqa: E402

RUNTIME = helpers.RUNTIME
# (?<!links): brain.py calls `links.unlink(project, brain)`, the `brain unlink` command (a function, not a delete)
DELETE = re.compile(r"(?<!links)\.(unlink|rmtree|rmdir)\(|\bos\.remove\(")
# Files that may delete: number of delete calls and why. Everything else in runtime/ must never delete;
# a new delete call in a listed file fails too until its count is raised here (review every new one).
ALLOW = {
    "trash/trash.py": (5, "trash empty (user command), the shown files on the web Trash screen (user, confirmed), empty trash folders, a "
                           "trashed plan item once its lines are back in the plan"),
    "install/deploy.py": (5, "__pycache__, empty runtime folders, trial copy, a rollback's own copy of the backup (.btRollback.tmp/)"),
    "install/swap.py": (1, "files deploy wrote that a version no longer has (changed ones are in trash/ before), an unchanged template"),
    "install/remove.py": (2, "brain delete: the whole brain, only after the user typed its name in a terminal"),
    "install/rollback.py": (4, "its own copy of the backup and list in .btRollback.tmp/, an empty trash folder it made (--all moves notes "
                               "to trash/)"),
    "install/update.py": (5, "old backups in %LOCALAPPDATA%, its own unpacked release folders and update mark there"),
    "core/fsUtil.py": (3, "own temp file after a failed or interrupted atomic write; unlink(): the one its callers here use"),
    "doctor/doctor.py": (1, "the trash copy it made of a note it could not repair after all (the note is as it was)"),
    "memory/cardReminder.py": (1, "old session state files in %LOCALAPPDATA%"),
    "memory/corrections.py": (1, "correction flags in %LOCALAPPDATA% once read (no note text in them)"),
    "clients/link.py": (4, "files that brain link added to project folders and links.json"),
    "capture/capture.py": (1, "an empty file it has just claimed, when filling it failed"),
    "capture/hotkey.py": (3, "the hotkey shortcut file (Startup) and its losable data files"),
    "memory/cards.py": (1, "a session card file once its text is in diary/ (unchanged since read)"),
    "sync/tree.py": (7, "a note another machine deleted or moved, only while it still has the text that is in git's history "
                        "(and the folder it leaves empty); its own list, index and incoming files in .git/brain/"),
    "sync/sync.py": (3, "its own temp file of a failed state write and unreadable settings in .git/brain/; a git "
                        "index.lock over 10 min or a half pack over an hour old (left by a killed git step, under the sync lock)"),
    "sync/guard.py": (1, "its own list of emptied trash in .git/brain/ once it is pushed"),
    "links/auto.py": (1, "its own empty mark that asks the running links pass for one more"),
    "sync/oldRebase.py": (2, "what 0.24 left in .git/brain/: its rebase marker, late edits once written back"),
    "host/windows.py": (1, "its own temp task XML in %LOCALAPPDATA%"),
    "host/linux.py": (1, "the systemd unit files of brain sync service off"),
    "sync/service.py": (3, "its own stop file in .git/brain/ (read once, left from an earlier stop, or withdrawn)"),
    "install/pathSetup.py": (3, "its own ~/.local/bin/brain symlink (brain path off, Linux/macOS), its own brain.exe (Windows; also by a "
                                "helper once it has ended)"),
    "web/control.py": (3, "its own running.json, launch files and empty state folders in %LOCALAPPDATA%"),
    "web/parts.py": (3, "the pieces of a file that is on its way, in %LOCALAPPDATA%: in its place now, wrong ones, or two weeks old"),
    "web/once.py": (1, "its own list of answered requests in the old form, once it is written in the new one (%LOCALAPPDATA%)"),
    "core/features.py": (2, "its own two small files in %LOCALAPPDATA% that say which parts are on, once none is"),
    "devices/connect.py": (1, "brain connect off: its own file with the service token in %LOCALAPPDATA%"),
    "notify/hook.py": (2, "its own old turn times in %LOCALAPPDATA%"),
    "notify/sender.py": (2, "its own notices in %LOCALAPPDATA% once sent, too old or switched off"),
    "agent/journal.py": (1, "agents from the phone: its own copy of a session in %LOCALAPPDATA%, taken off the list or 90 days old"),
    "agent/give.py": (1, "its own small files with the agents' questions in %LOCALAPPDATA%"),
    "agent/agy.py": (2, "Antigravity's own note of the tool brain gives it, when agents are switched off"),
    "agent/connector.py": (3, "its own stop file, an empty file with which brain sessions asked it to stop a session's work, and its copy of a "
                              "file that is in the chat now, in %LOCALAPPDATA%"),
    "agent/sessions.py": (1, "that empty file in %LOCALAPPDATA%, taken back when nobody answered it"),
    "agent/service.py": (1, "all it kept in %LOCALAPPDATA%, when it is switched off"),
    "agent/changes.py": (1, "its own folder for one turn in %LOCALAPPDATA%: the index and objects of the state before"),
    "agent/hub.py": (2, "the server's copies of sessions and sent files, outside the brain: taken off, too old, or switched off"),
    "context/recall.py": (1, "its own per-session recall state files in %LOCALAPPDATA% (old ones)"),
    "context/planNews.py": (1, "old session state files in the data folder"),
    "search/index.py": (1, "a broken or old-schema search index in %LOCALAPPDATA% (rebuilt from the notes)"),
    "undo/store.py": (3, "a broken undo file and old undo records in %LOCALAPPDATA%"),
    "undo/journal.py": (2, "empty folders: left when undo takes a new note out, or in the place of a file that comes back "
                           "(rmdir: never a file)"),
}
SUBPROCESS_ARG = re.compile(r"subprocess\.(?!CompletedProcess\()\w+\(\s*([^\s,)]+)")


def sources():
    return {p.relative_to(RUNTIME).as_posix(): p.read_text(encoding="utf-8") for p in RUNTIME.rglob("*.py")}


def deletes():
    return {rel: n for rel, text in sources().items() if (n := len(DELETE.findall(text)))}


class TestNoDelete(unittest.TestCase):
    def testOnlyAllowlistedFilesDelete(self):
        found = deletes()
        self.assertEqual(set(found) - set(ALLOW), set(), "delete call outside the allowlist: notes go to brain trash")
        for rel, n in found.items():
            self.assertLessEqual(n, ALLOW[rel][0], f"{rel}: new delete call; review it, then raise the count")

    def testAllowlistHasNoStaleEntries(self):
        found = deletes()
        self.assertEqual({rel: n for rel, (n, _) in ALLOW.items()}, found)

    def testNoShellUse(self):
        for rel, text in sources().items():
            self.assertNotIn("shell=True", text, rel)
            self.assertNotIn("os.system(", text, rel)
            self.assertNotIn("os.popen(", text, rel)
            for arg in SUBPROCESS_ARG.findall(text):  # a list literal, or a name assigned a list in the same file
                ok = arg.startswith("[") or re.search(rf"^\s*{re.escape(arg)} = \[", text, re.M)
                self.assertTrue(ok, f"{rel}: subprocess command {arg!r} must be an argv list")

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
