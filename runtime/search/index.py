"""Full-text search over the brain's notes: SQLite FTS5, BM25 ranking, English stemming (porter: "decided" finds
"decide", "connections" finds "connect"). Standard library only.

The index is disposable (K6): <data>/search/<brain key>/index.sqlite; deleted or damaged, it is rebuilt from the notes
at the next search (using()). sync() brings it up to date: only notes whose size or mtime changed are read again.

Indexed: every .md note the web view may show (web/store.py HIDDEN: no trash/, inbox/.raw/, system folders); private/
is indexed with a flag, so agent-facing callers (recall, related) leave it out and the user's own views may show it.
Columns: name (the file name's words, also written together: nameWords), title (file name split at camelCase, path
folders, first heading, frontmatter tags/aliases; weight 5) and body (the text without frontmatter; weight 1), plain
(the words with a dotless i, written with i: the tokenizer folds s, g, u, o, c with their marks, but not this letter; a
search finds a word typed either way).

  search(brain, query, limit, private=False, skip=())  ranked hits: path, score, snippet, title; notes whose name has
                                                       all the words first
  using(brain, work)                                   work(index) on a current index, whatever state the file is in
  related(brain, rel, limit)                           notes that share the rarest words of this one
  keywords(index, text, n)                             the n most telling words of a text (rare in the brain)
"""

import hashlib
import itertools
import math
import os
import re
import sqlite3
import time
from pathlib import Path

from core import fsUtil, paths
from core.sections import fences

HIDDEN = frozenset({".brain", ".git", ".claude", ".codex", ".agents", ".obsidian", "trash", ".raw",
                    "__pycache__", "node_modules"})
PRIVATE = "private"
MAX_BYTES = 2_000_000  # a bigger .md file is no note
SCHEMA = 7  # bump to rebuild every index after a change of columns or tokenizer
WEIGHTS = "1.0, 5.0, 1.0, 1.0"  # bm25 weights: name, title, body, plain
WAIT = 5.0  # seconds for another process that writes the index
MAX_PIECES = 12  # of a file name; a longer one is no name anybody types
WORD = re.compile(r"[^\W_]+(?:[-'\u2019][^\W_]+)*", re.UNICODE)
ENDING = re.compile(r"(?<=[^\W_]{2})['\u2019](?!t\Z)[^\W_]+\Z")  # Ahmet'in, Ahmet's: the name is searched; O'Reilly, can't stay whole
CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
DIGITS = re.compile(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])")
FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
HEADING = re.compile(r"^#{1,6}[ \t]+(.+)$", re.M)
COMMENT = re.compile(r"^[ \t]*<!--(?:(?!-->).)*-->[ \t]*$", re.M | re.S)  # a template's hint on lines of its own: nobody's words
OUR_BLOCK = re.compile(r"<!-- brain:(\w+) start[^\n]*-->(?:(?!<!-- brain:\1 start).)*?<!-- brain:\1 end -->", re.S)  # links/auto.py: not indexed
STOP = frozenset("""a about above after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing done down during each few for from further had has have having
he her here hers him his how i if in into is it its just like make made me more most my no nor not now of off on once
only or other our out over own same she should so some such than that the their them then there these they this those
through to too under until up us use used very was we were what when where which while who whom why will with would
you your yours yet new get got one two see need want let note notes file files today yesterday tomorrow
bir ve ile bu şu o da de mi mı mu mü ne için gibi ama fakat çok daha en her hiç ben sen biz siz onlar var yok olan
olarak sonra önce şimdi bunu şunu bana sana yani ki ya veya hem""".split())


def brainKey(brain: Path) -> str:
    return hashlib.sha1(str(Path(brain).resolve()).lower().encode("utf-8")).hexdigest()[:12]


def indexFile(brain: Path) -> Path:
    return paths.DATA_DIR / "search" / brainKey(brain) / "index.sqlite"


def available() -> bool:
    try:
        con = sqlite3.connect(":memory:")
        con.execute("CREATE VIRTUAL TABLE t USING fts5(a, tokenize='porter unicode61')")
        con.close()
        return True
    except sqlite3.Error:
        return False


