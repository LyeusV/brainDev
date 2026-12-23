"""Run the whole Python test suite in parallel, a few tests per process; a group that fails runs once more alone
(some tests measure time and fail on a busy machine).

  python tools/test.py [-j N] [word ...]   only files whose path has one of the words (default: all)
"""

import argparse
import ast
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUP = 6
SLOW = ("install", "sync", "doctor")  # start programs: first, so none of them is left alone at the end


def run(names: list[str]) -> tuple[list[str], int, str]:
    r = subprocess.run([sys.executable, "-m", "unittest", *names], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return names, r.returncode, r.stderr


def groups(file: Path) -> list[list[str]]:
    """The file's tests in groups of at most GROUP from one class, as unittest names."""
    module = ".".join(file.relative_to(ROOT).with_suffix("").parts)
    out = []
    for c in ast.parse(file.read_text(encoding="utf-8")).body:
        if isinstance(c, ast.ClassDef):
            tests = [f"{module}.{c.name}.{f.name}" for f in c.body
                     if isinstance(f, ast.FunctionDef) and f.name.startswith("test")]
            out += [tests[i:i + GROUP] for i in range(0, len(tests), GROUP)]
    return out


def count(err: str) -> int:
    return sum(int(line.split()[1]) for line in err.splitlines() if line.startswith("Ran "))


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # a failure's text may hold letters the console does not have
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("-j", type=int, default=max(2, (os.cpu_count() or 4) * 3 // 5))
    p.add_argument("words", nargs="*")
    a = p.parse_args()
    files = [f for f in (ROOT / "tests" / "suite").rglob("test*.py") if not a.words or any(w in f.as_posix() for w in a.words)]
    work = sorted((g for f in files for g in groups(f)), key=lambda g: g[0].split(".")[2] not in SLOW)
    start = time.monotonic()
    with ThreadPoolExecutor(a.j) as pool:
        results = list(pool.map(run, work))
    again = [run(m) if code else (m, code, err) for m, code, err in results]
    for (m, code, err), first in zip(again, results):
        if code:
            print(f"FAIL {m[0].rsplit('.', 1)[0]}\n{err[-3000:]}")
        elif first[1]:
            print(f"passed alone, failed in parallel: {m[0].rsplit('.', 1)[0]}")
            print("\n".join(first[2].splitlines()[1:20]))
    bad = sum(1 for _, code, _ in again if code)
    print(f"{sum(count(e) for _, _, e in again)} tests in {len(files)} files, {bad} groups failed, {time.monotonic() - start:.0f} s")
    sys.exit(1 if bad else 0)
