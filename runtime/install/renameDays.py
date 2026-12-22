"""One-time move to the 0.15.0 file names (core/names.py): plans/YYYY-MM-DD.md -> plans/plan-YYYY-MM-DD.md,
diary/YYYY-MM-DD.md -> diary/diary-YYYY-MM-DD.md, lastSessions/YYYY-MM-DD-HHmm-<agent>-<s>.md ->
lastSessions/session-YYYY-MM-DD-HHmm-<agent>-<s>.md. Other notes keep their names (Lye, 2026-12-21).
And to the 0.19.0 names (ids=True): note-/private-/task-<8 random> -> the day it was made (Lye, 2026-12-22). Only
deploy asks for it, and only for a brain of data format 3: just those versions made random names, anywhere else such
a name is the user's own word (note-shopping).

Safe to run again: a file already named the new way is left alone, so a second run finds nothing to do.
Deploy runs it after its full backup; `brain doctor --fix` runs it for a stray old name (written by an older
machine before it got the new code). Nothing is deleted: when the new name exists too, the old file's lines that the
new one lacks are added at its end and the old file goes to trash/ (K17). Every [[link]] and [text](path.md) to a
moved file is rewritten (alias, #heading and the link's style kept: a bare [[2026-12-21]] becomes [[plan-2026-12-21]]);
links inside code are left as they are.
"""

import re
from datetime import datetime
from pathlib import Path

from core import fsUtil, lock, names
from doctor.doctor import CODE
from links import parse
from sync import git

FOLDERS = ("plans", "diary")
CARDS = "lastSessions"
OLD_CARD = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{4}-[a-z]+-[0-9A-Za-z_]{1,8}(?:-\d+)?\.md$")
SKIP = frozenset({".brain", ".git", ".claude", ".codex", ".agents", ".obsidian", "trash", "node_modules", "__pycache__"})
LINK = re.compile(r"(!?\[\[)([^\]]+)(\]\])|(\[[^\]]*\]\()(<[^>\n]+>|[^)\s]+)((?:\s+[\"'(][^)\n]*)?\))")


def madeAt(brain: Path, rel: str) -> datetime:
    """When a note was made: its first commit (a synced brain; on the other machine the file is younger), else the
    file's own oldest time."""
    try:
        out = git.run(brain, "log", "--diff-filter=A", "--format=%at", "--", rel, check=False).stdout.split()
        if out:
            return datetime.fromtimestamp(int(out[-1]))
    except (git.GitError, OSError, ValueError):
        pass
    st = (brain / rel).stat()
    return datetime.fromtimestamp(min(st.st_mtime, st.st_ctime, getattr(st, "st_birthtime", st.st_mtime)))


