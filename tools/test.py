"""Run the whole Python test suite in parallel, a few tests per process; a group that fails runs once more alone
(some tests measure time and fail on a busy machine).

  python tools/test.py [-j N] [word ...]   only files whose path has one of the words (default: all)
  python tools/test.py --slowest 20        also the seconds of the slowest tests
  python tools/test.py --part 2/5          the second of five parts that make up the whole (GitHub: each on a computer of its own)
"""

import argparse
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUP = 6
SLOW = ("install", "sync", "doctor")  # start programs: first, so none of them is left alone at the end, and fewer in a group
WAITING = ("testAgent", "testRoutines")  # mostly wait for something to happen: they run beside the others, not in place of them


LONG = ["--durations", "0", "-v"] if sys.version_info >= (3, 12) else []


def run(names: list[str]) -> tuple[list[str], int, str]:
    r = subprocess.run([sys.executable, "-m", "unittest", *LONG, *names], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return names, r.returncode, r.stderr


def groups(file: Path) -> list[list[str]]:
    """The file's tests in groups of at most GROUP (slow ones: half as many) from one class, as unittest names."""
    module = ".".join(file.relative_to(ROOT).with_suffix("").parts)
    size = GROUP // 2 if module.split(".")[2] in SLOW or file.stem in WAITING else GROUP
    out = []
    for c in ast.parse(file.read_text(encoding="utf-8")).body:
        if isinstance(c, ast.ClassDef):
            tests = [f"{module}.{c.name}.{f.name}" for f in c.body
                     if isinstance(f, ast.FunctionDef) and f.name.startswith("test")]
            out += [tests[i:i + size] for i in range(0, len(tests), size)]
    return out


def part(work: list, which: str) -> list:
    """"2/5": every fifth group from the second on. The groups of one file go to different parts, so the parts take about as long."""
    n, of = map(int, which.split("/"))
    if not 1 <= n <= of:
        raise ValueError(which)
    return work[n - 1::of]


def count(err: str) -> int:
    return sum(int(line.split()[1]) for line in err.splitlines() if line.startswith("Ran "))


def seconds(err: str) -> list[tuple[float, str]]:
    return [(float(s), name) for s, name in re.findall(r"^([\d.]+)s\s+\w*\s*(\S+ \(\S+\))", err, re.M)]


def skipped(err: str) -> int:
    return sum(int(n) for n in re.findall(r"^OK \(.*?skipped=(\d+)", err, re.M))


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # a failure's text may hold letters the console does not have
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("-j", type=int, default=max(2, (os.cpu_count() or 4) * 3 // 5))
    p.add_argument("--part", default="1/1")
    p.add_argument("--slowest", type=int, default=0)
    p.add_argument("words", nargs="*")
    a = p.parse_args()
    files = [f for f in sorted((ROOT / "tests" / "suite").rglob("test*.py")) if not a.words or any(w in f.as_posix() for w in a.words)]
    work = sorted((g for f in files for g in groups(f)), key=lambda g: g[0].split(".")[2] not in SLOW)
    work = part(work, a.part)
    start = time.monotonic()
    os.environ["BRAIN_TESTS_READY"] = ready = tempfile.mkdtemp()  # tests/ready.py: made once, for all processes
    try:
        with ThreadPoolExecutor(a.j) as pool, ThreadPoolExecutor(max(1, a.j // 2)) as beside:
            results = [f.result() for f in [(beside if g[0].split(".")[3] in WAITING else pool).submit(run, g) for g in work]]
        again = [run(m) if code else (m, code, err) for m, code, err in results]
    finally:
        shutil.rmtree(ready, ignore_errors=True)
    for (m, code, err), first in zip(again, results):
        if code:
            print(f"FAIL {m[0].rsplit('.', 1)[0]}\n{err[-3000:]}")
        elif first[1]:
            print(f"passed alone, failed in parallel: {m[0].rsplit('.', 1)[0]}")
            print(first[2][-2500:])
    for s, name in sorted((x for _, _, e in results for x in seconds(e)), reverse=True)[:a.slowest]:
        print(f"{s:6.1f} s  {name}")
    bad = sum(1 for _, code, _ in again if code)
    print(f"{sum(count(e) for _, _, e in again)} tests in {len({g[0].rsplit('.', 2)[0] for g in work})} files, {sum(skipped(e) for _, _, e in again)} skipped, {bad} groups failed, {time.monotonic() - start:.0f} s")
    sys.exit(1 if bad else 0)
