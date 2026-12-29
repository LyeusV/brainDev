"""On Windows a program started by a process without a console (the sync service, the connector, the capture key) opens a terminal
window of its own unless it is told not to. A start whose output is caught is never meant to be seen."""

import ast
import unittest

from tests.helpers import ROOT

RUNTIME = ROOT / "runtime"
STARTS = {"run", "Popen", "call", "check_call", "check_output"}
LINUX = {"host/linux.py": 2, "agent/service.py": 1, "capture/capture.py": 1}  # starts that never happen on Windows


def bare(source: str) -> list[int]:
    """Lines of starts with caught output and no creationflags (**options may hold them)."""
    out = []
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in STARTS and getattr(n.func.value, "id", "") == "subprocess":
            names = {k.arg: ast.unparse(k.value) for k in n.keywords}
            caught = n.func.attr == "check_output" or "capture_output" in names or "PIPE" in names.get("stdout", "")
            if caught and not {"creationflags", None} & set(names):
                out.append(n.lineno)
    return out


class NoWindowTest(unittest.TestCase):
    def testFinds(self):
        self.assertEqual(bare("import subprocess\nsubprocess.run(['git'], capture_output=True)\nsubprocess.run(['git'], capture_output=True, creationflags=1)"), [2])

    def testEveryStart(self):
        found = {f.relative_to(RUNTIME).as_posix(): lines for f in RUNTIME.rglob("*.py") if (lines := bare(f.read_text(encoding="utf-8")))}
        self.assertEqual({name: len(lines) for name, lines in found.items()}, LINUX, found)


if __name__ == "__main__":
    unittest.main()
