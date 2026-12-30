"""Links brain writes by itself (K22, user 2026-12-17: written without asking), so notes connect in the graph.

  brain related [<note>...] [--all] [--preview]   ## Related block: notes that share this note's most telling words
  brain moc <folder> [--preview]                   ## Contents block: every note in the folder, in its hub note
  pass after a session (sessionEnd: sync's background job, or its own background process): notes changed since the
  last pass get their Related block; project folders with notes besides the project note get Contents; never run:
  everything (first pass on a machine, or older than FULL_EVERY days)

Only the marked block is written; text outside it is never changed, text of others inside it is moved above it, and a
note changed while its block was worked out is left alone (next pass). Block:
  <!-- brain:related start: written by brain, edits here are replaced -->
  ## Related
  - [[noteName]]
  <!-- brain:related end -->
Which notes get a block: SCOPE (projects/, knowledge/, resources/, areas/, tasks/) and day notes (plans/, diary/: a day points
at what it was about; a session card in diary/ gets none); never private/, archive/, inbox/, lastSessions/, memory/, templates/. Picks come only from
SCOPE (a day note is no topic): at most MAX_RELATED, each sharing at
least MIN_SHARED of the note's KEYWORDS most telling words (search/index.py) and scoring at least RELATIVE of the best;
a note already linked in the text is not listed again. No pick: the block is removed.
Contents hub: <folder>/<folderName>.md or <folder>/index.md (projects/<p>/<p>.md, areas/<a>/<a>.md); the pass
writes only into an existing hub, `brain moc <folder>` creates <folder>/<folderName>.md when there is none.
State (K6): <data>/links/<brain key>.json = {"lastPass": time, "lastFull": time, "wrote": {rel: file time}, "names": hash}.
"""

import hashlib
import json
import re
import time
from contextlib import nullcontext
from pathlib import Path

from core import fsUtil, lock, names, paths
from core.sections import BLOCKS, blockSpan, foreign, marks
from memory import cards
from links.parse import links as parseLinks, namer, resolver
from search import index

SCOPE = ("projects", "knowledge", "resources", "areas", "tasks")
DAYS = ("plans", "diary")
MAX_RELATED = 5
KEYWORDS = 10
MIN_SHARED = 3
RELATIVE = 0.4
FULL_EVERY = 7 * 86400


def stateFile(brain: Path) -> Path:
    return paths.DATA_DIR / "links" / (index.brainKey(brain) + ".json")


def readState(brain: Path) -> dict:
    try:
        data = json.loads(fsUtil.readText(stateFile(brain)))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def saveState(brain: Path, **values) -> None:
    stateFile(brain).parent.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(stateFile(brain), json.dumps({**readState(brain), **values}) + "\n")


def noteRels(rels) -> list[str]:
    """Without the conflict copies whose note is there: they go when the user has compared the two."""
    here = {r.rpartition("/")[2] for r in rels}
    return [r for r in rels if names.copyOf(r.rpartition("/")[2]) not in here]


def inScope(rel: str, days: bool = False) -> bool:
    parts = rel.split("/")
    return len(parts) > 1 and (parts[0] in SCOPE or days and parts[0] in DAYS and not cards.isMoved(rel)) and not fsUtil.isPrivate(rel)


def linkable(rel: str) -> bool:
    """[[...]] can name the note: one with these letters in its name is no link for Obsidian, nor for brain."""
    return not re.search(r"[\[\]|#^]", rel)


def withBlock(text: str, kind: str, heading: str, lines: list[str]) -> str:
    """text with its marked block set to lines (removed when lines is empty); appended at the end when new."""
    start, end = BLOCKS[kind]
    span = blockSpan(text, kind)
    block = f"{start}\n## {heading}\n" + "".join(f"{line}\n" for line in lines) + end if lines else ""
    if span:
        before, after = text[:span[0]], text[span[1]:]
        if own := foreign(text[span[0]:span[1]], kind):
            before = before.rstrip("\n") + ("\n" if before.strip() else "") + own + "\n\n"
        if not block:
            return before.rstrip("\n") + "\n" + after.lstrip("\n") if after.strip() else before.rstrip("\n") + "\n"
        return before + block + after
    if not block or marks(text, start) or marks(text, end):  # a mark without its pair: leave the note alone
        return text
    return text.rstrip("\n") + "\n\n" + block + "\n"