def ready(brain: Path) -> bool:
    """The index is built (not only begun, not of an older version): a hook may use it without a long wait."""
    try:
        con = sqlite3.connect(f"{indexFile(brain).as_uri()}?mode=ro", uri=True, timeout=0.2)
        try:
            return con.execute("PRAGMA user_version").fetchone()[0] == SCHEMA \
                and con.execute("SELECT 1 FROM files LIMIT 1").fetchone() is not None
        finally:
            con.close()
    except (sqlite3.Error, ValueError):
        return False


def splitName(name: str) -> str:
    """brainVsWebReport -> brain Vs Web Report (search finds a note by any part of its name)."""
    return CAMEL.sub(" ", re.sub(r"[-_.]+", " ", name))


def nameWords(stem: str) -> str:
    """The words of a file name and every run of them written together, so a note is found however its name is typed:
    howBackupsRotate -> how Backups Rotate howBackups howBackupsRotate BackupsRotate."""
    names = [stem] + ([stem.replace("\u0131", "i")] if "\u0131" in stem else [])
    out = []
    for name in names:
        words = DIGITS.sub(" ", CAMEL.sub(" ", re.sub(r"[\W_]+", " ", name))).split()[:MAX_PIECES]
        out += words + ["".join(words[i:j]) for i, j in itertools.combinations(range(len(words) + 1), 2) if j > i + 1]
    return " ".join(out)


def parts(rel: str, text: str) -> tuple[str, str]:
    """(title, body) of a note; the link blocks brain writes (links/auto.py) and comments are left out: they are no content."""
    text = OUR_BLOCK.sub("", text)
    if "<!--" in text:
        code = fences(text)[0]
        text = COMMENT.sub(lambda m: m[0] if any(a <= m.start() < b for a, b in code) else "", text)
    body, front = text, ""
    m = FRONT.match(text)
    if m:
        front, body = m.group(1), text[m.end():]
    extra = []
    for line in front.splitlines():
        key, _, value = line.partition(":")
        if key.strip().lower() in ("tags", "aliases", "title", "project"):
            extra.append(value.strip(" []"))
    head = HEADING.search(body)
    p = Path(rel)
    title = " ".join([splitName(p.stem), *(splitName(x) for x in p.parent.parts), head.group(1) if head else "",
                      *extra])
    return title, body


def buildLater(brain: Path) -> bool:
    """No index yet: build it in a background process (hooks never wait for it). True if one was started.
    BRAIN_NO_BACKGROUND=1 (deploy --trial, tests) starts nothing: a background process would keep the folder in use."""
    if os.environ.get("BRAIN_NO_BACKGROUND") or not available() or ready(brain):
        return False
    import host  # here only: it costs ~25 ms of imports (xml, urllib)
    host.detach(["-I", str(Path(__file__).resolve().parent.parent / "brain.py"), "search", "--reindex",
                 "--brain", str(brain)])
    return True


def visible(brain: Path):
    """(rel, path, stat) of every indexable note (rel by string slicing: Path.relative_to costs 0.1 ms a file)."""
    root = str(brain).rstrip("\\/")
    for top, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in HIDDEN and not fsUtil.isLink(os.path.join(top, d))]  # no junctions
        for name in files:
            if name.lower().endswith(".md"):
                path = os.path.join(top, name)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                if st.st_size <= MAX_BYTES:
                    yield path[len(root) + 1:].replace("\\", "/"), path, st


def busy(e: sqlite3.Error) -> bool:
    """Another process writes the index: no reason to throw it away."""
    return "locked" in str(e) or "busy" in str(e)


def discard(brain: Path) -> bool:
    """Remove a damaged index (only a cache); False if another program holds it. The -wal first: a new file must not
    take over what an old one left."""
    try:
        for suffix in ("-wal", "-shm", ""):
            Path(str(indexFile(brain)) + suffix).unlink(missing_ok=True)
        return True
    except OSError:
        return False


def using(brain: Path, work, wait: float | None = None):
    """work(index) on a current index. A damaged one is built again; one that cannot be used now (locked for long, held by
    another program, no place to write it) is built in memory for this once."""
    for attempt in range(2):
        try:
            with Index(brain, wait=WAIT if wait is None else wait) as ix:
                ix.sync()
                return work(ix)
        except sqlite3.DatabaseError as e:
            if busy(e) or attempt or not discard(brain):
                break
        except OSError:
            break
    with Index(brain, ":memory:") as ix:
        ix.sync()
        return work(ix)


