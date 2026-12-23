"""Session undo: what each agent session changed in the brain, and putting it back (`brain undo`).

One way for all three clients: a look at the whole brain (store.py) before and after every turn of a session. What
differs was changed in that turn, by whatever: an edit, `mv`, `rm`, a script, `brain trash`.
  - A turn begins with the user's message (UserPromptSubmit: Claude, Codex) and ends with Stop or SessionEnd. Antigravity
    has no message event: its turn begins at the session start or its last Stop, so the user's own changes between two
    answers count as its work.
  - An announced write is exact, also while other sessions run: Claude's Write/Edit (PreToolUse), brain's own commands
    run by Claude (`brain task ...`, its session id is in the environment) and the web page (WRITER: every write of a day
    is one session `web-<YYYYMMDD>`).
  - What brain itself writes (sync, the links pass, the card archive, an update) is no session's work: others().
  - A session that ends without a Stop (closed window) counts as running until it is idle for IDLE_MAX.
Undo goes back per file to the state before the session's first change. Skipped and named unless --force: a file somebody
changed after the session or in between, and one that another session running at the same time may have changed. Undo
never deletes: a file the session made goes to trash/, a file it changed goes there as a copy, a file it moved moves back.
An undo is a session too (agent "undo"), so it can be undone. private/ is never copied: only what the session itself
moved out of it, or made there by an exact write, can be put back.
"""

import os
import re
import shutil
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from core import fsUtil
from core.sections import ownLines
from undo import store
from undo.store import Store, noCopy

WRITER = ""  # a process that writes for the user, not an agent: "web" (the web server), "you" (the capture window)
LIMIT = 0.25  # seconds a hook may read changed files; the rest is read by a background process
IDLE_MAX = 2 * 3600  # seconds without a sign of life (hook, transcript): the session's turn is over
SETTLE = 2.0  # seconds after an announced write of the web page: it is done
TIDY_EVERY = 86400
READER_MAX = 10  # seconds without a step: the background reader is gone


def relIn(brain: Path, path: str, cwd=None) -> str | None:
    """rel of path inside the brain as it is written on disk (not a system folder), or None."""
    if os.name == "nt":
        path = re.sub(r"^/([a-zA-Z])(?=/|$)", r"\1:", path)  # Git Bash: /c/x
    try:
        p = Path(path)
        if not p.is_absolute():
            if not isinstance(cwd, str) or not cwd:
                return None
            p = Path(cwd) / p
        parts = Path(os.path.realpath(p)).relative_to(os.path.realpath(brain)).parts
    except (ValueError, OSError):
        return None
    if not parts or parts[0].lower() in store.SYSTEM or store.SKIP.intersection(parts):
        return None
    return "/".join(parts)


# ---- recording ----

def sessionOf(st: Store, agent: str, sid: str, transcript="") -> str:
    """The id of this session's record (made when missing), with a sign of life now."""
    found = st.rows("SELECT id FROM session WHERE agent=? AND session=?", agent, sid)
    ident = found[0][0] if found else f"{datetime.now():%Y-%m-%d-%H%M}-{agent}-{sid}"
    if not found:
        st.con.execute("INSERT INTO session(id, agent, session, seen) VALUES(?,?,?,?)", (ident, agent, sid, st.now))
    st.con.execute("UPDATE session SET seen=? WHERE id=?", (st.now, ident))
    if isinstance(transcript, str) and transcript:
        st.con.execute("UPDATE session SET transcript=? WHERE id=?", (transcript, ident))
    return ident


def running(st: Store) -> list[str]:
    """Sessions in the middle of a turn that may have changed files unannounced. Not a Claude session in the brain that has
    used no shell in this turn: its writes are all announced, the rest is the user's."""
    found = []
    for ident, agent, seen, shell, transcript in st.rows("SELECT id, agent, seen, shell, transcript FROM session WHERE running=1"):
        try:
            seen = max(seen, os.stat(transcript).st_mtime if transcript else 0)
        except OSError:
            pass
        if st.now - seen > IDLE_MAX:
            st.con.execute("UPDATE session SET running=0 WHERE id=?", (ident,))
            continue
        if shell or agent != "claude":
            found.append(ident)
    return found