def randomMoves(brain: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    old = [rel for rel in notes(brain) if names.RANDOM_NAME.match(rel.rsplit("/", 1)[-1])]
    for made, rel in sorted((madeAt(brain, rel), rel) for rel in old):
        path = brain / rel
        taken = {new.rsplit("/", 1)[-1] for new in out.values()}
        new = names.fresh(path.parent, path.name.split("-", 1)[0], brain, made, taken)
        out[rel] = new.relative_to(brain).as_posix()
    return out


def moves(brain: Path, ids: bool = False) -> dict[str, str]:
    """{old rel: new rel} of every file with an old name (ids: the random names too)."""
    out = randomMoves(brain) if ids else {}
    for folder in FOLDERS:
        d = brain / folder
        for f in sorted(d.glob("*.md")) if d.is_dir() else []:
            m = names.OLD_DAY_FILE.match(f.name)
            if m:
                out[f"{folder}/{f.name}"] = names.dayRel(folder, m.group(1))
    d = brain / CARDS
    for f in sorted(d.glob("*.md")) if d.is_dir() else []:
        if OLD_CARD.match(f.name):
            out[f"{CARDS}/{f.name}"] = f"{CARDS}/{names.SESSION}-{f.name}"
    return out


def notes(brain: Path) -> list[str]:
    return [p.relative_to(brain).as_posix() for p in fsUtil.walkFiles(brain, SKIP) if p.suffix.lower() == ".md"]


def dayFirst(resolve, rels):
    """A bare day link ([[2026-12-21]]) means the plan (Obsidian's daily note) when both plans/ and diary/ have it."""
    have = {r.lower() for r in rels}

    def out(target: str, source: str):
        stem = target[:-3] if target.lower().endswith(".md") else target
        if "/" not in stem and f"plans/{stem}.md".lower() in have:
            return f"plans/{stem}.md"
        return resolve(target, source)
    return out


def relink(text: str, source: str, resolve, mapping: dict[str, str]) -> str:
    """text with every link to a moved note pointing at its new name (not inside code)."""
    lower = {k.lower(): v for k, v in mapping.items()}
    code = [(m.start(), m.end()) for m in CODE.finditer(text)]

    def inCode(at: int) -> bool:
        return any(a <= at < b for a, b in code)

    def newTarget(target: str) -> str | None:
        rel = resolve(target, source)
        new = lower.get(rel.lower()) if rel else None
        if not new:
            return None
        ext = ".md" if target.lower().endswith(".md") else ""
        oldStem = rel.rsplit("/", 1)[-1][:-3]
        newStem = new.rsplit("/", 1)[-1][:-3]
        clean = target[:-3] if ext else target
        # keep the style: same folder part as written, only the file name changes
        head = clean[: len(clean) - len(oldStem)] if clean.lower().endswith(oldStem.lower()) else None
        if head is None:
            return None
        return head + newStem + ext

    def swap(m: re.Match) -> str:
        if inCode(m.start()):
            return m.group(0)
        if m.group(1):  # [[target#heading|alias]]
            inner = m.group(2)
            cut = min([i for i in (inner.find("#"), inner.find("|")) if i >= 0], default=len(inner))
            target, rest = inner[:cut], inner[cut:]
            new = newTarget(target.strip())
            return m.group(0) if new is None else m.group(1) + new + rest + m.group(3)
        raw = m.group(5)
        angle = raw.startswith("<")
        target = raw[1:-1] if angle else raw
        path, hashPart = (target.split("#", 1) + [""])[:2]
        if re.match(r"^[a-z][a-z0-9+.-]*:", path, re.I) or not path.lower().endswith(".md"):
            return m.group(0)
        new = newTarget(path)
        if new is None:
            return m.group(0)
        new = new + ("#" + hashPart if hashPart else "")
        return m.group(4) + ("<" + new + ">" if angle else new) + m.group(6)

    return LINK.sub(swap, text)


def merged(new: str, old: str) -> str:
    """new with the lines of old it does not have, at its end (nothing of old is lost)."""
    have = set(new.splitlines())
    extra = [line for line in old.splitlines() if line.strip() and line not in have]
    return new if not extra else new.rstrip("\n") + "\n\n" + "\n".join(extra) + "\n"


def plan(brain: Path, ids: bool = False) -> list[str]:
    """What run() would do, one line each (deploy --check)."""
    return [f"rename {a} -> {b}" for a, b in moves(brain, ids).items()]


def run(brain: Path, ids: bool = False) -> list[str]:
    """Rename the old files and fix the links; report lines. Holds the locks of what it renames."""
    brain = Path(brain).resolve()
    mapping = moves(brain, ids)
    if not mapping:
        return []
    out = []
    with lock.held(brain, "cards"), lock.held(brain, "plans"), lock.held(brain, "notes"), lock.held(brain, "tasks"):
        rels = notes(brain)
        resolve = dayFirst(parse.resolver(rels), rels)
        for rel in rels:  # links first, while the old names still resolve
            path = brain / rel
            try:
                text = fsUtil.readText(path)
            except (OSError, UnicodeDecodeError):
                continue
            new = relink(text, rel, resolve, mapping)
            if new != text:
                fsUtil.atomicWrite(path, new, root=brain)
                out.append(f"links fixed: {rel}")
        from trash import trash  # noqa: PLC0415
        for old, new in mapping.items():
            src, dst = brain / old, brain / new
            if not src.is_file():
                continue
            if dst.exists():
                fsUtil.atomicWrite(dst, merged(fsUtil.readText(dst), fsUtil.readText(src)), root=brain)
                trash.moveOne(brain, src)
                out.append(f"merged {old} into {new} (old file in trash/)")
            else:
                src.rename(dst)
                out.append(f"renamed {old} -> {new}")
    return out