def noteText(path: str) -> str | None:
    try:
        return fsUtil.readNote(path)
    except OSError:
        return None


class Index:
    def __init__(self, brain: Path, file: Path | str | None = None, wait: float = WAIT):
        self.brain = Path(brain).resolve()
        self.file = file or indexFile(self.brain)
        self.sets: dict[str, set[int]] = {}  # having()
        self.con = self.open(wait)

    def open(self, wait: float) -> sqlite3.Connection:
        if self.file != ":memory:":
            Path(self.file).parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.file, timeout=wait)
        end = time.monotonic() + wait
        try:
            while True:
                try:
                    con.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError as e:  # several open a new file at once: SQLite does not wait here
                    if not busy(e) or time.monotonic() > end:
                        raise
                    time.sleep(0.02)
            if con.execute("PRAGMA user_version").fetchone()[0] != SCHEMA:
                con.execute("BEGIN IMMEDIATE")  # two processes at once: the second finds it made
                if con.execute("PRAGMA user_version").fetchone()[0] != SCHEMA:
                    for sql in ("DROP TABLE IF EXISTS notes", "DROP TABLE IF EXISTS files",
                                """CREATE VIRTUAL TABLE notes USING fts5(rel UNINDEXED, top UNINDEXED, private UNINDEXED,
                                   name, title, body, plain, tokenize='porter unicode61 remove_diacritics 2')""",
                                "CREATE TABLE files(rel TEXT PRIMARY KEY, id INTEGER, mtime INTEGER, size INTEGER)",
                                f"PRAGMA user_version={SCHEMA}"):
                        con.execute(sql)
                con.commit()
            return con
        except BaseException:
            con.close()
            raise

    def close(self) -> None:
        self.con.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # --- keeping it current ---
    def sync(self) -> dict:
        """Read changed notes, drop removed ones. Returns counts (also in self.counts)."""
        self.counts = self.update()
        self.sets.clear()
        return self.counts

    def update(self) -> dict:
        notes = list(visible(self.brain))
        known = self.known()
        if len(notes) == len(known) and all(known.get(rel, (0,))[1:] == (st.st_mtime_ns, st.st_size) for rel, _, st in notes):
            return {"added": 0, "changed": 0, "removed": 0, "notes": len(notes)}
        try:
            self.con.execute("BEGIN IMMEDIATE")  # one writer: two that both saw a note as new would add it twice, and the
        except sqlite3.OperationalError as e:    # second copy stayed findable after the note moved to private/
            if known and busy(e):  # another process brings it up to date right now: what is there will do
                return {"added": 0, "changed": 0, "removed": 0, "notes": len(known)}
            raise
        try:
            counts = self.write(notes, self.known())
            self.con.commit()
            return counts
        except BaseException:
            self.con.rollback()
            raise

    def known(self) -> dict:
        return {rel: (i, m, s) for rel, i, m, s in self.con.execute("SELECT rel, id, mtime, size FROM files")}

    def write(self, notes: list, known: dict) -> dict:
        seen, changed, added = set(), 0, 0
        cur = self.con.cursor()
        new = []
        for rel, path, st in notes:
            seen.add(rel)
            old = known.get(rel)
            if not (old and old[1] == st.st_mtime_ns and old[2] == st.st_size):
                new.append((rel, path, st, old))
        for (rel, path, st, old), text in zip(new, fsUtil.sideBySide(noteText, [n[1] for n in new])):
            if text is None:
                continue
            title, body = parts(rel, text)
            top = rel.split("/", 1)[0] if "/" in rel else ""
            private = 1 if fsUtil.isPrivate(rel) else 0
            if old:
                cur.execute("DELETE FROM notes WHERE rowid=?", (old[0],))
                changed += 1
            else:
                added += 1
            cur.execute("INSERT INTO notes(rel, top, private, name, title, body, plain) VALUES (?,?,?,?,?,?,?)",
                        (rel, top, private, nameWords(Path(rel).stem), title, body, plainWords(f"{title} {body}")))
            cur.execute("INSERT OR REPLACE INTO files(rel, id, mtime, size) VALUES (?,?,?,?)",
                        (rel, cur.lastrowid, st.st_mtime_ns, st.st_size))
        removed = [r for r in known if r not in seen]
        for rel in removed:
            cur.execute("DELETE FROM notes WHERE rowid=?", (known[rel][0],))
            cur.execute("DELETE FROM files WHERE rel=?", (rel,))
        return {"added": added, "changed": changed, "removed": len(removed), "notes": len(seen)}

    # --- reading ---
    def count(self) -> int:
        return self.con.execute("SELECT count(*) FROM files").fetchone()[0]

    def having(self, word: str) -> set[int]:
        """The notes (row ids) with this word; kept, the links pass asks for the same words again and again."""
        if word not in self.sets:
            self.sets[word] = {i for (i,) in self.con.execute("SELECT rowid FROM notes WHERE notes MATCH ?", (quote(word),))}
        return self.sets[word]

    def docFreq(self, word: str) -> int:
        return len(self.having(word))

    def shared(self, rel: str, words: list[str]) -> int:
        """How many of the words the note has."""
        row = self.con.execute("SELECT id FROM files WHERE rel=?", (rel,)).fetchone()
        return sum(row[0] in self.having(w) for w in words) if row else 0

    def content(self, rel: str) -> tuple[str, str] | None:
        """(title, body) as indexed. By row id: the notes table has no index on rel."""
        return self.con.execute("SELECT title, body FROM notes WHERE rowid=(SELECT id FROM files WHERE rel=?)",
                                (rel,)).fetchone()

    def query(self, expr: str, limit: int, private: bool, skip=(), tops=None, quick: bool = False) -> list[dict]:
        """quick (the links pass, thousands of queries): no snippet, no look whether the file is still there."""
        where, args = ["notes MATCH ?"], [expr]
        if not private:
            where.append("private = 0")
        if tops:
            deep = [t for t in tops if "/" in t]  # projects/shop: a folder in a folder
            where.append("(top IN (%s)%s)" % (",".join("?" * len(tops)), " OR substr(rel, 1, ?) = ?" * len(deep)))
            args += [*tops, *(x for t in deep for x in (len(t) + 1, t + "/"))]
        skip = list(skip)
        if skip:
            where.append("rel NOT IN (%s)" % ",".join("?" * len(skip)))
            args += skip
        sql = (f"SELECT rel, bm25(notes, 0, 0, 0, {WEIGHTS}) AS score, "
               + ("snippet(notes, 5, '', '', '...', 28)" if not quick else "''") +
               ", title FROM notes WHERE " + " AND ".join(where) +
               " ORDER BY score LIMIT ?")
        try:
            rows = self.con.execute(sql, (*args, limit)).fetchall()
        except sqlite3.OperationalError as e:
            if "syntax error" in str(e):  # a query FTS cannot parse: no hits rather than an error
                return []
            raise
        return [{"path": r, "score": round(-s, 3), "snippet": " ".join(sn.split()), "title": t}
                for r, s, sn, t in rows if quick or (self.brain / r).is_file()]  # moved (to private/) a moment ago: no hit


