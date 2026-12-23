"""What the brain's files looked like and who changed them: one SQLite file per brain, for `brain undo` (journal.py).

<data>/undo/<brain key>/undo.db (K6: losable), next to it brain.txt with the brain's path. A look at the brain (scan)
compares every file's size and times with the last look, reads only what changed and notes each change: rel, old state,
new state, whose it is. So a move, a deletion or a script's work is seen like any other change, whatever made it.
A state is the hash of the content, "" (no file) or "?<size>:<mtime>": the file is known but there is no copy of it
(private/, bigger than MAX_COPY, only in the cloud, held by another program, or not read yet: the time was up).
Not git: `git add` leaves nested repositories out, obeys ignore, attribute and line end settings, reads every file before
it answers and leaves its index.lock behind when killed. SQLite needs no other program and unlocks itself.
"""

import hashlib
import os
import shutil
import sqlite3
import stat
import time
import zlib
from pathlib import Path

from core import fsUtil, paths

KEEP_DAYS = 14
MAX_COPY = 5_000_000       # bytes: a bigger file is not copied
STORE_MAX = 300_000_000    # bytes: over it only files up to SMALL are still copied
HISTORY_MAX = 100_000_000  # bytes of old versions: over it the oldest changes are forgotten
SMALL = 250_000
CLAIM_MAX = 12 * 3600      # seconds: an announced write that never came
PARTS = frozenset({"sync", "links", "update", "cards"})  # brain itself, as `who` of a change (journal.others)
BUSY_MAX = 900             # seconds: brain itself was writing (others()) and got killed
WALK_MAX = 2.0             # seconds a hook may take to list the brain's files (about 100,000)
RACY = 2                   # seconds: a file this young may change again without a new time
SCHEMA = 1
FILE = "undo.db"
SYSTEM = frozenset({".brain", ".git", ".claude", ".codex", ".agents", ".obsidian", "trash"})  # right in the brain
SKIP = frozenset({".git", "node_modules", "__pycache__", ".venv"})  # anywhere
CLOUD = 0x1000 | 0x40000 | 0x400000  # Windows: offline, recall on open, recall on data access; reading would download it
TABLES = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID;
CREATE TABLE file(rel TEXT PRIMARY KEY, sig TEXT, state TEXT) WITHOUT ROWID;
CREATE TABLE blob(hash TEXT PRIMARY KEY, data BLOB);
CREATE TABLE change(id INTEGER PRIMARY KEY, time REAL, rel TEXT, old TEXT, new TEXT, who TEXT, exact INTEGER);
CREATE INDEX changeRel ON change(rel);
CREATE TABLE claim(rel TEXT, who TEXT, time REAL, edit INTEGER, PRIMARY KEY(rel, who)) WITHOUT ROWID;
CREATE TABLE session(id TEXT PRIMARY KEY, agent TEXT, session TEXT, seen REAL, running INTEGER DEFAULT 0,
  shell INTEGER DEFAULT 0, prompts INTEGER DEFAULT 0, stopped REAL DEFAULT 0, transcript TEXT DEFAULT '', about TEXT DEFAULT '');