def outside(text: str) -> str:
    """The note's own text: without our blocks."""
    for kind in BLOCKS:
        span = blockSpan(text, kind)
        if span:
            text = text[:span[0]] + text[span[1]:]
    return text


def picks(ix: index.Index, rel: str, own: str, resolve, here: set[str]) -> list[str]:
    """rels of the notes related to rel (best first), out of here."""
    row = ix.content(rel)
    if not row:
        return []
    keys = index.keywords(ix, row[0] + "\n" + row[0] + "\n" + own, KEYWORDS)
    if len(keys) < MIN_SHARED:
        return []
    terms = [w for w, _ in keys]
    hits = [h for h in ix.query(" OR ".join(index.quote(w) for w in terms), 25, private=False, skip=[rel],
                                tops=list(SCOPE), quick=True) if inScope(h["path"]) and h["path"] in here]
    linked = {t for kind, t in parseLinks(own, rel, resolve) if kind == "note"}
    out = []
    best = hits[0]["score"] if hits else 0
    for h in hits:
        if h["score"] < best * RELATIVE or len(out) == MAX_RELATED:
            break
        if h["path"] in linked or h["path"].endswith("/index.md") or not linkable(h["path"]):
            continue  # linked already, or a hub (index) note
        if ix.shared(h["path"], terms) >= MIN_SHARED:
            out.append(h["path"])
    return out


def read(path: Path) -> tuple[int, str] | None:
    """(file time, text) of a note to write into; None when it cannot be read, or is not UTF-8 (brain doctor --fix): what
    another program wrote in its code page is not ours to change."""
    try:
        return path.stat().st_mtime_ns, fsUtil.readText(path)
    except (OSError, UnicodeDecodeError):
        return None


def write(brain: Path, rel: str, before: str, after: str, stamp: int) -> bool:
    """Write after, unless the note changed since it was read (stamp: its mtime then), or is read-only or held open by
    another program: one such note never stops the others."""
    path = brain / rel
    try:
        if path.stat().st_mtime_ns != stamp:
            return False
        fsUtil.atomicWrite(path, after, root=brain, keepNewlines=True, expect=before)
        return True
    except (OSError, fsUtil.WriteRefused):
        return False


def hubOf(brain: Path, folder: str, create: bool = False) -> str | None:
    """rel of the folder's hub note."""
    name = folder.rstrip("/").rsplit("/", 1)[-1]
    for rel in (f"{folder}/{name}.md", f"{folder}/index.md"):
        if (brain / rel).is_file():
            return rel
    return f"{folder}/{name}.md" if create else None


def contentsLines(folder: str, hub: str, rels: list[str], name) -> list[str]:
    return [f"- [[{name(r)}]]" for r in sorted(rels) if r.startswith(folder + "/") and r != hub and linkable(r) and not fsUtil.isPrivate(r)]


def folderMoved(brain: Path, old: str, new: str) -> None:
    """The notes of a folder that went to archive/ (no pass writes there): brain's own blocks name the new place."""
    for path in (brain / new).rglob("*.md"):
        note = read(path)
        text = note[1] if note else ""
        for kind in BLOCKS:
            if span := blockSpan(text, kind):
                text = text[:span[0]] + text[span[0]:span[1]].replace(f"- [[{old}/", f"- [[{new}/") + text[span[1]:]
        if note and text != note[1]:
            write(brain, path.relative_to(brain).as_posix(), note[1], text, note[0])


def changedNotes(brain: Path, since: float, wrote: dict | None = None) -> list[str]:
    """Notes changed since then; not those whose last change was our own block (wrote: rel -> file time)."""
    found = {rel: st for rel, _, st in index.visible(brain)}
    return [rel for rel in noteRels(found) if inScope(rel, days=True) and found[rel].st_mtime > since
            and (wrote or {}).get(rel) != found[rel].st_mtime_ns]