def plainWords(text: str) -> str:
    """The words of text that have a dotless i, with i instead."""
    return " ".join(w.replace("\u0131", "i") for w in WORD.findall(text) if "\u0131" in w) if "\u0131" in text else ""


def quote(word: str, prefix: bool = False) -> str:
    """An FTS5 term; a word with a dotless i also matches written with i."""
    return f"({quoted(word, prefix)} OR {quoted(word.replace(chr(0x131), 'i'), prefix)})" if "\u0131" in word else quoted(word, prefix)


def quoted(text: str, prefix: bool = False) -> str:
    return '"' + text.replace('"', '""').replace("\0", " ") + '"' + ("*" if prefix else "")


def phrase(text: str) -> str:
    """An FTS5 term for a "quoted phrase": each i typed may be a dotless one in the note (the column with plain words does
    not hold a phrase). With very many of them: all or none in a word."""
    if len(WORD.findall(text)) < 2 or not {"i", "\u0131"} & set(text.lower()):
        return quote(text)
    low = text.lower().replace("\u0131", "i")
    at = [m.start() for m in re.finditer("i", low)]
    if len(at) <= 6:
        forms = ["".join("\u0131" if x in chosen else c for x, c in enumerate(low))
                 for n in range(len(at) + 1) for chosen in map(set, itertools.combinations(at, n))]
    else:
        forms = [text.lower(), low]
        for w in dict.fromkeys(w for w in WORD.findall(low) if "i" in w):
            if len(forms) <= 32:
                forms += [f.replace(w, w.replace("i", "\u0131")) for f in forms]
    return "(" + " OR ".join(quoted(f) for f in dict.fromkeys(forms)) + ")"


