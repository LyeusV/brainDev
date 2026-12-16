"""6.1 runtime/ imports only the standard library and its own packages.
The one exception (0.7.0): the web v2 server files run in their own venv (runtime/web/requirements.txt)."""

import ast
import sys
import unittest
from pathlib import Path
from tests.helpers import RUNTIME

VENV_FILES = {"web/app.py", "web/serve.py", "web/access.py"}  # run only with the web venv's Python
VENV_PACKAGES = {"fastapi", "uvicorn", "jwt", "starlette"}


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
                    if f.relative_to(RUNTIME).as_posix() in VENV_FILES and top in VENV_PACKAGES:
                        continue
                    if top not in sys.stdlib_module_names and top not in own:
                        bad.append(f"{f.relative_to(RUNTIME)}: {m}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
