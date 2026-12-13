"""brain doctor: check a brain's health; with fix=True repair what is safe.

Safe repairs: create missing folders, memory files and knowledge/index.md, move cards past 5 to diary/, regenerate the Codex/Antigravity hook files
(deploy-owned), drop links.json entries whose project folder is gone,
rewrite hook commands of linked folders that still point to old script paths, remove brain's own temp files
left by interrupted writes. Everything else is reported.
"""

import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import unquote

from clients import agents, link as linkTool
from clients.link import LINKS_FILE, readJson, writeJson
from context import build as context
from core import fsUtil, hookSafe
from install import manifest, update
from memory import cards
from safety import secretScan

FOLDERS = ["inbox", "plans", "diary", "projects", "areas", "knowledge", "resources", "attachments", "archive", "templates",
           "memory", "skillsLocal"]
MEMORY = {"profile": "Profile", "soul": "Soul", "rules": "Rules", "threads": "Open Threads", "lastSession": "Last Sessions",
          "journal": "Journal"}
SYSTEM = ["AGENTS.md", "CLAUDE.md", ".claude/settings.json", ".brain/hooks/sessionStart.py", ".brain/hooks/stop.py",
          ".brain/hooks/preToolUse.py", ".brain/brain.py"]
SKIP_DIRS = {".brain", ".git", ".claude", ".codex", ".agents", ".obsidian", "trash", "__pycache__"}
MAX_CARDS = 5
INBOX_OLD_DAYS = 14
STALE_DAYS = 30
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
MDLINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
BAD_NAME = re.compile(r"[^A-Za-z0-9._-]")
TASK_STATUS = {"inbox", "active", "waiting", "blocked", "done", "cancelled"}
HOOK_ERROR_DAYS = 7  # report hook crashes this recent
DAY_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}\.md$")
DAY_FOLDERS = ("plans", "diary", "daily")  # daily/: old layout (format 0)


def frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    pairs = (l.split(":", 1) for l in text[3:end].splitlines() if ":" in l) if end != -1 else []
    return {k.strip().lower(): v.strip() for k, v in pairs}


def notes(brain: Path) -> list[Path]:
    """Note files: everything outside tool, runtime and trash folders."""
    out = []
    for f in brain.rglob("*"):
        rel = f.relative_to(brain).parts
        if f.is_file() and not SKIP_DIRS.intersection(rel[:-1]):
            out.append(f)
    return out