def deadLinks(brain: Path) -> list[str]:
    """The notes whose Related block names a note that is gone (deleted, renamed) or a conflict copy. Looked for only when
    a note came or went since the last pass."""
    rels = noteRels([rel for rel, _, _ in index.visible(brain)])
    now = hashlib.sha1("\n".join(sorted(r for r in rels if inScope(r))).encode("utf-8", "replace")).hexdigest()
    if readState(brain).get("names") == now:
        return []
    resolve, out = resolver(rels), []
    here = [r for r in rels if inScope(r, days=True)]
    for rel, found in zip(here, fsUtil.sideBySide(lambda rel: read(brain / rel), here)):
        if found and (span := blockSpan(found[1], "related")):
            named = [resolve(x, rel) for x in re.findall(r"(?m)^- \[\[(.+)\]\]", found[1][span[0]:span[1]])]
            out += [] if all(named) else [rel]
    saveState(brain, names=now)
    return out


def edits(ix: index.Index, notes: list[str] | None, rels: list[str], name) -> list[tuple]:
    """(rel, stamp, text, new text, number of links) of each note whose Related block changes. Nothing is written yet."""
    resolve, here = resolver(rels), set(rels)
    out = []
    done: set[str] = set()
    targets = sorted({r for r in (notes if notes is not None else rels) if inScope(r, days=True) and r in here})
    while targets:  # a changed note's picks are looked at once more: the new note may belong in their blocks
        batch, targets = targets, []
        done.update(batch)
        for rel, found in zip(batch, fsUtil.sideBySide(lambda rel: read(ix.brain / rel), batch)):
            if found is None:
                continue
            stamp, text = found
            chosen = picks(ix, rel, outside(text), resolve, here)
            if notes is not None and rel in notes:
                targets += [c for c in chosen if c not in done and c not in targets]
            new = withBlock(text, "related", "Related", [f"- [[{name(r)}]]" for r in chosen])
            if new != text:
                out.append((rel, stamp, text, new, len(chosen)))
    return out


def run(brain: Path, notes: list[str] | None = None, preview: bool = False, contents: bool = True, hold=nullcontext) -> list[str]:
    """Update Related blocks of notes (None: all in scope) and Contents of project/area folders. Report lines.
    hold: a context manager to write in (a lock); finding the links, the slow part, needs none: a note that changed
    since is left for the next pass."""
    brain = Path(brain).resolve()

    def work(ix: index.Index) -> tuple:
        rels = noteRels([r for (r,) in ix.con.execute("SELECT rel FROM files")])
        name = namer(rels)
        return rels, name, edits(ix, notes, rels, name)
    rels, name, found = index.using(brain, work)
    report, ours = [], []
    from undo import journal  # noqa: PLC0415
    folders = sorted({"/".join(r.split("/")[:2]) for r in rels
                      if r.split("/")[0] in ("projects", "areas") and r.count("/") >= 2}) if contents else []
    hubs = [hub for folder in folders if (hub := hubOf(brain, folder))]
    with hold(), nullcontext() if preview else journal.others(brain, "links", [e[0] for e in found] + hubs):  # no session's work
        wrote = fsUtil.sideBySide(lambda e: preview or write(brain, e[0], e[2], e[3], e[1]), found)
        for (rel, _, _, _, links), ok in zip(found, wrote):
            report.append((f"related: {rel} ({links} links)" if links else f"related: {rel} (block removed)")
                          + ("" if ok else " skipped: changed meanwhile, read-only or in use"))
            ours += [rel] if ok else []
        for folder in folders:
            report += moc(brain, folder, preview, rels=rels, create=False, name=name, ours=ours)
        if not preview:
            remember(brain, ours)
    return report


def remember(brain: Path, ours: list[str]) -> None:
    """The file times of what brain wrote itself: the next pass does not look at it again, and it is no session's work
    (memory/cardReminder.py)."""
    if not ours:
        return
    from memory import cardReminder  # noqa: PLC0415
    times = {}
    for rel in ours:
        try:
            times[rel] = (brain / rel).stat().st_mtime_ns
        except OSError:
            continue
    try:
        saveState(brain, wrote=times)
        cardReminder.recordWrites([brain / rel for rel in ours])
    except OSError:
        pass  # disposable (K6): at worst the next pass looks at them once more


