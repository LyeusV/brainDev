"""brain CLI.

  python src/brain.py init <dir>     create a new brain from template/, then deploy
  python src/brain.py deploy <dir>   update runtime code and agent files in an existing brain

Notes and memory are never touched by deploy.
"""

import argparse
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

DEV_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = DEV_ROOT / "template"
SRC = DEV_ROOT / "src"
ADAPTERS = DEV_ROOT / "adapters"
RUNTIME_DIR = ".brain"
# Files deploy owns in the brain (brain path: source). Do not edit them in the brain:
# personal rules go to memory/rules.md, personal Claude settings to .claude/settings.local.json.
MANAGED_FILES = {
    "AGENTS.md": TEMPLATE / "AGENTS.md",
    "CLAUDE.md": TEMPLATE / "CLAUDE.md",
    ".claude/settings.json": ADAPTERS / "claude" / "settings.json",
}


def isBrain(target: Path) -> bool:
    return (target / "AGENTS.md").is_file() and (target / "memory").is_dir()


def gitCommit() -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(DEV_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def init(target: Path) -> None:
    if target.exists() and any(target.iterdir()):
        sys.exit(f"error: {target} is not empty. init only works on a new or empty folder.")
    shutil.copytree(TEMPLATE, target, dirs_exist_ok=True)
    print(f"created brain at {target}")
    deploy(target)


def deploy(target: Path) -> None:
    if not isBrain(target):
        sys.exit(f"error: {target} is not a brain (needs AGENTS.md and memory/). Use init first.")

    for name, src in MANAGED_FILES.items():
        dst = target / name
        if not dst.exists() or dst.read_bytes() != src.read_bytes():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            print(f"updated {name}")

    # .brain/ holds only deployed code: replaced as a whole.
    runtime = target / RUNTIME_DIR
    if runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir()
    for file in SRC.glob("*.py"):
        shutil.copy2(file, runtime / file.name)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    (runtime / "version.txt").write_text(f"deployed: {stamp}\ncommit: {gitCommit()}\n", encoding="utf-8")
    print(f"deployed runtime to {runtime}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="brain", description="brain CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, helpText in [("init", "create a new brain"), ("deploy", "update runtime of a brain")]:
        p = sub.add_parser(name, help=helpText)
        p.add_argument("dir", type=Path, help="brain folder")
    args = parser.parse_args()
    target = args.dir.resolve()
    if target == DEV_ROOT or DEV_ROOT in target.parents:
        sys.exit("error: target must be outside brainDev.")
    {"init": init, "deploy": deploy}[args.command](target)


if __name__ == "__main__":
    main()
