"""The web server's only way to the brain's notes: what may be shown is decided here, in one place.

Never shown: trash/, inbox/.raw/, system folders (.brain, .git, .claude, .codex, .agents, .obsidian).
private/ (any depth) is shown to the user (decided 2026-12-16: the web is the user's own view; agents still never
read it); Store(showPrivate=False) hides it. Only .md notes. Writes go through fsUtil.atomicWrite (inside the brain
only) under a lock, are kept for `brain undo` (undo/journal.py: one "web" session per day) and mark the brain for
the sync service's next turn. Delete = trash/ (K17).
"""

import hashlib
import os
import threading
import time
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from core import fsUtil, lock

HIDDEN = frozenset({".brain", ".git", ".claude", ".codex", ".agents", ".obsidian", "trash", ".raw",
                    "__pycache__", "node_modules"})
PRIVATE = "private"
MAX_READ = 2_000_000  # bytes: a bigger file is not a note
MAX_PATH = 4096  # letters; following the folders of a longer one takes seconds
FRESH = 300  # seconds a slow check counts (Store.checked)


class NotAllowed(ValueError):
    """The path is hidden from the web view, not a note, or outside the brain."""


class Store:
    def __init__(self, brain: Path, clock=datetime.now, showPrivate: bool = True):
        self.brain = Path(brain).resolve()
        self.clock = clock
        self.server = False  # web/app.py: in server mode this is not the user's own computer
        self.hidden = HIDDEN if showPrivate else HIDDEN | {PRIVATE}
        self.previews: dict = {}  # rel -> (mtime, size, first line): the list of notes reads only what changed
        self.hashes: dict = {}  # rel -> ((mtime, size), hash of its bytes, first line): panels/offline.py
        self.checks: dict = {}  # name -> (mark, time, answer) of checked()
        self.checking: dict = defaultdict(threading.Lock)  # name -> who works it out now

    def now(self) -> datetime:
        return self.clock()

    def today(self) -> date:
        return self.clock().date()

    # --- reading ---
    def rel(self, path: Path) -> str:
        return path.relative_to(self.brain).as_posix()

    def notes(self, folder: str = ""):
        """(rel, path) of every visible note under folder ('' = whole brain), sorted."""
        root, cut = self.brain / folder if folder else self.brain, len(str(self.brain).rstrip(os.sep)) + 1
        if folder and self.hiddenRel(folder):
            return
        if not root.is_dir():
            return
        for path in fsUtil.walkFiles(root, self.hidden):
            if path.suffix.lower() == ".md":
                yield str(path)[cut:].replace(os.sep, "/"), path

    def folders(self) -> list[str]:
        """Every visible folder (any depth), empty ones too: the user's folders show before they hold a note.
        Hidden ones, dot folders and linked folders never show."""
        out = []
        for top, dirs, _ in os.walk(self.brain):
            dirs[:] = sorted(d for d in dirs if d not in self.hidden and not d.startswith(".")
                             and not fsUtil.isLink(os.path.join(top, d)))
            out.extend(self.rel(Path(top) / d) for d in dirs)
        return sorted(out)

    def hiddenRel(self, rel: str) -> bool:
        """Windows ignores case and trailing dots and spaces: "Trash", "trash." and "TRASH " are trash too."""
        names = {h.casefold() for h in self.hidden}
        return any(part.rstrip(". ").casefold() in names for part in Path(rel).parts)

    def realHidden(self, path: Path) -> bool:
        """The real place of path (links and junctions followed) is hidden or outside the brain."""
        try:
            real = path.resolve()
            return not fsUtil.inside(real, self.brain) or self.hiddenRel(real.relative_to(self.brain).as_posix())
        except (OSError, ValueError):
            return True

    def isPrivate(self, rel: str) -> bool:
        return PRIVATE in rel.replace("\\", "/").lower().split("/")

    def path(self, rel: str) -> Path:
        """The note at rel, or NotAllowed."""
        rel = (rel or "").replace("\\", "/").strip("/")
        if len(rel) > MAX_PATH or not rel or rel.startswith("/") or ":" in rel or any(p in ("", ".", "..") or p != p.rstrip(". ")
                                                                for p in rel.split("/")):
            raise NotAllowed("badPath")
        if self.hiddenRel(rel) or not rel.lower().endswith(".md"):
            raise NotAllowed("hidden")
        path = self.brain / rel
        if not fsUtil.inside(path, self.brain) or fsUtil.isLink(path) or self.realHidden(path):
            raise NotAllowed("outside")
        return path

    def anyPath(self, rel: str) -> Path:
        """Any visible file or folder at rel (the Files browser), or NotAllowed: no hidden or dot part, inside the
        brain, no link. '' is the brain itself."""
        rel = (rel or "").replace("\\", "/").strip("/")
        if not rel:
            return self.brain
        if len(rel) > MAX_PATH:
            raise NotAllowed("badPath")
        parts = rel.split("/")
        if ":" in rel or any(p in ("", ".", "..") or p.startswith(".") or p != p.rstrip(". ") for p in parts) \
                or self.hiddenRel(rel):
            raise NotAllowed("hidden")
        path = self.brain / rel
        if not fsUtil.inside(path, self.brain) or fsUtil.isLink(path) or self.realHidden(path):
            raise NotAllowed("outside")
        return path

    def read(self, rel: str) -> str:
        path = self.path(rel)
        if not path.is_file():
            raise NotAllowed("missing")
        if path.stat().st_size > MAX_READ:
            raise NotAllowed("tooBig")
        raw = fsUtil.currentBytes(path)
        if raw is None:
            raise NotAllowed("missing")
        return fsUtil.decode(raw).replace("\r\n", "\n")

    def text(self, path: Path) -> str:
        """A file the server itself chose (already visible), LF; empty when missing or unreadable."""
        try:
            if path.stat().st_size > MAX_READ:
                return ""
            return fsUtil.decode(fsUtil.currentBytes(path) or b"").replace("\r\n", "\n")
        except OSError:
            return ""

    def mark(self) -> str:
        """Another one when any file of the brain changed: names, sizes and times (no file is read)."""
        h, todo = hashlib.sha1(), [str(self.brain)]
        while todo:
            try:
                with os.scandir(todo.pop()) as found:
                    for e in found:
                        if e.is_dir(follow_symlinks=False):
                            todo += [] if e.name in (".git", "__pycache__") or fsUtil.isLink(e.path) else [e.path]
                        else:
                            st = e.stat(follow_symlinks=False)
                            h.update(f"{e.path}|{st.st_size}|{st.st_mtime_ns}\n".encode("utf-8", "surrogatepass"))
            except OSError:
                pass
        return h.hexdigest()

    def checked(self, name: str, check, again: bool = False):
        """check() reads the whole brain (seconds): done once for all who ask at the same time, and again only when a file
        changed, a new day began, FRESH seconds passed or the user asks for it (again)."""
        with self.checking[name]:
            mark, now = f"{self.today()} {self.mark()}", time.monotonic()
            known = self.checks.get(name)
            if again or known is None or known[0] != mark or now - known[1] > FRESH:
                known = self.checks[name] = (mark, now, check())
            return known[2]

    # --- writing ---
    def journal(self, rels: list[str]) -> None:
        """Before a write: the file's first state of the day for `brain undo` (never stops the write)."""
        try:
            from undo import journal  # noqa: PLC0415
            journal.fromEnvironment(self.brain, rels)
        except Exception:
            pass

    def trash(self, rel: str, lockName: str, check=lambda: None) -> str:
        """Move a visible note to trash/ (K17); returns its trash path. TrashError when refused. check: may refuse by raising; it
        looks under the lock, so nothing the page writes comes between the look and the move."""
        from trash import trash  # noqa: PLC0415
        path = self.path(rel)
        with lock.held(self.brain, lockName):
            if not path.is_file():
                raise trash.TrashError("notFound", rel)
            check()
            self.journal([rel])
            dst = trash.moveOne(self.brain, path)
        return dst

    def write(self, rel: str, text: str, lockName: str) -> None:
        path = self.path(rel)
        with lock.held(self.brain, lockName):
            self.journal([rel])
            path.parent.mkdir(parents=True, exist_ok=True)
            fsUtil.atomicWrite(path, text, root=self.brain)

    def update(self, rel: str, change, lockName: str, start: str | None = "") -> str:
        """Read the note (LF; start if missing, None: it must be there), apply change(text) -> text, write it back, all under
        one lock; never over what sync or an agent wrote in between (fsUtil.rewrite)."""
        path = self.path(rel)
        with lock.held(self.brain, lockName):
            return fsUtil.rewrite(path, change, self.brain, start, lambda: self.journal([rel]))

    def fromTemplate(self, name: str, day: str) -> str:
        """templates/<name>.md with its date tags filled, or a plain `# day` heading."""
        template = self.brain / "templates" / f"{name}.md"
        text = self.text(template) if template.is_file() else ""
        if not text:
            return f"# {day}\n"
        for tag in ("{{date:YYYY-MM-DD}}", "{{date}}", "{{title}}"):
            text = text.replace(tag, day)
        return text