def look(st: Store) -> bool:
    """One look at the brain inside a hook; False: too many files for the time a hook has."""
    try:
        st.scan(running(st), limit=None if os.environ.get("BRAIN_NO_BACKGROUND") else LIMIT)
        return True
    except store.TooSlow:
        return False


def quiet(step):
    """A hook step: undo must never disturb the agent's turn. `deploy --trial` (BRAIN_NO_SYNC) records nothing."""
    def safe(*args, **kw) -> None:
        if os.environ.get("BRAIN_NO_SYNC"):
            return
        try:
            step(*args, **kw)
        except sqlite3.OperationalError:
            pass  # busy or no room on the disk: this step is not recorded
        except Exception as e:
            from core import hookSafe  # noqa: PLC0415
            hookSafe.record("undo", e)
    return safe


def identOf(agent: str, data: dict) -> tuple[str, str]:
    from memory import cardReminder  # noqa: PLC0415
    return cardReminder.session8(agent, data), data.get("transcript_path") or data.get("transcriptPath") or ""


def outside(brain: Path, data: dict) -> bool:
    """The session works in another folder (a linked project): its shell commands are not announced there."""
    return relIn(brain, str(Path(str(data.get("cwd") or brain)) / "x")) is None


def begin(st: Store, brain: Path, agent: str, data: dict, prompt: bool) -> None:
    """The session's turn runs from now on (it may run already: a message sent meanwhile, a turn the user stopped)."""
    look(st)  # what changed until now belongs to whoever ran before
    ident = sessionOf(st, agent, *identOf(agent, data))
    st.con.execute("UPDATE session SET shell=MAX(?, shell*running), prompts=MAX(prompts, ?), running=1 WHERE id=?",
                   (int(outside(brain, data)), int(prompt), ident))


@quiet
def started(brain: Path, agent: str, data: dict) -> None:
    """SessionStart. Claude says later when a turn begins; the others are at work from here on (Codex runs it with the first message)."""
    with Store(brain) as st:
        if agent == "claude":
            look(st)
        else:
            begin(st, brain, agent, data, prompt=False)
        due = st.now - float(st.meta("tidied") or 0) > TIDY_EVERY
    if due or st.left:
        later(brain)


@quiet
def prompted(brain: Path, agent: str, data: dict) -> None:
    """UserPromptSubmit: a turn begins."""
    with Store(brain) as st:
        begin(st, brain, agent, data, prompt=True)
    if st.left:
        later(brain)


@quiet
def stopped(brain: Path, agent: str, data: dict, goesOn: bool = False) -> None:
    """Stop or SessionEnd: the turn is over (goesOn: a Stop hook sends the agent back to work)."""
    with Store(brain) as st:
        ident = sessionOf(st, agent, *identOf(agent, data))
        (was, prompts, before), = st.rows("SELECT running, prompts, stopped FROM session WHERE id=?", ident)
        if agent != "claude" or outside(brain, data):  # Claude in the brain: a turn without a shell only made exact writes
            st.con.execute("UPDATE session SET running=1 WHERE id=?", (ident,))
        done = look(st)
        if not was and not prompts and before and agent != "claude":  # no event told that this turn began
            st.con.execute("UPDATE change SET who=? WHERE who='' AND time>?", (ident, max(before, st.now - IDLE_MAX)))
        if done and not goesOn:
            st.con.execute("UPDATE session SET running=0, shell=0, stopped=? WHERE id=?", (st.now, ident))
            st.con.execute("DELETE FROM claim WHERE who=?", (ident,))
    if st.left:
        later(brain)


@quiet
def ended(brain: Path, agent: str, data: dict) -> None:
    """SessionEnd: a turn that was stopped by the user or cut off has no Stop."""
    if store.exists(brain):
        with Store(brain) as st:
            cut = st.rows("SELECT 1 FROM session WHERE agent=? AND session=? AND running=1", agent, identOf(agent, data)[0])
        if cut:
            stopped(brain, agent, data)


