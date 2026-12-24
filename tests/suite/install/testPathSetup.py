"""brain path: the PATH text, and brain.exe. The registry is never touched in tests (a stand-in for winreg)."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from tests import helpers  # noqa: F401

from install import pathSetup  # noqa: E402

ENTRY = r"C:\LyeusV\brain\.brain"
BASE = r"C:\a;%USERPROFILE%\bin;;C:\b\\"  # empty entry and trailing backslash must survive


class TestPathSetup(unittest.TestCase):
    def testAddKeepsRestExactly(self):
        self.assertEqual(pathSetup.withEntry(BASE, ENTRY), BASE + ";" + ENTRY)
        self.assertEqual(pathSetup.withEntry("C:\\a;", ENTRY), "C:\\a;" + ENTRY)

    def testAddTwiceNoDuplicate(self):
        once = pathSetup.withEntry(BASE, ENTRY)
        self.assertEqual(pathSetup.withEntry(once, ENTRY.lower() + "\\"), once)

    def testRemoveRestoresExactly(self):
        self.assertEqual(pathSetup.withoutEntry(pathSetup.withEntry(BASE, ENTRY), ENTRY), BASE)
        middle = "C:\\a;" + ENTRY + ";C:\\b"
        self.assertEqual(pathSetup.withoutEntry(middle, ENTRY), "C:\\a;C:\\b")

    def testEmpty(self):
        self.assertEqual(pathSetup.withEntry("", ENTRY), ENTRY)
        self.assertEqual(pathSetup.withoutEntry(ENTRY, ENTRY), "")


ECHO = """import json, sys
if sys.argv[1:] != ["--help"]:
    print(json.dumps(sys.argv[1:]))
    sys.exit(7)
"""


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class TestExe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.runtime = Path(self.tmp.name).resolve() / "a b & c's \u015f" / ".brain"
        self.runtime.mkdir(parents=True)
        (self.runtime / "brain.py").write_text(ECHO)
        shutil.copy(helpers.RUNTIME / "brain.cmd", self.runtime / "brain.cmd")
        others = [p for p in os.environ["PATH"].split(";") if not p.rstrip("\\").endswith(".brain")]  # never a real brain of this computer
        self.env = {**os.environ, "PATH": ";".join([str(self.runtime), *others])}

    def testArgumentsReachBrainAsTyped(self):
        self.assertTrue(pathSetup.makeExe(self.runtime))
        values = ["https://x/?a=1&whoami", "a|b", "a>outFile", "a^b", "%PATH%", "--note=a&b", "100% sure", "it's", "$HOME `x`", "(x);{y}",
                  "\u011f\u0131\u015f", "!x!", "*.md", "a b"]
        lines = "\n".join(f"brain capture '{v.replace(chr(39), chr(39) * 2)}' last; \"exit $LASTEXITCODE\"" for v in values)
        for shell in filter(shutil.which, ("powershell", "pwsh")):
            script = Path(self.tmp.name) / "try.ps1"
            script.write_text(lines, encoding="utf-8-sig")
            r = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], cwd=self.tmp.name, env=self.env,
                               capture_output=True, text=True, encoding="utf-8")
            out = r.stdout.splitlines()
            self.assertEqual([json.loads(x)[1:] for x in out[::2]], [[v, "last"] for v in values], (shell, r.stderr))
            self.assertEqual(set(out[1::2]), {"exit 7"}, shell)
        for v in (v for v in values if "%" not in v):  # cmd itself puts the value of %PATH% in
            r = subprocess.run(f'cmd /d /s /c "brain capture "{v}" last"', cwd=self.tmp.name, env=self.env, capture_output=True, text=True)
            self.assertEqual((json.loads(r.stdout), r.returncode), (["capture", v, "last"], 7))
        self.assertFalse((Path(self.tmp.name) / "outFile").exists())

    def testWhereItMayNotRunTheCmdStays(self):
        for broken in (mock.patch.object(pathSetup, "starter", return_value=None), mock.patch.object(pathSetup, "starter", return_value=b"MZ")):
            with broken:
                self.assertFalse(pathSetup.makeExe(self.runtime))
            self.assertFalse((self.runtime / pathSetup.EXE).exists())

    def testRemovedAlsoWhileItRuns(self):
        code = (f"import sys\nif sys.argv[1:] != ['--help']:\n    sys.path.insert(0, {str(helpers.RUNTIME)!r})\n    from pathlib import Path\n"
                "    from install import pathSetup\n    pathSetup.removeExe(Path(__file__).parent)\n")
        (self.runtime / "brain.py").write_text(code)
        self.assertTrue(pathSetup.makeExe(self.runtime))
        r = subprocess.run([str(self.runtime / pathSetup.EXE), "x"], capture_output=True, text=True, env={**self.env, "TEMP": self.tmp.name})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.runtime / pathSetup.EXE).exists())
        end = time.monotonic() + 20
        while (left := [f for f in Path(self.tmp.name).rglob("*Brain*.tmp")]) and time.monotonic() < end:
            time.sleep(0.2)
        self.assertEqual(left, [])

    def testMadeAnewWhenItsPythonIsGoneOrItIsOld(self):
        exe = self.runtime / pathSetup.EXE
        with mock.patch.object(pathSetup, "python", return_value=str(self.runtime / "gone/python.exe")):
            self.assertFalse(pathSetup.makeExe(self.runtime))  # it does not start: brain.cmd stays
        self.assertFalse(exe.exists())
        self.assertTrue(pathSetup.makeExe(self.runtime))
        good = exe.read_bytes()
        shebang = f'#!"{pathSetup.python()}"'.encode()
        self.assertEqual(good.count(shebang), 1)
        for old in (b"#!/usr/bin/env python", b'#!"C:\\no such\\python.exe"'):  # 0.26 to 0.27.0; a Python that was removed
            for made in (pathSetup.heal, pathSetup.refresh):  # at session start; after an update
                exe.write_bytes(good.replace(shebang, old))
                made(self.runtime)
                self.assertEqual((exe.read_bytes().count(shebang), exe.read_bytes().count(old)), (1, 0))  # the zip in it holds the time
        before = exe.stat().st_mtime_ns
        pathSetup.heal(self.runtime)
        self.assertEqual(exe.stat().st_mtime_ns, before)  # a good one is left alone

    def testOnOffAndUpdate(self):
        store = {"Path": (r"C:\a", 2)}
        key = contextlib.nullcontext()
        reg = mock.Mock(QueryValueEx=lambda k, name: store[name], SetValueEx=lambda k, name, z, kind, v: store.update({name: (v, kind)}),
                        OpenKey=lambda *a: key)
        exe = self.runtime / pathSetup.EXE
        with mock.patch.object(pathSetup, "_registry", return_value=(reg, key)), mock.patch.object(pathSetup, "_broadcast"), \
                mock.patch.dict(sys.modules, {"winreg": reg}), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(pathSetup.refresh(self.runtime), "")  # not on the PATH: nothing made
            self.assertFalse(exe.exists())
            pathSetup.run("on", self.runtime)
            self.assertTrue(exe.is_file())
            self.assertIn("Open a new terminal", out.getvalue())
            exe.unlink()
            self.assertIn("brain.exe", pathSetup.refresh(self.runtime))  # K24: on the PATH since an older version
            self.assertTrue(exe.is_file())
            pathSetup.run("off", self.runtime)
        self.assertFalse(exe.exists())
        self.assertEqual(store["Path"][0], r"C:\a")


if __name__ == "__main__":
    unittest.main()
