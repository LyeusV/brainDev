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
at what it was about); never private/, archive/, inbox/, lastSessions/, memory/, templates/. Picks come only from
SCOPE (a day note is no topic): at most MAX_RELATED, each sharing at
least MIN_SHARED of the note's KEYWORDS most telling words (search/index.py) and scoring at least RELATIVE of the best;
a note already linked in the text is not listed again. No pick: the block is removed.
Contents hub: <folder>/<folderName>.md or <folder>/index.md (projects/<p>/<p>.md, areas/<a>/<a>.md); the pass
writes only into an existing hub, `brain moc <folder>` creates <folder>/<folderName>.md when there is none.
State (K6): <data>/links/<brain key>.json = {"lastPass": time, "lastFull": time}.
"""

import json
import re
import time
from pathlib import Path

from core import fsUtil, paths
from core.sections import BLOCKS, blockSpan
from links.parse import links as parseLinks, resolver, wikiName
from search import index

SCOPE = ("projects", "knowledge", "resources", "areas", "tasks")
DAYS = ("plans", "diary")
MAX_RELATED = 5
KEYWORDS = 10
MIN_SHARED = 3
RELATIVE = 0.4
FULL_EVERY = 7 * 86400
OURS = re.compile(r"^- \[\[[^\]\n]*\]\]\s*$")  # a line of our blocks


def stateFile(brain: Path) -> Path:
    return paths.DATA_DIR / "links" / (index.brainKey(brain) + ".json")


def readState(brain: Path) -> dict:
    try:
        data = json.loads(fsUtil.readText(stateFile(brain)))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def inScope(rel: str, days: bool = False) -> bool:
    parts = rel.split("/")
    return len(parts) > 1 and (parts[0] in SCOPE or days and parts[0] in DAYS) and not fsUtil.isPrivate(rel)


def foreign(block: str, kind: str) -> str:
    """Text inside the marks that brain did not write (an agent or an older version put it there): never wiped, it goes
    above the block."""
    lines = block[len(BLOCKS[kind][0]):-len(BLOCKS[kind][1])].split("\n")
    return "\n".join(x for x in lines if x not in ("## Related", "## Contents") and not OURS.match(x)).strip("\n")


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
    if not block or start in text or end in text:  # a mark without its pair: leave the note alone
        return text
    return text.rstrip("\n") + "\n\n" + block + "\n"


def outside(text: str) -> str:
    """The note's own text: without our blocks."""
    for kind in BLOCKS:
        span = blockSpan(text, kind)
        if span:
            text = text[:span[0]] + text[span[1]:]
    return text


def picks(ix: index.Index, rel: str, own: str, resolve) -> list[str]:
    """rels of the notes related to rel (best first)."""
    row = ix.con.execute("SELECT title FROM notes WHERE rel=?", (rel,)).fetchone()
    if not row:
        return []
    keys = index.keywords(ix, row[0] + "\n" + row[0] + "\n" + own, KEYWORDS)
    if len(keys) < MIN_SHARED:
        return []
    terms = [w for w, _ in keys]
    hits = [h for h in ix.query(" OR ".join(index.quote(w) for w in terms), 25, private=False, skip=[rel],
                                tops=list(SCOPE)) if inScope(h["path"])]
    linked = {t for kind, t in parseLinks(own, rel, resolve) if kind == "note"}
    out = []
    best = hits[0]["score"] if hits else 0
    for h in hits:
        if h["score"] < best * RELATIVE or len(out) == MAX_RELATED:
            break
        if h["path"] in linked or h["path"].endswith("/index.md"):
            continue  # linked already, or a hub (index) note
        shared = sum(1 for w in terms if ix.con.execute(
            "SELECT count(*) FROM notes WHERE rel=? AND notes MATCH ?", (h["path"], index.quote(w))).fetchone()[0])
        if shared >= MIN_SHARED:
            out.append(h["path"])
    return out


def write(brain: Path, rel: str, before: str, after: str, stamp: int) -> bool:
    """Write after, unless the note changed since it was read (stamp: its mtime then)."""
    path = brain / rel
    try:
        if path.stat().st_mtime_ns != stamp or fsUtil.readText(path) != before:
            return False
    except OSError:
        return False
    fsUtil.atomicWrite(path, after, root=brain)
    return True


def hubOf(brain: Path, folder: str, create: bool = False) -> str | None:
    """rel of the folder's hub note."""
    name = folder.rstrip("/").rsplit("/", 1)[-1]
    for rel in (f"{folder}/{name}.md", f"{folder}/index.md"):
        if (brain / rel).is_file():
            return rel
    return f"{folder}/{name}.md" if create else None


def contentsLines(brain: Path, folder: str, hub: str, rels: list[str]) -> list[str]:
    mine = sorted(r for r in rels if r.startswith(folder + "/") and r != hub and not fsUtil.isPrivate(r))
    lines = []
    for r in mine:
        lines.append(f"- [[{wikiName(r, rels)}]]")
    return lines


