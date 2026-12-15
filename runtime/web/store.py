"""The web server's only way to the brain's notes: what may be shown is decided here, in one place.

Never shown: private/ (any depth), trash/, inbox/.raw/, system folders (.brain, .git, .claude, .codex, .agents,
.obsidian). Only .md notes. Writes go through fsUtil.atomicWrite (inside the brain only) under a lock.
"""

from datetime import date, datetime
from pathlib import Path

from core import fsUtil, lock

HIDDEN = frozenset({".brain", ".git", ".claude", ".codex", ".agents", ".obsidian", "trash", "private", ".raw",
                    "__pycache__", "node_modules"})
MAX_READ = 2_000_000  # bytes: a bigger file is not a note


class NotAllowed(ValueError):
    """The path is hidden from the web view, not a note, or outside the brain."""


class Store:
    def __init__(self, brain: Path, clock=datetime.now):
        self.brain = Path(brain).resolve()
        self.clock = clock

    def now(self) -> datetime:
        return self.clock()

    def today(self) -> date:
        return self.clock().date()

    # --- reading ---
    def rel(self, path: Path) -> str:
        return path.relative_to(self.brain).as_posix()

    def notes(self, folder: str = ""):
        """(rel, path) of every visible note under folder ('' = whole brain), sorted."""
        root = self.brain / folder if folder else self.brain
        if folder and self.hiddenRel(folder):
            return
        if not root.is_dir():
            return
        for path in fsUtil.walkFiles(root, HIDDEN):
            if path.suffix.lower() == ".md":
                yield self.rel(path), path

    @staticmethod
    def hiddenRel(rel: str) -> bool:
        return any(part in HIDDEN for part in Path(rel).parts)

    def path(self, rel: str) -> Path:
        """The note at rel, or NotAllowed."""
        rel = (rel or "").replace("\\", "/").strip("/")
        if not rel or rel.startswith("/") or ":" in rel or any(p in ("", ".", "..") for p in rel.split("/")):
            raise NotAllowed("badPath")
        if self.hiddenRel(rel) or not rel.lower().endswith(".md"):
            raise NotAllowed("hidden")
        path = self.brain / rel
        if not fsUtil.inside(path, self.brain) or fsUtil.isLink(path):
            raise NotAllowed("outside")
        return path

    def read(self, rel: str) -> str:
        path = self.path(rel)
        if not path.is_file():
            raise NotAllowed("missing")
        if path.stat().st_size > MAX_READ:
            raise NotAllowed("tooBig")
        return path.read_bytes().decode("utf-8-sig", errors="replace")

    def text(self, path: Path) -> str:
        """A file the server itself chose (already visible); empty when missing or unreadable."""
        try:
            if path.stat().st_size > MAX_READ:
                return ""
            return path.read_bytes().decode("utf-8-sig", errors="replace")
        except OSError:
            return ""

    # --- writing ---
    def write(self, rel: str, text: str, lockName: str) -> None:
        path = self.path(rel)
        with lock.held(self.brain, lockName):
            fsUtil.atomicWrite(path, text, root=self.brain)

    def update(self, rel: str, change, lockName: str, start: str = "") -> str:
        """Read the note (start if missing), apply change(text) -> text, write it back, all under one lock."""
        path = self.path(rel)
        with lock.held(self.brain, lockName):
            old = path.read_bytes().decode("utf-8-sig") if path.is_file() else start
            new = change(old)
            if new != old:
                fsUtil.atomicWrite(path, new, root=self.brain)
            return new

    def fromTemplate(self, name: str, day: str) -> str:
        """templates/<name>.md with its date tags filled, or a plain `# day` heading."""
        template = self.brain / "templates" / f"{name}.md"
        text = self.text(template) if template.is_file() else ""
        if not text:
            return f"# {day}\n"
        for tag in ("{{date:YYYY-MM-DD}}", "{{date}}", "{{title}}"):
            text = text.replace(tag, day)
        return text