@quiet
def preToolUse(data: dict, brain: Path) -> None:
    """Claude PreToolUse: announce the file of a Write/Edit; a shell command may change anything."""
    from safety import secretScan  # noqa: PLC0415
    tool = data.get("tool_name")
    toolInput = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    if tool in secretScan.EDIT_TOOLS and isinstance(toolInput.get("file_path"), str):
        rel = relIn(brain, toolInput["file_path"], data.get("cwd"))
        if rel:
            note(brain, "claude", identOf("claude", data)[0], [rel], edit=True)
    elif tool in secretScan.SHELL_TOOLS:
        with Store(brain) as st:
            ident = sessionOf(st, "claude", *identOf("claude", data))
            if not st.rows("SELECT 1 FROM session WHERE id=? AND running=1 AND shell=1", ident):
                begin(st, brain, "claude", data, prompt=False)  # the first in this turn: what was changed until now is not its
                st.con.execute("UPDATE session SET shell=1 WHERE id=?", (ident,))
        if st.left:
            later(brain)


def note(brain: Path, agent: str, sid: str, rels: list[str], new: bool = False, edit: bool = False) -> None:
    """Before a write: keep each file as it is and expect the session's change. new: files just made (names.claim),
    still empty. edit: a Write or Edit, which never removes a file."""
    if rels:
        with Store(brain) as st:
            announce(st, sessionOf(st, agent, sid), rels, new, edit)


def announce(st: Store, who: str, rels: list[str], new: bool, edit: bool = False) -> None:
    if new:
        st.con.executemany("INSERT OR IGNORE INTO file VALUES(?,'','')", [(rel,) for rel in rels])
    else:
        st.scan(running(st), rels=rels)
    st.con.executemany("INSERT OR REPLACE INTO claim VALUES(?,?,?,?)", [(rel, who, st.now, edit) for rel in rels])


def settle(brain: Path, agent: str, sid: str, rels: list[str]) -> None:
    """The announced writes are done: what somebody does to these files from now on is not this session's."""
    if not Path(brain).is_dir():
        return
    with Store(brain) as st:
        st.scan(running(st), rels=rels)
        ident = sessionOf(st, agent, sid)
        st.con.executemany("DELETE FROM claim WHERE rel=? AND who=?", [(rel, ident) for rel in rels])


def fromEnvironment(brain: Path, rels: list[str], new: bool = False) -> None:
    """brain's own write commands announce their files: run by Claude (CLAUDE_CODE_SESSION_ID in the environment) for
    that session, in the web server (WRITER = "web") for the page's session of the day (`brain undo <YYYYMMDD>`). The
    capture window, or a command no agent can have run: the user's ("you"), not of a session that happens to work."""
    if WRITER == "web":
        sid = f"{datetime.now():%Y%m%d}"
        note(brain, WRITER, sid, rels, new)
        if not os.environ.get("BRAIN_NO_BACKGROUND"):
            import threading  # noqa: PLC0415
            timer = threading.Timer(SETTLE, quiet(settle), (brain, WRITER, sid, rels))
            timer.daemon = True
            timer.start()
        return
    clean = "".join(c for c in os.environ.get("CLAUDE_CODE_SESSION_ID", "") if c.isascii() and (c.isalnum() or c in "-_"))
    if clean and not WRITER:  # the capture window's process has the id of the session that switched it on
        note(brain, "claude", clean[:8], rels, new)
    elif store.exists(brain):
        with Store(brain) as st:
            # Antigravity has no message event: after its first answer nothing says that it works again
            if WRITER or not st.rows("SELECT 1 FROM session WHERE running=1 AND agent!='claude' OR agent='antigravity' AND seen>?",
                                     st.now - IDLE_MAX):
                announce(st, "you", rels, new)


