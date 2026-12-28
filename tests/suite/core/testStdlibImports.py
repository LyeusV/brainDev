"""6.1 runtime/ imports only the standard library and its own packages.
No exception since 0.10.0: the web server is standard library too. And it can be read by Python 3.10."""

import ast
import sys
import tokenize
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

    @unittest.skipUnless(sys.version_info >= (3, 12), "an older Python refuses them itself")
    def testStringsForPython310(self):
        """An f-string with a backslash, a comment, a new line or its own quote inside {}: only Python 3.12 and later read it."""
        bad = []
        for f in RUNTIME.rglob("*.py"):
            quotes = []
            with f.open("rb") as src:
                for t in tokenize.tokenize(src.readline):
                    if t.type == tokenize.FSTRING_START:
                        quote = t.string.lstrip("rRfF")
                        if quotes and quotes[-1] == quote:
                            bad.append(f"{f.relative_to(RUNTIME)}: {t.start[0]}")
                        quotes.append(quote)
                    elif t.type == tokenize.FSTRING_END:
                        quotes.pop()
                    elif quotes and t.type != tokenize.FSTRING_MIDDLE and (
                            "\\" in t.string or t.type == tokenize.COMMENT or t.type == tokenize.NL and len(quotes[-1]) == 1
                            or t.type == tokenize.STRING and quotes[-1] in t.string):
                        bad.append(f"{f.relative_to(RUNTIME)}: {t.start[0]}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