def check(brain: Path, fix: bool = False, today: date | None = None) -> list[tuple[str, str]]:
    """Return (level, message) pairs; level: error, warn, info, fixed, fixable."""
    today = today or date.today()
    found: list[tuple[str, str]] = []

    def repair(msg: str, action) -> None:
        if fix:
            action()
            found.append(("fixed", msg))
        else:
            found.append(("fixable", msg))

    # structure
    for name in FOLDERS:
        if not (brain / name).is_dir():
            repair(f"missing folder {name}/", lambda n=name: (brain / n).mkdir(parents=True))
    for stem, title in MEMORY.items():
        file = brain / "memory" / f"{stem}.md"
        if not file.is_file():
            repair(f"missing memory/{stem}.md", lambda f=file, t=title: (
                fsUtil.atomicWrite(f, f"# {t}\n", root=brain)))
    if (brain / "knowledge").is_dir() and not (brain / "knowledge" / "index.md").is_file():
        repair("missing knowledge/index.md", lambda: fsUtil.atomicWrite(
            brain / "knowledge" / "index.md", "# Knowledge\n", root=brain))
    if (fmt := manifest.brainFormat(brain)) < manifest.FORMAT:
        found.append(("warn", f"old brain layout (format {fmt}: daily/, projects/<p>/README.md); migration to format "
                              f"{manifest.FORMAT} (plans/, diary/, projects/<p>/<p>.md) is pending, notes stay as they are"))
    if (brain / "projects").is_dir():
        for p in sorted(d for d in (brain / "projects").iterdir() if d.is_dir() and d.name != "private"):
            if not (p / f"{p.name}.md").is_file():
                old = " (has README.md: old layout)" if (p / "README.md").is_file() else ""
                found.append(("warn", f"project note missing: projects/{p.name}/{p.name}.md{old}"))

    # system files (deploy-owned)
    for rel in SYSTEM:
        if not (brain / rel).is_file():
            found.append(("error", f"missing {rel}: run brain update --force (or deploy from brainDev)"))
    for rel, content in agents.brainFiles(brain).items():
        file = brain / rel
        if not file.is_file() or fsUtil.readText(file) != content:
            repair(f"{rel} is missing or points elsewhere (brain moved?)", lambda f=file, c=content: (
                fsUtil.atomicWrite(f, c, root=brain)))
    since = f"{date.fromordinal(today.toordinal() - HOOK_ERROR_DAYS):%Y-%m-%d}"
    if recent := [e for e in hookSafe.errors(brain) if str(e.get("time", "")) >= since]:
        last = recent[-1]
        found.append(("warn", f"{len(recent)} hook errors in the last {HOOK_ERROR_DAYS} days, last {last.get('time')} "
                              f"{last.get('hook')}: {last.get('error')} (list: {hookSafe.HOOK_ERRORS})"))
    if temps := fsUtil.staleTemps(brain):
        repair(f"{len(temps)} temp files left by interrupted writes (e.g. "
               f"{temps[0].relative_to(brain).as_posix()})", lambda: [fsUtil.removeTemp(t) for t in temps])
    version = update.installed(brain).get("version")
    found.append(("info", f"version {version}") if version else ("warn", "no version in .brain/version.txt"))

    # links of this brain (links.json is disposable, K6)
    links = readJson(LINKS_FILE) if LINKS_FILE.is_file() else {}
    ours = {p: i for p, i in links.items() if Path(i.get("brain", "")) == brain}
    gone = [p for p in ours if not Path(p).is_dir()]
    for p in gone:
        repair(f"linked folder is gone: {p}", lambda p=p: None)
    if fix and gone:
        writeJson(LINKS_FILE, {p: i for p, i in links.items() if p not in gone})
    for p in ours:
        if p not in gone and not (Path(p) / ".claude" / "settings.local.json").is_file() \
                and not (Path(p) / ".codex" / "hooks.json").is_file():
            found.append(("warn", f"linked folder has no brain settings: {p} (run brain link there again)"))
    for p, info in ours.items():  # hook paths of an older version (brain link there also fixes it)
        if p not in gone and (stale := linkTool.staleHooks(Path(p), brain)):
            msg = f"linked folder runs old brain hook paths ({', '.join(stale)}): {p}"
            if not fix:
                found.append(("fixable", msg))
                continue
            agentList = list(dict.fromkeys(a for a, _ in linkTool.staleFound(Path(p), brain)))
            if linkTool.rewriteHooks(Path(p), brain, info.get("name") or Path(p).name, agentList):
                found.append(("fixed", msg))
            else:
                found.append(("warn", f"{msg}; not rewritable (hook file is tracked by git), change it by hand"))

    # session context budget
    total = 0
    for rel in context.FILES:
        file = brain / rel
        size = len(fsUtil.readText(file).strip()) if file.is_file() else 0
        total += size
        if size > context.FILE_BUDGET:
            found.append(("warn", f"{rel} is {size} chars; only {context.FILE_BUDGET} reach the session. Shorten it."))
    if total > context.TOTAL_BUDGET:
        found.append(("warn", f"memory files total {total} chars, over the {context.TOTAL_BUDGET} session budget"))
    cardFile = brain / "memory" / "lastSession.md"
    if cardFile.is_file():
        n = sum(1 for l in fsUtil.readText(cardFile).splitlines() if l.startswith("## "))
        if n > MAX_CARDS:
            repair(f"memory/lastSession.md has {n} cards: move the oldest to diary/ ## Sessions",
                   lambda: cards.archive(brain))

    # notes
    files = notes(brain)
    stems = {f.stem.lower() for f in files if f.suffix == ".md"}
    inbox, private = [], 0
    for f in files:
        rel = f.relative_to(brain).as_posix()
        text = f.read_text(encoding="utf-8-sig", errors="replace") if f.suffix == ".md" else ""
        head = frontmatter(text)
        kinds = secretScan.scan(text)
        # private/: count only; names and content never reach the agent, secrets are allowed there
        if "private" in f.relative_to(brain).parts[:-1]:
            private += f.name != ".gitkeep"
            continue
        if kinds:
            found.append(("warn", f"looks like a secret ({', '.join(kinds)}) in {rel}: move it to private/"))
        if BAD_NAME.search(f.name) and not rel.startswith("attachments/"):  # tools name pasted files
            found.append(("warn", f"name with space or special character: {rel}"))
        top = rel.split("/", 1)[0]
        if top in DAY_FOLDERS and f.suffix == ".md" and not DAY_NAME.match(f.name):
            found.append(("warn", f"{top} note not named YYYY-MM-DD.md: {rel}"))
        if f.suffix != ".md":
            continue
        if head.get("type") == "task" and head.get("status") not in TASK_STATUS:
            found.append(("warn", f"task status '{head.get('status', '')}' not one of {', '.join(sorted(TASK_STATUS))}: {rel}"))
        if rel.startswith("inbox/") and not rel.startswith("inbox/.raw/"):
            inbox.append((head.get("captured", "")[:10] or f"{datetime.fromtimestamp(f.stat().st_mtime):%Y-%m-%d}", rel))
        due = head.get("reviewat", "")  # keys are lowercased
        if due and due[:10] <= f"{today:%Y-%m-%d}":
            found.append(("info", f"review due ({due[:10]}): {rel}"))
        if rel.startswith("projects/") and f.stem in (f.parent.name, "README") and "status: active" in text:
            age = (today - date.fromtimestamp(f.stat().st_mtime)).days
            if age > STALE_DAYS:
                found.append(("info", f"active project untouched for {age} days: {rel}"))
        found += brokenLinks(f, text, rel, stems)
    for f in [brain / "AGENTS.md", *(brain / ".claude" / "skills").glob("*/SKILL.md")]:
        if f.is_file():
            found += brokenLinks(f, fsUtil.readText(f), f.relative_to(brain).as_posix(), stems)
    if private:
        found.append(("info", f"{private} private files (skipped)"))
    if inbox:
        oldest = min(inbox)[0]
        level = "warn" if oldest < f"{date.fromordinal(today.toordinal() - INBOX_OLD_DAYS):%Y-%m-%d}" else "info"
        found.append((level, f"inbox: {len(inbox)} waiting, oldest from {oldest} (say 'process my inbox')"))
    return found