@contextmanager
def others(brain: Path, name: str, rels=None):
    """brain itself changes notes in here (name: one of store.PARTS): that is no session's work.
    rels: the only notes it changes, so what an agent does in the meantime stays its own; the block may add some to the set
    it gets. Without them everything that changes in here counts as brain's (short steps only)."""
    marked, touched = [], set(rels or ())

    @quiet
    def before() -> None:
        if store.exists(brain):  # no agent was ever recorded here: nothing to tell apart
            with Store(brain, wait=10) as st:
                if rels is None:
                    look(st)
                    st.setMeta("writing", f"{name} {os.getpid()} {st.now:.0f}")
                else:
                    announce(st, name, sorted(touched), new=False)
            marked.append(True)

    @quiet
    def after() -> None:
        with Store(brain, wait=10) as st:
            st.scan([], by=name, rels=None if rels is None else sorted(touched))
            if rels is None:
                st.setMeta("writing", "")
            else:
                st.con.execute("DELETE FROM claim WHERE who=?", (name,))
    before()
    try:
        yield touched
    finally:
        if marked:
            after()


# ---- in the background ----

def later(brain: Path) -> None:
    """tidy() in a process of its own: a hook does not wait for it."""
    if not os.environ.get("BRAIN_NO_BACKGROUND"):
        import host  # noqa: PLC0415
        host.detach(["-I", str(store.paths.RUNTIME / "brain.py"), "undo", "--tidy", "--brain", str(brain)])


def tidy(brain: Path) -> None:
    """Read what the hooks had no time for, in small steps (they wait for the file); once a day forget what is old."""
    left, same = -1, 0
    while same < 3:
        with Store(brain, wait=30) as st:
            if left < 0 and st.now - float(st.meta("reading") or 0) < READER_MAX:
                return  # another one is at it
            st.setMeta("reading", f"{st.now:.3f}")
            st.scan(running(st), limit=LIMIT, patient=True)
        same = same + 1 if st.left == left else 0
        left = st.left
        if not left:
            break
        time.sleep(LIMIT / 2)
    with Store(brain, wait=30) as st:
        st.setMeta("reading", "0")
        due = st.now - float(st.meta("tidied") or 0) > TIDY_EVERY
        if due:
            st.setMeta("tidied", f"{st.now:.0f}")
            st.prune()
    if due:
        store.cleanFolders(Path(brain))


# ---- reading ----

def sessions(brain: Path) -> list[dict]:
    """Every session that changed something, the last change first: id, agent, session, about, last, files (rel -> True)."""
    with Store(brain, wait=10) as st:
        try:
            st.scan(running(st))  # also what the running turn did until now
        except OSError:
            pass
        files: dict[str, dict] = {}
        last: dict[str, tuple] = {}
        for number, when, rel, who in st.rows("SELECT id, time, rel, who FROM change ORDER BY id"):
            for ident in who.split():
                files.setdefault(ident, {})[rel] = True
                last[ident] = (number, when)
        found = [{"id": ident, "agent": agent, "session": sid, "about": about, "last": last.get(ident, (0, 0)),
                  "files": files.get(ident, {})}
                 for ident, agent, sid, about in st.rows("SELECT id, agent, session, about FROM session")]
    return sorted(found, key=lambda s: s["last"], reverse=True)


def find(brain: Path, ident: str | None) -> dict | None:
    """The session named by its id or its last part; without a name the agent's own session (Claude) when it changed
    something, else the agent session that worked last (the web page and an undo only by name)."""
    found = sessions(brain)
    if ident:
        return next((s for s in found if ident in (s["id"], s["session"]) or s["id"].endswith("-" + ident)), None)
    found = [s for s in found if s["files"] and s["agent"] not in ("undo", "web")]
    mine = os.environ.get("CLAUDE_CODE_SESSION_ID", "")[:8]
    return next((s for s in found if s["agent"] == "claude" and s["session"] == mine), found[0] if found else None)


def label(who: str) -> str:
    """Who changed a file, in words, from a change's `who`."""
    out = []
    for w in who.split():
        parts = w.split("-", 5)  # 2026-12-22-1530-claude-ab12cd34, or a part of brain (others)
        agent, sid = parts[-2:] if len(parts) > 1 else (w, w)
        out.append({"web": "the web page", "undo": f"undo {sid}", "you": "you", "sync": "sync (another machine)",
                    "links": "brain's links", "cards": "brain's card archive", "update": "a brain update"}.get(agent)
                   or f"session {agent} {sid}")
    return " or ".join(out) or "you or another program"


