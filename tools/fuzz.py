"""Random tests of the parts where a mistake costs notes: sync, the loss brake, the merge, undo, the talks with agents. Each seed is one made-up case;
the same seed is the same case again.

  python tools/fuzz.py                 all, a few minutes
  python tools/fuzz.py --quick         all, under a minute or two (GitHub, at every push)
  python tools/fuzz.py undo 5000 200   200 cases of tests/fuzz/undoFuzz.py from seed 5000
"""

import argparse
import importlib
import os
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
COUNTS = {"guard": (3000, 500), "merge": (3000, 500), "undo": (400, 60), "days": (12, 3), "web": (24, 6), "agent": (40, 6)}  # cases: normal, --quick


def case(kind: str, seed: int) -> str | None:
    try:
        return importlib.import_module(f"tests.fuzz.{kind}Fuzz").run(seed)
    except Exception:
        return traceback.format_exc()[-1500:]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("kind", nargs="?", choices=COUNTS)
    p.add_argument("first", nargs="?", type=int, default=0, help="first seed")
    p.add_argument("count", nargs="?", type=int, help="how many seeds")
    p.add_argument("--quick", action="store_true")
    p.add_argument("-j", type=int, default=max(2, (os.cpu_count() or 4) // 2))
    a = p.parse_args()
    found = 0
    with ProcessPoolExecutor(a.j) as pool:
        for kind in [a.kind] if a.kind else COUNTS:
            seeds, start = range(a.first, a.first + (a.count or COUNTS[kind][a.quick])), time.monotonic()
            bad = [(s, text) for s, text in zip(seeds, pool.map(case, [kind] * len(seeds), seeds, chunksize=1 if len(seeds) < 100 else 10)) if text]
            for seed, text in bad[:3]:
                print(f"--- {kind} {seed} (again: python tools/fuzz.py {kind} {seed} 1)\n{text}\n")
            print(f"{kind}: {len(bad)} of {len(seeds)} cases went wrong, {time.monotonic() - start:.0f} s", flush=True)
            found += len(bad)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
