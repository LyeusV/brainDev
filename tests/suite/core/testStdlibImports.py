"""6.1 runtime/ imports only the standard library and its own packages.
No exception since 0.10.0: the web server is standard library too."""

import ast
import sys
import unittest
from pathlib import Path
from tests.helpers import RUNTIME


def ownNames() -> set:
    names = set()
    for p in RUNTIME.iterdir():
        if p.is_dir() and not p.name.startswith("__"):
            names.add(p.name)
        elif p.suffix == ".py":
            names.add(p.stem)
    return names


class TestStdlibOnly(unittest.TestCase):
    def testImports(self):
        own, bad = ownNames(), []
        files = list(RUNTIME.rglob("*.py"))
        self.assertGreater(len(files), 20)
        for f in files:
            for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mods = [node.module]
                else:
                    continue
                for m in mods:
                    top = m.split(".")[0]
                    if top not in sys.stdlib_module_names and top not in own:
                        bad.append(f"{f.relative_to(RUNTIME)}: {m}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