def changedNotes(brain: Path, since: float) -> list[str]:
    out = []
    for rel, path, st in index.visible(brain):
        if inScope(rel, days=True) and st.st_mtime > since:
            out.append(rel)
    return out


def run(brain: Path, notes: list[str] | None = None, preview: bool = False, contents: bool = True) -> list[str]:
    """Update Related blocks of notes (None: all in scope) and Contents of project/area folders. Report lines."""
    brain = Path(brain).resolve()
    report = []
    with index.Index(brain) as ix:
        ix.sync()
        rels = [r for (r,) in ix.con.execute("SELECT rel FROM files")]
        resolve = resolver(rels)
        targets = sorted({r for r in (notes if notes is not None else rels) if inScope(r, days=True)})
        done: set[str] = set()
        while targets:  # a changed note's picks are looked at once more: the new note may belong in their blocks
            rel = targets.pop(0)
            if rel in done:
                continue
            done.add(rel)
            path = brain / rel
            try:
                stamp, text = path.stat().st_mtime_ns, fsUtil.readText(path)
            except OSError:
                continue
            chosen = picks(ix, rel, outside(text), resolve)
            if notes is not None and rel in notes:
                targets += [c for c in chosen if c not in done]
            new = withBlock(text, "related", "Related", [f"- [[{wikiName(r, rels)}]]" for r in chosen])
            if new != text:
                report.append(f"related: {rel} ({len(chosen)} links)" if chosen else f"related: {rel} (block removed)")
                if not preview and not write(brain, rel, text, new, stamp):
                    report[-1] += " skipped: changed meanwhile"
        if contents:
            folders = sorted({"/".join(r.split("/")[:2]) for r in rels
                              if r.split("/")[0] in ("projects", "areas") and r.count("/") >= 2})
            for folder in folders:
                report += moc(brain, folder, preview, rels=rels, create=False)
    return report


def moc(brain: Path, folder: str, preview: bool = False, rels: list[str] | None = None, create: bool = True) -> list[str]:
    """## Contents block in the folder's hub note."""
    brain = Path(brain).resolve()
    folder = folder.replace("\\", "/").strip("/")
    if rels is None:
        with index.Index(brain) as ix:
            ix.sync()
            rels = [r for (r,) in ix.con.execute("SELECT rel FROM files")]
    if not folder or fsUtil.isPrivate(folder + "/") or folder.split("/")[0] in ("trash", ".brain"):
        return [f"moc: {folder or '(root)'}: not a note folder"]
    hub = hubOf(brain, folder, create)
    if hub is None:
        return []
    lines = contentsLines(brain, folder, hub, rels)
    path = brain / hub
    exists = path.is_file()
    if not lines and not exists:
        return [f"moc: {folder}: no notes"]
    text = fsUtil.readText(path) if exists else f"# {folder.rsplit('/', 1)[-1]}\n"
    if not lines and not blockSpan(text, "contents"):
        return []
    new = withBlock(text, "contents", "Contents", lines)
    if new == text:
        return []
    line = f"contents: {hub} ({len(lines)} notes)"
    if not preview:
        if exists:
            if not write(brain, hub, text, new, path.stat().st_mtime_ns):
                return [line + " skipped: changed meanwhile"]
        else:
            fsUtil.atomicWrite(path, new, root=brain)
    return [line]


def afterSession(brain: Path) -> list[str]:
    """The pass after a session: changed notes since the last pass (all of them now and then)."""
    if not index.available():
        return []
    st = readState(brain)
    full = time.time() - float(st.get("lastFull") or 0) > FULL_EVERY
    now = time.time()  # before the pass: a note changed while it runs is looked at next time
    notes = None if full else changedNotes(brain, float(st.get("lastPass") or 0))
    from undo import journal  # noqa: PLC0415
    with journal.others(brain, "links"):  # no session's work
        report = run(brain, notes)
    data = {"lastPass": now, "lastFull": now if full else st.get("lastFull", 0)}
    stateFile(brain).parent.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(stateFile(brain), json.dumps(data) + "\n")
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
            text = fsUtil.readText(Path(brain) / rel)
        except OSError:
            continue
        found = [t for kind, t in parseLinks(text, rel, resolve) if kind == "note" and t != rel]
        if found:
            linked.add(rel)
            linked.update(found)
    return sorted(r for r in rels if inScope(r) and r not in linked and not r.endswith("/index.md"))


def remove(brain: Path) -> list[str]:
    """Take every block brain wrote out of the notes (undo of this feature)."""
    out = []
    brain = Path(brain).resolve()
    for rel, path, _ in index.visible(brain):
        try:
            text = fsUtil.readText(Path(path))
        except OSError:
            continue
        new = text
        for kind in BLOCKS:
            new = withBlock(new, kind, "", [])
        if new != text:
            fsUtil.atomicWrite(Path(path), new, root=brain)
            out.append(rel)
    return out