def brokenLinks(file: Path, text: str, rel: str, stems: set[str]) -> list[tuple[str, str]]:
    out = []
    text = re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)  # examples in code are not links
    for target in WIKILINK.findall(text):
        name = Path(target.strip()).stem.lower()
        if name and name not in stems:
            out.append(("warn", f"broken link [[{target.strip()}]] in {rel}"))
    for target in MDLINK.findall(text):
        if re.match(r"^[a-z]+:", target, re.I) or target.startswith("#"):
            continue
        path = unquote(target.split("#", 1)[0])
        if path and not (file.parent / path).exists():
            out.append(("warn", f"broken link ({target}) in {rel}"))
    return out


def run(brain: Path, fix: bool) -> int:
    found = check(brain, fix)
    order = ["error", "warn", "fixable", "fixed", "info"]
    print(f"brain doctor: {brain}")
    for level, msg in sorted(found, key=lambda x: order.index(x[0])):
        print(f"{level:8} {msg}")
    count = {lv: sum(1 for l, _ in found if l == lv) for lv in order}
    print(f"summary: {count['error']} errors, {count['warn']} warnings, {count['fixable']} fixable, "
          f"{count['fixed']} fixed" + (" (run brain doctor --fix)" if count["fixable"] else ""))
    return 1 if count["error"] else 0
