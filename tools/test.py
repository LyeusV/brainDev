"""Run the whole Python test suite in parallel, one process per test file; a file that fails runs once more alone
(some tests measure time and fail on a busy machine).

  python tools/test.py [-j N] [word ...]   only files whose path has one of the words (default: all)
"""

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(module: str) -> tuple[str, int, str]:
    r = subprocess.run([sys.executable, "-m", "unittest", module], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return module, r.returncode, r.stderr


def count(err: str) -> int:
    return sum(int(line.split()[1]) for line in err.splitlines() if line.startswith("Ran "))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("-j", type=int, default=max(2, (os.cpu_count() or 4) // 2))
    p.add_argument("words", nargs="*")
    a = p.parse_args()
    files = sorted((ROOT / "tests" / "suite").rglob("test*.py"), key=lambda f: -f.stat().st_size)  # long ones first
    modules = [".".join(f.relative_to(ROOT).with_suffix("").parts) for f in files]
    modules = [m for m in modules if not a.words or any(w in m for w in a.words)]
    start = time.monotonic()
    with ThreadPoolExecutor(a.j) as pool:
        results = list(pool.map(run, modules))
    again = [run(m) if code else (m, code, err) for m, code, err in results]
    for (m, code, err), first in zip(again, results):
        if code:
            print(f"FAIL {m}\n{err[-3000:]}")
        elif first[1]:
            print(f"passed alone, failed in parallel: {m}")
    bad = sum(1 for _, code, _ in again if code)
    print(f"{sum(count(e) for _, _, e in again)} tests in {len(modules)} files, {bad} files failed, {time.monotonic() - start:.0f} s")
    sys.exit(1 if bad else 0)
