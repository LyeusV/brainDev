"""brain CLI.

From brainDev:
  python src/brain.py init <dir>     create a new brain from template/, then deploy
  python src/brain.py deploy <dir> [--check] [--trial [F] [--keep]]
                                     back up the brain, then update its runtime code and agent files
From a brain (python <brain>/.brain/brain.py ...), or from brainDev with --brain <dir>:
  link [<project>] [--name N] [--agents A]  use the brain in a project folder (default: current folder, all agents)
  unlink [<project>]                 undo link
  links                              list linked folders
  path on|off|status                 put <brain>/.brain on the user PATH, so `brain ...` works anywhere
  capture [<url|file|text>] [--why W] [--ask]   put it into inbox/ (no value: clipboard)
  hotkey on|off|status [--key K]     Ctrl+Alt+B shortcut for capture (Windows)
  update [--check] [--source S]      deploy a newer version from the brainDev folder S
  rollback [--list] [--from NAME] [--all]  put back system files from a backup (notes stay; --all: whole brain)
  doctor [--fix]                     check the brain's health; --fix repairs what is safe
  trash <path>... | trash empty      move notes to trash/ (kept until empty)
  restore [<path>]                   list the trash or put a path back (never overwrites)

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
import cards
import doctor
import hotkey
import link as links
import pathSetup
import obsidian
import trash
import update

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
TRIAL_MARK = ".brainTrial"  # marks a trial copy, so a re-run may replace it
IGNORE_FILE = ".ignore"  # ripgrep (agent search) skips these; user lines are kept
IGNORE_LINES = ["private/", "trash/"]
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
    deploy(target, makeBackup=False)


def sourceVersion() -> str:
    return (DEV_ROOT / "VERSION").read_text(encoding="utf-8").strip()


def wanted(target: Path) -> dict[str, bytes | None]:
    """Every file deploy owns in this brain and its new content (None: remove)."""
    files: dict[str, bytes | None] = {name: src.read_bytes() for name, src in MANAGED_FILES.items()}
    # Codex and Antigravity hooks need absolute paths, so they are generated for this brain.
    files.update({name: text.encode("utf-8") for name, text in agents.brainFiles(target).items()})
    owned = [f"{rel.as_posix()}/{SKILL_PREFIX}*" for rel in SKILLS_TARGETS] + [RUNTIME_DIR]
    for pattern in owned:  # current deployed files; removed unless the source still has them
        for old in target.glob(pattern):
            for f in ([old] if old.is_file() else old.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    files[f.relative_to(target).as_posix()] = None
    for skill in (s for s in SKILLS.iterdir() if s.is_dir() and s.name.startswith(SKILL_PREFIX)):
        for f in (f for f in skill.rglob("*") if f.is_file()):
            for rel in SKILLS_TARGETS:
                files[f"{rel.as_posix()}/{skill.name}/{f.relative_to(skill).as_posix()}"] = f.read_bytes()
    for f in [*SRC.glob("*.py"), *SRC.glob("*.cmd")]:
        files[f"{RUNTIME_DIR}/{f.name}"] = f.read_bytes()
    files.pop(f"{RUNTIME_DIR}/{update.VERSION_FILE}", None)  # always rewritten, compared by version
    return files


def shipped(rel: str) -> set[bytes]:
    """Every version of template/<rel> in git history (line endings ignored)."""
    try:
        log = subprocess.run(["git", "-C", str(DEV_ROOT), "log", "--format=%H", "--", f"template/{rel}"],
                             capture_output=True, text=True, check=True).stdout.split()
        return {subprocess.run(["git", "-C", str(DEV_ROOT), "show", f"{h}:template/{rel}"],
                               capture_output=True, check=True).stdout.replace(b"\r\n", b"\n") for h in log}
    except (OSError, subprocess.CalledProcessError):
        return set()


def skeleton(target: Path) -> dict[str, bytes]:
    """Template files to write: missing folders (.gitkeep) and note templates that are missing,
    or still exactly an earlier shipped version (a template the user changed is never touched)."""
    out = {}
    for f in TEMPLATE.rglob(".gitkeep"):
        rel = f.relative_to(TEMPLATE)
        if not (target / rel.parent).is_dir():
            out[rel.as_posix()] = b""
    for f in (TEMPLATE / "templates").glob("*.md"):
        rel, new = f"templates/{f.name}", f.read_bytes()
        dst = target / rel
        if not dst.is_file():
            out[rel] = new
        else:
            have = dst.read_bytes().replace(b"\r\n", b"\n")
            if have != new.replace(b"\r\n", b"\n") and have in shipped(rel):
                out[rel] = new
    return out


def missingIgnore(target: Path) -> list[str]:
    f = target / IGNORE_FILE
    have = f.read_text(encoding="utf-8").split() if f.is_file() else []
    return [line for line in IGNORE_LINES if line not in have]


def ensureIgnore(target: Path) -> None:
    if not (missing := missingIgnore(target)):
        return
    f = target / IGNORE_FILE
    text = f.read_text(encoding="utf-8") if f.is_file() else ""
    f.write_text(text + ("\n" if text and not text.endswith("\n") else "") + "\n".join(missing) + "\n", encoding="utf-8")


def changes(target: Path) -> list[str]:
    """Deploy plan: lines like 'update AGENTS.md', 'add ...', 'remove ...'."""
    out = [f"update {IGNORE_FILE} (+ {' '.join(m)})"] if (m := missingIgnore(target)) else []
    out += [f"update {obsidian.FOLDER}/{name} (brain keys only)" for name in obsidian.pending(target)]
    out += [f"{'update' if (target / rel).exists() else 'add'} {rel}" for rel in skeleton(target)]
    for name, content in sorted(wanted(target).items()):
        dst = target / name
        if content is None:
            out.append(f"remove {name}")
        elif not dst.is_file():
            out.append(f"add {name}")
        elif dst.read_bytes() != content:
            out.append(f"update {name}")
    return out


def deploy(target: Path, check: bool = False, makeBackup: bool = True) -> None:
    if not isBrain(target):
        sys.exit(f"error: {target} is not a brain (needs AGENTS.md and memory/). Use init first.")
    have, new = update.installed(target).get("version", "none"), sourceVersion()
    plan = changes(target)
    print(f"version: {have} -> {new}")
    if check:
        print("\n".join(plan) if plan else "no file changes")
        return
    if not plan and have == new:
        print("already up to date")
        return
    if makeBackup:
        print(f"backup: {update.backup(target)}")
    for name, content in wanted(target).items():
        dst = target / name
        if content is None:
            dst.unlink()
        elif not dst.is_file() or dst.read_bytes() != content:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(content)
    ensureIgnore(target)
    obsidian.apply(target)
    for rel, content in skeleton(target).items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_bytes(content)
    for rel in [*SKILLS_TARGETS, Path(RUNTIME_DIR)]:  # drop empty folders of removed files
        for d in sorted((target / rel).rglob("*"), reverse=True):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    (target / RUNTIME_DIR / update.VERSION_FILE).write_text(
        f"version: {new}\ndeployed: {stamp}\ncommit: {gitCommit()}\nsource: {DEV_ROOT}\n", encoding="utf-8")
    print(f"{len(plan)} files changed; deployed {new} to {target}")


def trial(target: Path, folder: Path | None, keep: bool) -> None:
    """Deploy into a copy of the brain and check it; the real brain is not touched."""
    if not isBrain(target):
        sys.exit(f"error: {target} is not a brain.")
    folder = (folder or target.parent / "testBrain").resolve()
    if folder == target or target in folder.parents or DEV_ROOT == folder or DEV_ROOT in folder.parents:
        sys.exit("error: trial folder must be outside the brain and brainDev.")
    if folder.exists():
        if not (folder / TRIAL_MARK).is_file():
            sys.exit(f"error: {folder} exists and is not a trial copy; give another folder.")
        shutil.rmtree(folder)
    shutil.copytree(target, folder, ignore=shutil.ignore_patterns("__pycache__"))
    (folder / TRIAL_MARK).write_text(f"trial copy of {target}\n", encoding="utf-8")
    print(f"trial copy: {folder}")
    templated = set(skeleton(folder))  # template files deploy may add or refresh
    deploy(folder, makeBackup=False)
    problems = []
    system = set(wanted(folder)) | {f"{RUNTIME_DIR}/{update.VERSION_FILE}", TRIAL_MARK, IGNORE_FILE,
                                       *(f"{obsidian.FOLDER}/{n}" for n in obsidian.SETTINGS), *templated}
    for f in (f for f in folder.rglob("*") if f.is_file()):
        rel = f.relative_to(folder).as_posix()
        if rel in system or rel.startswith(f"{RUNTIME_DIR}/") or "__pycache__" in f.parts:
            continue
        orig = target / rel
        if not orig.is_file() or orig.read_bytes() != f.read_bytes():
            problems.append(f"note changed: {rel}")
    if update.installed(folder).get("version") != sourceVersion():
        problems.append("version.txt does not show the new version")
    ctx = subprocess.run([sys.executable, str(folder / RUNTIME_DIR / "context.py")], cwd=folder,
                         capture_output=True, text=True, encoding="utf-8")
    if ctx.returncode != 0 or "# brain context" not in ctx.stdout:
        problems.append(f"context.py failed: {ctx.stderr.strip()[-300:]}")
    problems += [f"doctor: {msg}" for level, msg in doctor.check(folder) if level == "error"]
    print("\n".join(problems) if problems else "trial ok: notes unchanged, version, context and doctor work")
    if keep:
        print(f"kept {folder}: open it in your agent to test; delete the folder when done.")
    else:
        shutil.rmtree(folder)
        print("trial copy deleted")
    if problems:
        sys.exit(1)


def rollback(brain: Path, name: str | None, listOnly: bool, whole: bool = False) -> None:
    """Put the system files of a backup back. Notes and memory stay as they are now.
    whole: put the whole brain back (notes too); the current state is backed up first, .git stays."""
    found = update.backups(brain)
    if listOnly or not found:
        print("\n".join(f"{b.name}  version {update.installed(b).get('version', '?')}" for b in found)
              or f"no backups in {update.backupDir(brain)}")
        return
    src = next((b for b in found if b.name == name), None) if name else found[0]
    if src is None:
        sys.exit(f"error: no backup {name}; see brain rollback --list")
    if whole:
        before = update.backup(brain, protect=src)
        for p in brain.iterdir():
            if p.name != ".git":
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in src.iterdir():
            if p.name != ".git":
                shutil.copytree(p, brain / p.name) if p.is_dir() else shutil.copy2(p, brain / p.name)
        print(f"rolled back the whole brain to {src.name} (version {update.installed(brain).get('version', '?')}). "
              f"State before the rollback: {before}")
        return
    owned = [*MANAGED_FILES, *agents.brainFiles(brain), RUNTIME_DIR,
             *(f"{rel.as_posix()}/{SKILL_PREFIX}*" for rel in SKILLS_TARGETS)]
    for pattern in owned:
        for p in brain.glob(pattern):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in src.glob(pattern):
            dst = brain / p.relative_to(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(p, dst) if p.is_dir() else shutil.copy2(p, dst)
    print(f"rolled back system files to {src.name} (version {update.installed(brain).get('version', '?')}); "
          f"notes untouched. Full copy of that time: {src}")


def runUpdate(brain: Path, source: str | None, check: bool, force: bool, notice: str | None) -> None:
    if notice:
        update.setNotice(notice == "on")
        print(f"update notice {notice}")
        return
    state, have, new = update.compare(brain, source)
    source = source or update.installed(brain).get("source")
    if state.startswith("error:"):
        sys.exit(f"could not check for updates ({state[6:]}); this does not mean you are up to date.")
    print(f"installed {have}, source {new}: " + ("new version available" if state == "new" else "up to date"), flush=True)
    if source.startswith(("http://", "https://")):
        if state == "new":
            print("get the new brainDev (git pull), then: brain update --source <brainDev folder>")
        return
    if state != "new" and not force:
        return
    cmd = [sys.executable, str(Path(source) / "src" / "brain.py"), "deploy", str(brain)] + (["--check"] if check else [])
    sys.exit(subprocess.run(cmd).returncode)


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
    p = sub.add_parser("init", help="create a new brain")
    p.add_argument("dir", type=Path, help="brain folder")
    p = sub.add_parser("deploy", help="update runtime of a brain (backs it up first)")
    p.add_argument("dir", type=Path, help="brain folder")
    p.add_argument("--check", action="store_true", help="only show the version and what would change")
    p.add_argument("--trial", nargs="?", const="", metavar="FOLDER",
                   help="deploy into a copy (default: testBrain next to the brain), check it, delete it")
    p.add_argument("--keep", action="store_true", help="with --trial: keep the copy for manual tests")
    p = sub.add_parser("rollback", help="put back the system files of the last backup")
    p.add_argument("--list", action="store_true", help="list backups")
    p.add_argument("--from", dest="name", help="backup name from --list (default: newest)")
    p.add_argument("--all", dest="whole", action="store_true",
                   help="put back the whole brain, notes too (the current state is backed up first)")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("trash", help="move notes to trash/ (never deleted); 'trash empty' deletes for good")
    p.add_argument("paths", nargs="+", help="note files or folders, or the word empty")
    p.add_argument("--yes", action="store_true", help="with empty: do not ask")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("restore", help="list the trash, or put a trashed path back")
    p.add_argument("path", nargs="?", help="path as listed (stamp/old path) or the old path")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("doctor", help="check the brain's health; --fix repairs what is safe")
    p.add_argument("--fix", action="store_true", help="repair safe problems")
    p.add_argument("--brain", type=Path, help="brain folder")
    p = sub.add_parser("update", help="check for a new version and deploy it")
    p.add_argument("--check", action="store_true", help="only check and show what would change")
    p.add_argument("--source", help="brainDev folder or URL of its VERSION file (default: last deploy source)")
    p.add_argument("--force", action="store_true", help="deploy even if the version is the same")
    p.add_argument("--notice", choices=["on", "off"], help="daily new-version line at session start")
    p.add_argument("--brain", type=Path, help="brain folder")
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

    if args.command == "trash":
        brain = resolveBrain(args.brain)
        trash.empty(brain, args.yes) if args.paths == ["empty"] else trash.move(brain, args.paths)
        return
    if args.command == "restore":
        trash.restore(resolveBrain(args.brain), args.path)
        return
    if args.command == "doctor":
        sys.exit(doctor.run(resolveBrain(args.brain), args.fix))
    if args.command == "rollback":
        rollback(resolveBrain(args.brain), args.name, args.list, args.whole)
        return
    if args.command == "update":
        runUpdate(resolveBrain(args.brain), args.source, args.check, args.force, args.notice)
        return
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
    if args.command == "init":
        init(target)
    elif args.trial is not None:
        trial(target.resolve(), Path(args.trial) if args.trial else None, args.keep)
    else:
        deploy(target, check=args.check)


if __name__ == "__main__":
    main()