"""


class TooSlow(Exception):
    """The brain has too many files to look at in the given time."""


def root(brain: Path) -> Path:
    from search.index import brainKey  # noqa: PLC0415  (one definition)
    return paths.DATA_DIR / "undo" / brainKey(brain)


def exists(brain: Path) -> bool:
    return (root(brain) / FILE).is_file()


def noCopy(state: str) -> bool:
    """The file was there, but nobody kept what was in it."""
    return state.startswith("?")


def stamp(st) -> str:
    return f"{st.st_size}:{st.st_mtime_ns}"


def walk(brain: Path, deadline: float) -> tuple[dict, list[str]]:
    """({rel: stat} of every file, folders that could not be read). Links are not followed or listed."""
    top = fsUtil.longPath(brain)
    found, unknown, stack = {}, [], [(top, "")]
    while stack:
        folder, before = stack.pop()
        if time.monotonic() > deadline:
            raise TooSlow
        try:
            with os.scandir(folder) as entries:
                for e in entries:
                    name = e.name
                    if name in SKIP or (not before and name.lower() in SYSTEM) or e.is_symlink():
                        continue
                    if name.startswith(fsUtil.TEMP_PREFIX) and name.endswith(fsUtil.TEMP_SUFFIX):
                        continue
                    rel = before + name
                    if not name.isascii():
                        try:
                            name.encode("utf-8")
                        except UnicodeEncodeError:  # a name no program here can write down
                            continue
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if not fsUtil.isLink(e.path):  # a junction says it is a folder
                                stack.append((e.path, rel + "/"))
                        elif e.is_file(follow_symlinks=False):
                            found[rel] = e.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    except OSError:
                        unknown.append(rel)
        except OSError as e:
            if not before:
                raise  # the brain itself: gone or not readable, which is no deletion of every note
            if not isinstance(e, FileNotFoundError):
                unknown.append(before)
    return found, unknown


class Store:
    """The brain's undo file for one step: `with Store(brain) as st` is one transaction; a killed process leaves
    neither half a step nor a lock."""

    def __init__(self, brain: Path, wait: float = 3.0):
        self.brain, self.wait = Path(brain).resolve(), wait
        self.folder = root(self.brain)
        self.now = time.time()
        self.left = 0  # files the last scan had no time to read

    def __enter__(self) -> "Store":
        for attempt in range(2):
            try:
                self.con = self.open()
                return self
            except sqlite3.DatabaseError as e:
                if attempt or not damaged(e):
                    raise
                self.drop()
        raise AssertionError

    def open(self) -> sqlite3.Connection:
        new = not (self.folder / FILE).is_file()
        self.folder.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.folder / FILE, timeout=self.wait, isolation_level=None)
        try:
            con.execute("PRAGMA synchronous=NORMAL")
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if not version:
                con.execute("PRAGMA auto_vacuum=INCREMENTAL")
                try:
                    con.execute("PRAGMA journal_mode=WAL")
                except sqlite3.OperationalError:
                    pass  # several hooks at the same first moment: one of them does it
            con.execute("BEGIN IMMEDIATE")
            version = con.execute("PRAGMA user_version").fetchone()[0]  # another process may have made the tables
            if version not in (0, SCHEMA):
                raise sqlite3.DatabaseError("undo.db of another version")
            if not version:
                for statement in TABLES.split(";\n"):
                    con.execute(statement)
                con.execute(f"PRAGMA user_version={SCHEMA}")
            if new:
                (self.folder / "brain.txt").write_text(str(self.brain), encoding="utf-8")
            return con
        except BaseException:
            con.close()
            raise

    def __exit__(self, kind, error, trace) -> None:
        try:
            self.con.execute("ROLLBACK" if kind else "COMMIT")
        except sqlite3.Error:
            if not kind:
                raise
        finally:
            self.con.close()
            if damaged(error):
                self.drop()

    def drop(self) -> None:
        """Throw a broken or outdated undo file away: it is only a record, and recording must go on."""
        for name in (FILE, FILE + "-wal", FILE + "-shm"):
            try:
                (self.folder / name).unlink(missing_ok=True)
            except OSError:
                pass  # another process has it open; it will come here too

    def rows(self, sql: str, *args) -> list[tuple]:
        return self.con.execute(sql, args).fetchall()

    def meta(self, key: str) -> str:
        found = self.rows("SELECT value FROM meta WHERE key=?", key)
        return found[0][0] if found else ""

    def setMeta(self, key: str, value: str) -> None:
        self.con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, value))

    # ---- looking at the brain ----

    def scan(self, running: list[str], by: str = "", rels: list[str] | None = None, limit: float | None = None,
             patient: bool = False) -> None:
        """Note what changed since the last look, in the whole brain or in rels. Whose change it is: the part of brain that
        writes this file now (journal.others), else the session that announced a write of it (claim), else `by` (brain itself
        is writing), else the running sessions (several: any of them may have made it), else nobody ("").
        limit: seconds for reading; what is left has no copy until the next look. Listing the files may take WALK_MAX,
        else TooSlow (patient, or without a limit: as long as it takes)."""
        start = time.monotonic()
        full = bool(self.meta("full"))
        self.con.execute("DELETE FROM claim WHERE time<?", (self.now - CLAIM_MAX,))
        self.con.execute(f"DELETE FROM claim WHERE time<? AND who IN ({','.join('?' * len(PARTS))})", (self.now - BUSY_MAX, *PARTS))
        if rels is None:
            found, unknown = walk(self.brain, start + (WALK_MAX if limit and not patient else 1e9))
            known = {rel: (sig, state) for rel, sig, state in self.con.execute("SELECT rel, sig, state FROM file")}
        else:
            found, unknown, known = {}, [], {}
            for rel in rels:
                known.update({r: (sig, state) for r, sig, state in self.rows("SELECT rel, sig, state FROM file WHERE rel=?", rel)})
                try:
                    if st := self.stat(rel):
                        found[rel] = st
                except OSError:
                    unknown.append(rel)
        claims: dict[str, list[tuple]] = {}
        for rel, who, edit in self.con.execute("SELECT rel, who, edit FROM claim ORDER BY who"):
            claims.setdefault(rel, []).append((who, edit))
        by = by or self.writing()
        big = self.size() > STORE_MAX
        deadline = start + limit if limit else 1e18
        self.left = 0
        todo = []
        for rel, st in found.items():
            sig = f"{stamp(st)}:{st.st_ctime_ns}"
            old = known.get(rel)
            if not old or old[0] != sig or (noCopy(old[1]) and self.copyable(rel, st, big)):
                todo.append((old is None and not full, st.st_size, rel, sig, st))  # changed files first, then small ones
        files, changes = [], []
        for first, _, rel, sig, st in sorted(todo, key=lambda t: t[:3]):
            state = self.read(rel, st, big, deadline)
            racy = "~" if abs(self.now - st.st_mtime) < RACY else ""
            files.append((rel, sig + racy, state))
            was = known[rel][1] if rel in known else ""
            if first or was == state:
                continue
            if noCopy(was) and was[1:] == stamp(st):  # the same file, read at last: no change
                self.con.execute("UPDATE change SET new=? WHERE rel=? AND new=?", (state, rel, was))
                self.con.execute("DELETE FROM change WHERE rel=? AND new=old", (rel,))
                continue
            changes.append((rel, was, state))
        gone = []
        for rel in known if rels is None else rels:
            if rel in found or any(rel == u or u.endswith("/") and rel.startswith(u) for u in unknown):
                continue
            was = known[rel][1] if rel in known else ""
            if was:
                changes.append((rel, was, ""))
            if rels is not None or (rel in claims and not was):
                files.append((rel, "", ""))  # known not to be there: a write of it is announced
            else:
                gone.append((rel,))
        for rel, old, new in changes:
            sure = [who for who, _ in claims.get(rel, ()) if who in PARTS] or \
                [who for who, edit in claims.get(rel, ()) if new or not edit]  # an edit never removes a file
            self.con.execute("INSERT INTO change(time, rel, old, new, who, exact) VALUES(?,?,?,?,?,?)",
                             (self.now, rel, old, new, " ".join(sure) or by or " ".join(running), len(sure) == 1))
        self.con.executemany("INSERT OR REPLACE INTO file VALUES(?,?,?)", files)
        self.con.executemany("DELETE FROM file WHERE rel=?", gone)
        self.con.executemany("DELETE FROM claim WHERE rel=?", [(rel,) for rel, _, _ in changes if rel in claims and not any(who in PARTS for who, _ in claims[rel])])
        if rels is None and not full:
            self.setMeta("full", "1")

    def stat(self, rel: str):
        """The file's stat as walk() gives it; None: there is no file of exactly this name (Windows also opens a.md as A.md)."""
        path = fsUtil.longPath(self.brain / rel)
        try:
            st = os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            return None
        if not stat.S_ISREG(st.st_mode):
            return None
        return st if os.name != "nt" or os.path.realpath(path).replace("\\", "/").endswith("/" + rel) else None

    def writing(self) -> str:
        """The part of brain that changes notes right now (journal.others), or ""."""
        found = self.meta("writing").split()
        if not found:
            return ""
        import host  # noqa: PLC0415  (its imports cost time in every hook)
        name, pid, since = found
        return name if self.now - float(since) < BUSY_MAX and host.alive(int(pid)) else ""

    def copyable(self, rel: str, st, big: bool) -> bool:
        return (st.st_size <= (SMALL if big else MAX_COPY) and not fsUtil.isPrivate(rel)
                and not getattr(st, "st_file_attributes", 0) & CLOUD)

    def read(self, rel: str, st, big: bool = False, deadline: float = 1e18) -> str:
        """The file's state; its content is kept."""
        none = "?" + stamp(st)
        if not self.copyable(rel, st, big):  # private/: no copy outside the brain, an agent could read it there
            return none
        if time.monotonic() > deadline:
            self.left += 1
            return none
        try:
            with open(fsUtil.longPath(self.brain / rel), "rb") as f:
                before = stamp(os.fstat(f.fileno()))
                data = f.read(MAX_COPY + 1)
                if stamp(os.fstat(f.fileno())) != before or len(data) > MAX_COPY:
                    return none  # being written right now
        except OSError:
            return none
        return self.keep(data)

    def keep(self, data: bytes) -> str:
        key = digest(data)
        if not self.rows("SELECT 1 FROM blob WHERE hash=?", key):
            self.con.execute("INSERT INTO blob VALUES(?,?)", (key, zlib.compress(data, 1)))
        return key

    def content(self, state: str) -> bytes | None:
        """The kept content of a state; None: there is none, or it is damaged."""
        found = self.rows("SELECT data FROM blob WHERE hash=?", state)
        try:
            data = zlib.decompress(found[0][0]) if found else None
        except zlib.error:
            return None
        return data if data is not None and digest(data) == state else None

    # ---- size ----

    def size(self) -> int:
        pages, free, page = (self.rows(f"PRAGMA {p}")[0][0] for p in ("page_count", "freelist_count", "page_size"))
        return (pages - free) * page

    def prune(self) -> None:
        """Forget changes older than KEEP_DAYS, more of them while there are too many old versions, and copies nothing
        needs any more."""
        cutoff = self.now - KEEP_DAYS * 86400
        self.con.execute("DELETE FROM change WHERE time<?", (cutoff,))
        self.con.execute("DELETE FROM session WHERE seen<?", (cutoff,))
        while True:
            self.con.execute("DELETE FROM blob WHERE hash NOT IN (SELECT state FROM file UNION SELECT old FROM change)")
            old = self.rows("SELECT SUM(LENGTH(data)) FROM blob WHERE hash NOT IN (SELECT state FROM file)")[0][0] or 0
            if old <= HISTORY_MAX:
                break
            count = self.rows("SELECT COUNT(*) FROM change")[0][0]
            self.con.execute("DELETE FROM change WHERE id IN (SELECT id FROM change ORDER BY id LIMIT ?)", (count // 5 + 1,))
        self.con.execute("PRAGMA incremental_vacuum").fetchall()


def digest(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=20).hexdigest()


def damaged(e) -> bool:
    """The undo file itself is broken (not only busy, full or not writable)."""
    return isinstance(e, sqlite3.DatabaseError) and type(e) is sqlite3.DatabaseError


# ---- leftovers ----

def gone(folder: Path) -> bool:
    """folder (<data>/undo/<key>) is the record of a brain that was deleted: brain.txt names a folder that is no brain
    any more, on a disk that is there (its parent folder is)."""
    try:
        brain = Path((folder / "brain.txt").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    return brain.is_absolute() and not paths.isBrain(brain) and brain.parent.is_dir()


def cleanFolders(brain: Path) -> None:
    """Remove what nobody can use any more under <data>/undo/: the records of deleted brains, of brains without a session
    for KEEP_DAYS (every change in them is too old), and this brain's journals from before 0.25 (a folder per session)."""
    mine, cutoff = root(brain), time.time() - KEEP_DAYS * 86400
    for folder in mine.parent.iterdir():
        try:
            if folder == mine:
                old = [p for p in folder.iterdir() if not p.name.startswith((FILE, "brain.txt")) and p.stat().st_mtime < cutoff]
            else:
                newest = max((p.stat().st_mtime for p in [folder, *folder.iterdir()]), default=0)
                old = [folder] if gone(folder) or newest < cutoff else []
            for p in old:
                if p.is_dir():
                    shutil.rmtree(fsUtil.longPath(p), **fsUtil.RMTREE_READONLY)
                else:
                    p.unlink()
        except OSError:
            continue  # in use: next time