def moc(brain: Path, folder: str, preview: bool = False, rels: list[str] | None = None, create: bool = True,
        name=None, ours: list | None = None) -> list[str]:
    """## Contents block in the folder's hub note. ours: the hub is added when it was written."""
    brain = Path(brain).resolve()
    folder = folder.replace("\\", "/").strip("/")
    if rels is None:
        rels = noteRels([rel for rel, _, _ in index.visible(brain)])
    if not folder or fsUtil.isPrivate(folder + "/") or folder.split("/")[0] in ("trash", ".brain"):
        return [f"moc: {folder or '(root)'}: not a note folder"]
    hub = hubOf(brain, folder, create)
    if hub is None:
        return []
    lines = contentsLines(folder, hub, rels, name or namer(rels))
    path = brain / hub
    exists = path.is_file()
    if not lines and not exists:
        return [f"moc: {folder}: no notes"]
    found = read(path) if exists else (0, f"# {folder.rsplit('/', 1)[-1]}\n")
    if found is None:
        return [f"moc: {hub}: not readable as UTF-8 (brain doctor)"]
    stamp, text = found
    if not lines and not blockSpan(text, "contents"):
        return []
    new = withBlock(text, "contents", "Contents", lines)
    if new == text:
        return []
    line = f"contents: {hub} ({len(lines)} notes)"
    if not preview:
        if exists:
            if not write(brain, hub, text, new, stamp):
                return [line + " skipped: changed meanwhile, read-only or in use"]
        else:
            fsUtil.atomicWrite(path, new, root=brain, expect=None)
        if ours is not None:
            ours.append(hub)
    return [line]


def afterSession(brain: Path, hold=nullcontext) -> list[str]:
    """The pass after a session, one at a time: while one runs, it goes once more for the sessions that ended meanwhile.
    hold: see run."""
    if not index.available():
        return []
    asked, report = lock.lockPath(brain, "linksAsked"), []
    asked.parent.mkdir(parents=True, exist_ok=True)
    asked.touch()
    while asked.exists():
        try:
            with lock.held(brain, "links", 0):
                asked.unlink(missing_ok=True)
                report += onePass(brain, hold)
        except lock.Busy:
            break
    return report


def onePass(brain: Path, hold) -> list[str]:
    """Changed notes since the last pass (all of them now and then)."""
    st = readState(brain)
    full = time.time() - float(st.get("lastFull") or 0) > FULL_EVERY
    now = time.time()  # before the pass: a note changed while it runs is looked at next time
    wrote = st.get("wrote")
    dead = deadLinks(Path(brain).resolve())
    notes = None if full else [*changedNotes(brain, float(st.get("lastPass") or 0), wrote if isinstance(wrote, dict) else {}), *dead]
    report = run(brain, notes, hold=hold)
    saveState(brain, lastPass=now, lastFull=now if full else st.get("lastFull", 0))
    return report


def orphans(brain: Path) -> list[str]:
    """Notes in SCOPE with no link in or out (doctor)."""
    rels = [rel for rel, _, _ in index.visible(Path(brain).resolve())]
    resolve = resolver(rels)
    linked: set[str] = set()
    for rel in rels:
        if fsUtil.isPrivate(rel) or rel.startswith("templates/"):
            continue
        try:
            text = fsUtil.readNote(Path(brain) / rel)
        except OSError:
            continue
        found = [t for kind, t in parseLinks(text, rel, resolve) if kind == "note" and t != rel]
        if found:
            linked.add(rel)
            linked.update(found)
    return sorted(r for r in noteRels(rels) if inScope(r) and r not in linked and not r.endswith("/index.md"))


def remove(brain: Path, preview: bool = False) -> list[str]:
    """Take every block brain wrote out of the notes (undo of this feature); preview: only which."""
    out = []
    brain = Path(brain).resolve()
    for rel, path, _ in index.visible(brain):
        if (found := read(Path(path))) is None:
            continue
        stamp, text = found
        new = text
        for kind in BLOCKS:
            new = withBlock(new, kind, "", [])
        if new != text and (preview or write(brain, rel, text, new, stamp)):
            out.append(rel)
    return out