def bare(text: bytes) -> set[str]:
    """Its own lines without list marks and boxes: a text that was moved may be a list there."""
    return {x for line in ownLines(text) if (x := re.sub(r"^(?:(?:[-*+>]|\d{1,2}[.)]|\[[ xX]\])\s+)+", "", line))}


def readPrivate(path: Path) -> bytes:
    """Its text, only to compare: nothing of it is printed or kept."""
    try:
        with open(path, "rb") as f:
            start = f.read(4096)
            return b"" if b"\0" in start or os.fstat(f.fileno()).st_size > store.MAX_COPY else start + f.read()
    except OSError:
        return b""


def plan(brain: Path, s: dict) -> list[dict]:
    """What undo would do, per file: rel, action (restore | trash | recreate | move | skip), old and now (states), to (move:
    the old place), why, conflict (somebody else's work would go too), exact (only announced writes), secret (a file in
    private/: not to be named), hidden (its text is not to be shown)."""
    with Store(brain, wait=10) as st:
        now = {rel: (state, sig) for rel, sig, state in st.rows("SELECT rel, sig, state FROM file")}
        rows: dict[str, list] = {}
        came, changed = [], {}  # files that came to private/: (time, path, size); path -> the last time it changed there
        for rel, old, new, who, exact, when in st.rows("SELECT rel, old, new, who, exact, time FROM change ORDER BY id"):
            if rel in s["files"]:
                rows.setdefault(rel, []).append((old, new, who, exact, when))
            if new and fsUtil.isPrivate(rel):
                changed[rel] = when
                came += [] if old else [(when, rel, new[1:].partition(":")[0])]
        begun = min((c[4] for chain in rows.values() for c in chain if s["id"] in c[2].split()), default=0)
        texts = {}

        def linesOf(state: str) -> set[str]:
            text = b"" if not state or noCopy(state) else st.content(state) or b""
            return bare(text)

        def madePrivate(rel: str, chain: list) -> bool:
            """Text of it went to private/, so it is not to be shown to an agent: a file came there as it went, with its name or
            size; or a file there holds what it had and has no more, half of the lines or, if it changed since this session
            began, one line."""
            last, new, *_, went = chain[-1]
            size = last[1:].partition(":")[0] if noCopy(last) else str(len(st.content(last) or b"")) if last else ""
            had = next((c[0] for c in chain if s["id"] in c[2].split()), "")  # what undo would bring back
            mine = (linesOf(last) | linesOf(had)) - linesOf(new)
            if not new and any(abs(when - went) < SETTLE and (of == size or path.rpartition("/")[2].lower() == rel.rpartition("/")[2].lower())
                               for when, path, of in came):
                return True
            for path in there if mine else ():
                if path not in texts:
                    texts[path] = bare(readPrivate(Path(brain) / path))
                both, late = mine & texts[path], changed.get(path, 0) >= begun - SETTLE
                if any(len(x) > 7 for x in both) and (late or 2 * len(both) >= len(mine)) or late and both and 2 * len(both) >= len(mine):
                    return True
            return False
        there = [rel for rel, (state, _) in now.items() if state and fsUtil.isPrivate(rel)]
        private = {rel for rel, chain in rows.items() if not fsUtil.isPrivate(rel) and madePrivate(rel, chain)}
    items, first = [], {}
    for rel, chain in sorted(rows.items()):
        mine, last = [c for c in chain if s["id"] in c[2].split()], chain[-1][1]
        if not mine:
            continue
        old, state = mine[0][0], now.get(rel, ("", ""))[0]
        first[rel] = mine[0][1]
        item = {"rel": rel, "old": old, "now": state, "why": "", "exact": all(c[3] for c in mine),
                "secret": fsUtil.isPrivate(rel) and not mine[0][3]}
        if item["secret"]:  # the user's own area: only an exact write is surely the session's
            item.update(action="skip", why="private")
        elif state == old:
            item.update(action="skip", why="is as it was before the session")
        elif not old:
            item["action"] = "trash"
        elif noCopy(old):
            item.update(action="skip", why="private: no copy is kept" if fsUtil.isPrivate(rel) else
                        "no copy is kept (too big, in use by a program, or changed before brain had read it)")
        else:
            item["action"] = "restore" if state else "recreate"
        chain = [c for c in chain if c[2] != "links"] or chain  # brain's own blocks: the next links pass writes them again
        start = len(chain)
        while start and s["id"] in chain[start - 1][2].split():
            start -= 1
        if last != state:
            item["conflict"] = "changed later by " + label("")
        elif start == len(chain):
            item["conflict"] = "changed later by " + label(chain[-1][2])
        elif chain[start][0] != old:
            item["conflict"] = f"{label(chain[start - 1][2])} changed it in between"
        elif shared := {w for c in mine for w in c[2].split()} - {s["id"], "links"}:
            item["conflict"] = f"may be the work of {label(' '.join(sorted(shared)))}, which ran at the same time"
        if rel in private:
            item.update(conflict="it went to private/", hidden=True)
        items.append(item)
    pairMoves(items, first, now)
    return items


