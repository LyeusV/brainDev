"""brain CLI.

From brainDev:
  python src/brain.py init <dir>     create a new brain from template/, then deploy
  python src/brain.py deploy <dir>   update runtime code and agent files in an existing brain
From a brain (python <brain>/.brain/brain.py ...), or from brainDev with --brain <dir>:
  link [<project>] [--name N] [--agents A]  use the brain in a project folder (default: current folder, all agents)
  unlink [<project>]                 undo link
  links                              list linked folders
  path on|off|status                 put <brain>/.brain on the user PATH, so `brain ...` works anywhere
  capture [<url|file|text>] [--why W] [--ask]   put it into inbox/ (no value: clipboard)
  hotkey on|off|status [--key K]     Ctrl+Alt+B shortcut for capture (Windows)

Notes and memory are never touched by deploy.
"""

import argparse
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import agents
import capture
import hotkey
import link as links
import pathSetup

HERE = Path(__file__).resolve().parent
DEPLOYED = HERE.name == ".brain"  # running from a brain, not from brainDev
DEV_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = DEV_ROOT / "template"
SRC = DEV_ROOT / "src"
ADAPTERS = DEV_ROOT / "adapters"
SKILLS = DEV_ROOT / "skills"
SKILLS_TARGETS = [Path(".claude") / "skills", Path(".agents") / "skills"]  # Claude; Codex + Antigravity
SKILL_PREFIX = "brain-"  # deploy owns only these skill folders; other skills are the user's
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
    # Codex and Antigravity hooks need absolute paths, so they are generated for this brain.
    for name, content in agents.brainFiles(target).items():
        dst = target / name
        if not dst.exists() or dst.read_text(encoding="utf-8") != content:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(content, encoding="utf-8")
            print(f"updated {name}")

    # brain-* skills are replaced as a whole; other skills are left alone.
    skills = [s for s in SKILLS.iterdir() if s.is_dir() and s.name.startswith(SKILL_PREFIX)]
    for rel in SKILLS_TARGETS:
        skillsDir = target / rel
        for old in skillsDir.glob(f"{SKILL_PREFIX}*"):
            if old.is_dir():
                shutil.rmtree(old)
        for skill in skills:
            shutil.copytree(skill, skillsDir / skill.name)
    print(f"deployed {len(skills)} skills to " + ", ".join(p.as_posix() for p in SKILLS_TARGETS))

    # .brain/ holds only deployed code: replaced as a whole.
    runtime = target / RUNTIME_DIR
    if runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir()
    for file in [*SRC.glob("*.py"), *SRC.glob("*.cmd")]:
        shutil.copy2(file, runtime / file.name)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    (runtime / "version.txt").write_text(f"deployed: {stamp}\ncommit: {gitCommit()}\n", encoding="utf-8")
    print(f"deployed runtime to {runtime}")


def resolveBrain(arg: Path | None) -> Path:
    brain = arg.resolve() if arg else (HERE.parent if DEPLOYED else None)
    if brain is None:
        sys.exit("error: give --brain <dir> (or run from <brain>/.brain/brain.py).")
    if not isBrain(brain):
        sys.exit(f"error: {brain} is not a brain.")
    return brain


def main() -> None:
    parser = argparse.ArgumentParser(prog="brain", description="brain CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, helpText in [("init", "create a new brain"), ("deploy", "update runtime of a brain")]:
        p = sub.add_parser(name, help=helpText)
        p.add_argument("dir", type=Path, help="brain folder")
    for name, helpText in [("link", "use the brain in a project folder"), ("unlink", "undo link")]:
        p = sub.add_parser(name, help=helpText)
        p.add_argument("project", type=Path, nargs="?", default=Path.cwd(), help="project folder")
        p.add_argument("--brain", type=Path, help="brain folder")
        if name == "link":
            p.add_argument("--name", help="project name in the brain (default: folder name)")
            p.add_argument("--agents", default=",".join(agents.AGENTS),
                           help="comma list: claude,codex,antigravity (default: all)")
    sub.add_parser("links", help="list linked folders")
    p = sub.add_parser("path", help="put the brain command on the user PATH (Windows)")
    p.add_argument("action", choices=["on", "off", "status"])
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("capture", help="put a link, file or text into inbox/ (default: clipboard)")
    p.add_argument("value", nargs="?", help="url, file path or text")
    p.add_argument("--why", default="", help="one line: why you keep it")
    p.add_argument("--ask", action="store_true", help="show it and ask why (used by the hotkey)")
    p.add_argument("--yes", action="store_true", help="capture files over 20 MB")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("hotkey", help="Ctrl+Alt+B shortcut for capture (Windows)")
    p.add_argument("action", choices=["on", "off", "status"])
    p.add_argument("--key", default=hotkey.DEFAULT_KEY, help="e.g. ctrl+alt+b")
    p.add_argument("--brain", type=Path, help="brain folder")
    args = parser.parse_args()

    if args.command == "capture":
        capture.run(resolveBrain(args.brain), args.value, args.why, args.ask, args.yes)
        return
    if args.command == "hotkey":
        hotkey.run(args.action, resolveBrain(args.brain), args.key)
        return
    if args.command == "links":
        links.listLinks()
        return
    if args.command == "path":
        pathSetup.run(args.action, resolveBrain(args.brain) / RUNTIME_DIR)
        return
    if args.command in ("link", "unlink"):
        brain = resolveBrain(args.brain)
        project = args.project.resolve()
        if not project.is_dir():
            sys.exit(f"error: {project} is not a folder.")
        if project == brain or brain in project.parents:
            sys.exit("error: the brain itself needs no link.")
        if args.command == "link":
            chosen = [a.strip() for a in args.agents.split(",") if a.strip()]
            bad = [a for a in chosen if a not in agents.AGENTS]
            if bad:
                sys.exit(f"error: unknown agent {', '.join(bad)}; use {', '.join(agents.AGENTS)}")
            links.link(project, brain, args.name, chosen)
        else:
            links.unlink(project, brain)
        return

    if DEPLOYED:
        sys.exit("error: init and deploy run from brainDev (python src/brain.py ...).")
    target = args.dir.resolve()
    if target == DEV_ROOT or DEV_ROOT in target.parents:
        sys.exit("error: target must be outside brainDev.")
    {"init": init, "deploy": deploy}[args.command](target)


if __name__ == "__main__":
    main()