def words(text: str) -> list[str]:
    """Search words of a text: lower case, no stop words, at least 2 characters (and not only digits)."""
    out = []
    for w in WORD.findall(text.replace("\u0130", "i")):  # its lower() is two characters
        p = ENDING.sub("", w.lower())
        if len(p) >= 2 and p not in STOP and not p.isdigit():
            out.append(p)
    return out


def expression(query: str, mode: str = "and", prefix: bool = False) -> str:
    """FTS5 query: "quoted phrases" kept, other words joined by AND (default) or OR; last word a prefix if asked."""
    query = query.replace("\u0130", "i")
    phrases = re.findall(r'"([^"]+)"', query)
    rest = re.sub(r'"[^"]*"|\.md\b', " ", query)
    terms = [phrase(p) for p in phrases if p.strip()]
    plain = [ENDING.sub("", x.lower()) for x in WORD.findall(rest)]
    for i, w in enumerate(plain):
        terms.append(quote(w, prefix and i == len(plain) - 1 and len(w) >= 2))
    return (" OR " if mode == "or" else " AND ").join(terms)


def search(brain: Path, query: str, limit: int = 30, private: bool = False, skip=(), prefix: bool = False,
           tops=None) -> list[dict]:
    """Ranked hits: notes with all words, those that have them in their name first; when none has them all, any word;
    when none has any, words that start so. Ranked by BM25."""
    every = expression(query, "and", prefix)
    if not every:
        return []
    typed = re.sub(r"[\W_]+", "", re.sub(r"\.md\b", "", query)).lower()

    def work(ix: Index) -> list[dict]:
        named = ix.query(f"name : ({every})", limit, private, skip, tops)
        named.sort(key=lambda h: re.sub(r"[\W_]+", "", Path(h["path"]).stem).lower() != typed)  # this very name first
        hits = named + ix.query(every, limit, private, [*skip, *(h["path"] for h in named)], tops)
        return hits[:limit] or ix.query(expression(query, "or", prefix), limit, private, skip, tops) \
            or ([] if prefix else ix.query(expression(query, "or", True), limit, private, skip, tops))
    return using(brain, work)


def keywords(ix: Index, text: str, n: int = 8) -> list[tuple[str, float]]:
    """The n words of text that best tell it apart: frequent in it, rare in the brain (tf * idf). A word in no note
    is useless for finding notes and is left out."""
    counts: dict[str, int] = {}
    for w in words(text):
        counts[w] = counts.get(w, 0) + 1
    total = max(ix.count(), 1)
    scored = []
    for w, tf in sorted(counts.items(), key=lambda kv: -kv[1])[:40]:
        df = ix.docFreq(w)
        if df == 0 or df > max(3, total * 0.5):  # in no note, or in half of them: tells nothing
            continue
        scored.append((w, (1 + math.log(tf)) * math.log(1 + total / df)))
    scored.sort(key=lambda x: -x[1])
    return scored[:n]


def related(brain: Path, rel: str, limit: int = 5) -> list[dict]:
    """Notes that share this note's most telling words; private/ never (related links go into notes)."""
    def work(own: Index) -> list[dict]:
        row = own.content(rel)
        if not row:
            return []
        keys = keywords(own, row[0] + "\n" + row[0] + "\n" + row[1], 10)
        if len(keys) < 2:
            return []
        expr = " OR ".join(quote(w) for w, _ in keys)
        return own.query(expr, limit, private=False, skip=[rel])
    return using(brain, work)