def pairMoves(items: list[dict], first: dict, now: dict) -> None:
    """A file that is gone and a new one that began with the same content are one move."""
    news = [i for i in items if i["action"] == "trash"]
    for gone in [i for i in items if i["old"] and not i["now"]]:
        old = gone["old"]
        same = [n for n in news if old in (first[n["rel"]], n["now"]) or noCopy(old) and now[n["rel"]][1].startswith(old[1:] + ":")]
        # a folder took the place of the file, or the file that of the folder: no move, what is new goes first
        for n in [n for n in same if f"{n['rel']}/".startswith(gone["rel"] + "/") or gone["rel"].startswith(n["rel"] + "/")]:
            same.remove(n)
            if noCopy(old):  # the only copy there is: it stays
                n.update(action="skip", why=gone["why"])
                news.remove(n)
        if not same:
            if on := next((i for i in items if not i["old"] and not i["now"] and first[i["rel"]] == old and i.get("conflict")), None):
                gone["conflict"] = f"it went to {on['rel']}, {on['conflict']}"
            continue
        name = gone["rel"].rsplit("/", 1)[-1]
        new = next((n for n in same if n["rel"].rsplit("/", 1)[-1] == name), same[0])
        news.remove(new)
        if conflict := new.get("conflict") or gone.get("conflict"):
            new["conflict"] = gone["conflict"] = conflict
        if new["now"] == old or noCopy(old):  # still the same file, or the only copy there is
            new.update(action="move", to=gone["rel"], why="" if noCopy(old) is noCopy(new["now"]) or gone["secret"]
                       else "its text stays as it is now: no older copy is kept")
            items.remove(gone)
        else:
            new["why"] = f"moved from {gone['rel']} and changed"


# ---- undoing ----

def stateNow(st: Store, rel: str) -> str:
    try:
        found = st.stat(rel)
    except OSError:
        return "?"
    return st.read(rel, found) if found else ""


def place(brain: Path, rel: str) -> Path:
    """The path of a file in the brain (WriteRefused: it leads out of it), spelled so that Windows takes any length."""
    fsUtil.check(brain / rel, brain)
    return Path(fsUtil.longPath(brain / rel))


def toTrash(brain: Path, rel: str, stamp: str, move: bool) -> str:
    """move: the file goes, to trash/<time>-undo/; else its version of now to trash/<time>-replaced/: sync/guard.py tells the two apart."""
    from trash import trash  # noqa: PLC0415
    base = Path(fsUtil.longPath(brain))
    kept = trash.freePlace(base, rel, f"{stamp}-{'undo' if move else 'replaced'}").relative_to(base).as_posix()  # never over an earlier undo's copy
    dst = place(brain, kept)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if move:
        fsUtil.replace(place(brain, rel), dst)
        dropEmpty(brain, rel)
    else:
        shutil.copy2(place(brain, rel), dst)
    return kept


def dropEmpty(brain: Path, rel: str) -> None:
    """Folders left empty by taking a file away, but not the brain's own top folders."""
    for folder in list(Path(rel).parents)[:-2]:
        try:
            Path(fsUtil.longPath(brain / folder)).rmdir()
        except OSError:
            return  # not empty


def dropEmptyTree(path: Path) -> None:
    """A folder took the place of the file that comes back: it goes when there is no file in it, else OSError."""
    if path.is_dir() and not fsUtil.isLink(path):
        for folder, _, _ in os.walk(path, topdown=False):
            os.rmdir(folder)


def apply(brain: Path, s: dict, items: list[dict], force: bool = False) -> list[str]:
    """Undo the items; returns what was done, a line per file. Recorded as a session of its own (undo-<time>)."""
    brain = Path(brain).resolve()
    stamp, sid = datetime.now().strftime("%Y-%m-%d-%H%M"), f"{int(time.time() * 1000):x}"[-8:]
    report, todo = [], []
    for it in items:
        if it["action"] != "skip" and it.get("conflict") and not force:
            report.append(f"skipped {it['rel']}: {it['conflict']} (--force undoes it too)")
        elif it["action"] != "skip":
            todo.append(it)
    if not todo:
        return report
    rels = [rel for it in todo for rel in (it["rel"], it.get("to")) if rel]
    note(brain, "undo", sid, rels)
    with Store(brain, wait=10) as st:
        st.con.execute("UPDATE session SET about=? WHERE agent='undo' AND session=?", (s["id"], sid))
        olds = {it["old"]: st.content(it["old"]) for it in todo if it["action"] in ("restore", "recreate")}
        changed = {it["rel"] for it in todo if stateNow(st, it["rel"]) != it["now"]}
    order = {"trash": 0, "move": 1, "restore": 2, "recreate": 2}  # a new file may stand where an old one belongs
    queue, waited = sorted(todo, key=lambda it: order[it["action"]]), []
    for it in queue:
        rel = it["rel"]
        try:
            path = place(brain, rel)
            if rel in changed:
                report.append(f"skipped {rel}: it was changed just now; run brain undo again")
            elif it["action"] == "trash":
                report.append(f"{rel}: made by the session, moved to {toTrash(brain, rel, stamp, True)}")
            elif it["action"] == "move":
                to = place(brain, it["to"])
                dropEmptyTree(to)
                if to.exists() and not to.samefile(path):  # samefile: only upper and lower case differ
                    if it not in waited:  # another move may free the place
                        waited.append(it)
                        queue.append(it)
                    else:
                        report.append(f"skipped {rel}: there is a new file at its old place {it['to']}")
                    continue
                to.parent.mkdir(parents=True, exist_ok=True)
                fsUtil.replace(path, to)
                dropEmpty(brain, rel)
                report.append(f"moved {rel} back to {it['to']}")
            elif olds[it["old"]] is None:
                report.append(f"failed {rel}: its old copy is gone or damaged; the file stays as it is")
            else:
                dropEmptyTree(path)
                if not it["now"] and path.exists():  # Windows: M0.md of somebody else stands where m0.md was
                    report.append(f"skipped {rel}: there is a new file at its place")
                    continue
                there = path.read_bytes() if path.exists() else None  # a long undo: a sync turn may have come in between
                if there is not None and not store.noCopy(it["now"]) and store.digest(there) != it["now"]:
                    raise fsUtil.Changed(rel)
                kept = toTrash(brain, rel, stamp, False) if there is not None else None
                fsUtil.atomicWrite(path, olds[it["old"]], expect=there)
                report.append(f"restored {rel}" + (f" (the session's version: {kept})" if kept else ""))
        except fsUtil.Changed:
            report.append(f"skipped {rel}: it was changed just now; run brain undo again")
        except (OSError, fsUtil.WriteRefused) as e:
            report.append(f"failed {rel}: {fsUtil.hidePrivate(str(e))}")
    try:
        settle(brain, "undo", sid, rels)
    except sqlite3.Error:
        pass  # announced already: the next look at the brain records it
    report.append(f"to take this undo back: brain undo {sid} --apply")
    return report
