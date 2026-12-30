"""The brain's files and git's trees, for sync/sync.py. Git never changes a note itself (0.25.0): until 0.24 a turn ran
`git rebase` in the brain, and a file open in a program, a kill or a note saved at that moment left a half-changed folder
that the next turn sent to every machine as if the user had made it. Now:

  stage(brain)        the brain's changes into git's index -> what could not go in (Look)
  merge(...)          base, ours, theirs -> one tree, worked out in git's object store; no file is touched
  switch(...)         HEAD goes to the merged commit; its files are put in place one by one (atomic)
  finish(brain)       puts in place what is still waiting

Putting in place: .git/brain/applying.json (written first) says per file what we had and what comes. A file that is still
what we had is replaced; one that was changed meanwhile is merged with what comes; one that cannot be written now (open in
a program) waits and is tried again every turn. A waiting file is never taken for a change of this machine. So a kill, a
power cut or a locked file at any moment loses nothing: the next turn goes on from the list.
"""

import hashlib
import json
import os
import posixpath
import re
import shutil
import stat
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote_to_bytes

from core import fsUtil, names
from core.sections import ownLines
from sync import git, merge as notes
from sync.git import GitError

WAITING = "applying.json"  # in .git/brain/
INCOMING = "incoming"      # .git/brain/: new contents, written there by git before they are moved into place
OWN_WORK = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")
ATTRIBUTES = "info/attributes"  # in .git/: rules of this machine, above every .gitattributes
# files that are no text, by the end of their name
BINARY = """7z 3mf aac accdb ai apk avi avif bin blend bmp bz2 cab class cr2 dat db der dll doc docx dwg dylib eot epub exe fbx flac
gif glb gz h5 heic heif icns ico iso jar jpeg jpg m4a m4v mdb mkv mobi mov mp3 mp4 nef npy npz odp ods odt ogg onnx opus otf p12
parquet pdf pfx pkl png ppt pptx psd pt pyc pyd rar slddrw sldasm sldprt so sqlite sqlite3 stl tar tgz tif tiff ttf vsdx wasm
wav webm webp wma wmv woff woff2 xls xlsx xz zip zst""".split()
FILE, PROGRAM, LINK, REPO = "100644", "100755", "120000", "160000"
Tree = dict  # path -> (mode, sha)


@dataclass
class Look:
    """What stage() left out, and why: it stays on this machine."""
    big: list = field(default_factory=list)      # over the remote's limit
    locked: list = field(default_factory=list)   # cannot be read now
    repos: list = field(default_factory=list)    # git repositories of their own
    changed: bool = False                        # the index differs from HEAD


@dataclass
class Merged:
    tree: Tree
    copies: list = field(default_factory=list)   # conflict copies made
    renamed: dict = field(default_factory=dict)  # old path -> new path (a name taken twice, or not possible on Windows)
    moved: set = field(default_factory=set)      # old paths whose edit went to the place the other side moved them to


# ---------- reading ----------

def ls(brain: Path, rev: str | None) -> Tree:
    if not rev:
        return {}
    out = {}
    for line in git.names(git.run(brain, "ls-tree", "-r", "-z", "--full-tree", rev).stdout):
        meta, _, path = line.partition("\t")
        mode, _, sha = meta.split(" ")
        out[path] = (mode, sha)
    return out


def blob(brain: Path, sha: str) -> bytes:
    return git.run(brain, "cat-file", "blob", sha).stdout


def blobs(brain: Path, shas) -> dict[str, bytes]:
    """Many contents with one git process."""
    shas, out, at = list(dict.fromkeys(shas)), {}, 0
    raw = git.run(brain, "cat-file", "--batch", data="".join(f"{x}\n" for x in shas).encode(), timeout=600).stdout if shas else b""
    for sha_ in shas:
        head, _, _ = raw[at:at + 200].partition(b"\n")  # <sha> blob <size>, or <sha> missing
        at += len(head) + 1
        if head.endswith(b" missing"):
            raise GitError(f"git has no content {sha_[:12]}")
        size = int(head.rsplit(b" ", 1)[1])
        out[sha_] = raw[at:at + size]
        at += size + 1
    return out


def keep(brain: Path, data: bytes) -> str:
    return git.run(brain, "hash-object", "-w", "--stdin", data=data).stdout.decode().strip()


def ownWork(brain: Path) -> str | None:
    """A merge or rebase the user started by hand and has not finished: brain keeps its hands off."""
    return next((n for n in OWN_WORK if (Path(brain) / ".git" / n).exists()), None)


# ---------- the brain's changes -> git ----------

def stage(brain: Path, maxFile: int) -> Look:
    brain, look, gone, there = Path(brain), Look(), [], []
    waiting = readWaiting(brain).get("paths", {})
    out = git.names(git.run(brain, "status", "--porcelain=v1", "-z", "-uall", "--no-renames", "--ignore-submodules=all").stdout)
    for line in out:
        state, path = line[:2], line[3:]
        look.changed |= state[0] not in " ?"
        if state[1] == " " or path in waiting:  # in the index already; not ours to say yet
            continue
        if path.endswith("/"):
            look.repos.append(path.rstrip("/"))
            continue
        full = fsUtil.longPath(brain / path)
        try:
            if not os.path.islink(full):
                if os.stat(full).st_size > maxFile:
                    look.big.append(path)
                    continue
                with open(full, "rb"):
                    pass
            there.append(path)
        except (FileNotFoundError, NotADirectoryError):
            gone.append(path)
        except IsADirectoryError:
            gone.append(path)
        except OSError:  # held by a program that lets nobody read it
            look.locked.append(path) if os.path.lexists(full) and not os.path.isdir(full) else gone.append(path)
    put(brain, gone + there)
    look.changed |= bool(gone or there)
    look.repos.sort()
    return look


def put(brain: Path, paths: list[str]) -> None:
    """These files (or their absence) into the index. Files that went first: one may have become a folder."""
    if paths:
        git.run(brain, "update-index", "-z", "--add", "--remove", "--replace", "--stdin", data=git.lines(paths), timeout=600)


def keepBytes(brain: Path, machine: str) -> list[str]:
    """Once per machine: git leaves the line ends of BINARY files alone, whatever a folder in the brain says. Until 0.28.0 a
    downloaded project with `* text` had its pictures changed on their way: the other machines got broken ones. The one here is
    whole and goes out again, unless git wrote it: then git's own is put in place. Returns the files that wait, held by a program."""
    letters = lambda end: "".join(f"[{c}{c.upper()}]" if c.isalpha() else c for c in end)  # noqa: E731
    lines = "".join(f"*.{letters(end)} -text\n" for end in BINARY).encode()
    file = brain / ".git" / ATTRIBUTES
    old = file.read_bytes() if file.is_file() else b""
    if lines in old:
        return []
    data, files, late_ = readWaiting(brain), {}, {}
    for line in git.names(git.run(brain, "ls-files", "-s", "-z").stdout):
        meta, _, path = line.partition("\t")
        if meta.startswith((FILE, PROGRAM)) and path.rpartition(".")[2].lower() in BINARY and path not in data.get("paths", {}):
            files[path] = meta.split(" ")[:2]
    found = git.names(git.run(brain, "check-attr", "-z", "--stdin", "text", "eol", data=git.lines(files)).stdout)
    asText = {("set", eol) for eol in ("unspecified", "lf", "crlf")} | {("unspecified", "lf"), ("unspecified", "crlf")}
    files = {p: files[p] for p, text, eol in zip(found[::6], found[2::6], found[5::6]) if (text, eol) in asText and (brain / p).is_file()}
    was = export(brain, files)
    for path, (mode, sha_) in files.items():
        made, kept, here = (was / path).read_bytes(), blob(brain, sha_), None
        try:
            here = Path(fsUtil.longPath(brain / path)).read_bytes()
            if here == made != kept and byGit(brain, path, here, machine):
                fsUtil.atomicWrite(brain / path, kept, root=brain)
        except OSError:  # held by a program: finish() goes on with it, and nothing of it is sent until then
            known = here is not None or byGit(brain, path, b"", machine)
            late_[path] = [[mode, keep(brain, made)] if known else None, [mode, sha_]]
    export(brain, {})  # clears its folder
    if late_:
        writeWaiting(brain, {**data, "paths": {**data.get("paths", {}), **late_}})
    lookAgain(brain, files)
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(old + (b"" if not old or old.endswith(b"\n") else b"\n") + lines)  # last: a kill before it starts all over
    return sorted(late_)


def byGit(brain: Path, path: str, here: bytes, machine: str) -> bool:
    """Every line end of the file is CRLF. In a picture that is git's work; a file like a text may have come so: then it is git's
    where it did not start (a new computer may bear the name of the old one, so the name alone is not enough)."""
    return b"\0" in here and here.count(b"\n") > 2 \
        or git.text(brain, "log", "-1", "--diff-filter=A", "--format=%an", "HEAD", "--", f":(literal){path}", check=False) != machine


def lookAgain(brain: Path, entries: Tree) -> None:
    """Git reads these files the next time, also when it takes them for unchanged."""
    if entries:
        git.run(brain, "update-index", "-z", "--index-info", data=git.lines(f"{mode} {sha_}\t{p}" for p, (mode, sha_) in entries.items()))


def dropRepos(brain: Path) -> bool:
    """Until 0.24 a git repository inside the brain went to the other machines as an empty folder, and a file with a Git LFS
    rule as a pointer."""
    lines = git.names(git.run(brain, "ls-files", "-s", "-z").stdout)
    if inner := [x.partition("\t")[2] for x in lines if x.startswith(REPO)]:
        git.run(brain, "update-index", "-z", "--force-remove", "--stdin", data=git.lines(inner))
    rules = git.run(brain, "check-attr", "-z", "--stdin", "filter", data=git.lines([x.partition("\t")[2] for x in lines])).stdout
    found = git.names(rules)
    if big := [p for p, value in zip(found[::3], found[2::3]) if value == "lfs" and (brain / p).is_file()]:
        entries = {path: meta.split(" ")[:2] for meta, _, path in (x.partition("\t") for x in lines)}
        lookAgain(brain, {p: entries[p] for p in big})
        put(brain, big)
    return bool(inner or big)


# ---------- merging ----------

def merge(brain: Path, base: Tree, ours: Tree, theirs: Tree, mine: str, other: str) -> Merged:
    """Three trees -> one. Each file: the side that changed it wins; both changed it: sync/merge.py puts the two together;
    what cannot be put together keeps ours in place and theirs next to it. A delete never wins over an edit (brain's own blocks are none); an edit follows
    a note the other side moved. mine, other: the machines' names (for conflict copies)."""
    base = sameMoves(brain, base, ours, theirs)
    ours, renamed = sameNames(brain, base, ours, theirs)
    out = Merged({}, renamed=renamed)
    both = []
    for path in {**base, **ours, **theirs}:
        b, o, t = base.get(path), ours.get(path), theirs.get(path)
        if o and t and o[1] == t[1]:
            now = (o[0] if not b or o[0] != b[0] else t[0], o[1])
        elif o == b or o == t:
            now = t
        elif t == b:
            now = o
        else:
            both.append(path)
            continue
        if now and now[0] != REPO:
            out.tree[path] = now
    for path in sorted(both, key=lambda p: (not (ours.get(p) and theirs.get(p)), p)):  # moved notes last: their place is known
        one(brain, path, base, ours, theirs, mine, other, out)
    system = newest(brain, base, ours, theirs, out)
    portable(ours, out)
    for path in {**ours, **theirs}:  # must never happen; if it does, nothing is written or sent
        if path not in out.tree and path not in out.renamed and path not in out.moved and path not in system \
                and (path not in base or base[path] not in (ours.get(path), theirs.get(path))) \
                and REPO not in ((ours.get(path) or " ")[0], (theirs.get(path) or " ")[0]):
            raise GitError(f"the merge would lose {path}; nothing was changed")
    return out


def sameMoves(brain: Path, base: Tree, ours: Tree, theirs: Tree) -> Tree:
    """base, where a note both sides moved to the same place (and at least one changed) is known at that place already."""
    new = [p for p in ours if p not in base and p in theirs and ours[p][1] != theirs[p][1] and p.lower().endswith(".md")]
    if not new:
        return base
    left = {}
    for p in base:
        if p not in ours and p not in theirs:
            left.setdefault(p.rsplit("/", 1)[-1], []).append(p)
    out = dict(base)
    for path in new:
        old = left.get(path.rsplit("/", 1)[-1], [])
        if len(old) == 1:
            was, one_, two = ({x.strip() for x in blob(brain, e[1]).splitlines() if x.strip()} for e in (base[old[0]], ours[path], theirs[path]))
            if was and 2 * min(len(was & one_), len(was & two)) >= len(was):
                out[path] = base[old[0]]
    return out


def sameNames(brain: Path, base: Tree, ours: Tree, theirs: Tree) -> tuple[Tree, dict[str, str]]:
    """Two notes or pictures that only got the same name (made on two machines since they last met) both stay: ours takes
    another name, also where our new texts name it. Returns (ours, old path -> new path)."""
    renamed: dict[str, str] = {}
    for path in sorted(p for p in ours if p not in base and p in theirs and ours[p][1] != theirs[p][1]):
        note = path.lower().endswith(".md")
        if SYSTEM.match(path) or path == "settings.json" or {ours[path][0], theirs[path][0]} & {LINK, REPO} or note and not names.MADE_NAME.match(path.rsplit("/", 1)[-1]):
            continue
        if not note or not notes.longer(blob(brain, ours[path][1]), blob(brain, theirs[path][1]), isCard(path)):
            renamed[path] = free(path, [ours, theirs, dict.fromkeys(renamed.values())])
    if not renamed:
        return ours, {}
    out = {renamed.get(p, p): e for p, e in ours.items()}
    for path, (mode, sha_) in ours.items():
        if base.get(path) != (mode, sha_) and path.lower().endswith(".md") and mode in (FILE, PROGRAM):
            text = blob(brain, sha_)
            if (new := newNames(text, renamed, path.rpartition("/")[0])) != text:
                out[renamed.get(path, path)] = (mode, keep(brain, new))
    return out, renamed


def isCard(path: str) -> bool:
    return bool(names.MOVED_CARD.match(path.rsplit("/", 1)[-1]))


def newNames(text: bytes, renamed: dict[str, str], folder: str) -> bytes:
    """The text with the new names in its paths (inbox/a.md) and links ([[a]], [[inbox/a]], ![[a.png|300]], ![](../inbox/a.png)),
    and in the `file: a.pdf` of a captured file's card, which lies in the same folder. folder: the note's own."""
    def link(m: re.Match) -> bytes:
        path, name = unquote_to_bytes(m[2]).decode("utf-8", "replace"), m[2].rpartition(b"/")[2]
        new = renamed.get(posixpath.normpath(posixpath.join(folder, path)), "").rpartition("/")[2]
        if not new:
            return m[0]
        return m[1] + m[2][:len(m[2]) - len(name)] + (quote(new).encode() if b"%" in name else new.encode())
    text = re.sub(rb"(\]\((?:<(?=[^>\n]*>))?)((?<=<)[^>#\n]+|(?<!<)(?:[^()#\s]|\([^()\s]*\))+)", link, text)
    for old, new in sorted(renamed.items(), key=lambda x: "/." in x[0]):  # inbox/a.md before inbox/.raw/a.md: [[a]] means the first
        text = re.sub(rb"(?<![\w./-])" + re.escape(old.encode()) + rb"(?![\w-])", lambda m, new=new: new.encode(), text)
        a, b = (x.removesuffix(".md").encode() for x in (old, new))
        text = re.sub(rb"(\[\[(?:" + re.escape(a.rpartition(b"/")[0]) + rb"/)?)" + re.escape(a.rpartition(b"/")[2]) + rb"(?=(?:\.md)?[\]|#])",
                      lambda m, b=b: m.group(1) + b.rpartition(b"/")[2], text)
        if old.rpartition("/")[0] == folder:
            text = re.sub(rb"(?m)^(file:[ \t]*)" + re.escape(old.rpartition("/")[2].encode()) + rb"(?=[ \t]*\r?$)",
                          lambda m, new=new: m.group(1) + new.rpartition("/")[2].encode(), text)
    return text


def one(brain: Path, path: str, base: Tree, ours: Tree, theirs: Tree, mine: str, other: str, out: Merged) -> None:
    """A file both sides changed."""
    b, o, t = base.get(path), ours.get(path), theirs.get(path)
    if REPO in (o and o[0], t and t[0]):
        return
    was = blob(brain, b[1]) if b and b[0] != REPO else None
    if not o or not t:  # one side deleted or moved it, the other changed it
        edited, side = (o or t), (theirs if o else ours)
        place = movedTo(brain, path, b[1], was, base, side) if b else None  # else: deleted, the edit stays
        if place is None:
            if path.lower().endswith(".md") and notes.onlyBlocks(was, blob(brain, edited[1])):
                out.moved.add(path)  # the links pass alone wrote it: the delete counts
            else:
                out.tree[path] = edited
            return
        there = out.tree.get(place) or side[place]
        text, left = notes.combine(place, was, blob(brain, there[1]), blob(brain, edited[1]))  # the edit follows the move
        out.tree[place] = (there[0], keep(brain, text))
        out.moved.add(path)
        if left is not None:
            copy(brain, place, mine if o else other, left, out)
        return
    mode = o[0] if not b or o[0] != b[0] else t[0]
    if LINK in (o[0], t[0]):
        out.tree[path] = o
        return
    mineText, otherText = blob(brain, o[1]), blob(brain, t[1])
    if was is None and names.MADE_NAME.match(path.rsplit("/", 1)[-1]) and (whole := notes.longer(mineText, otherText, isCard(path))):
        out.tree[path] = (mode, keep(brain, whole))
        return
    text, left = notes.combine(path, was, mineText, otherText)
    out.tree[path] = (mode, keep(brain, text))
    if left is not None:
        copy(brain, path, other, left, out)


def movedTo(brain: Path, path: str, sha: str, was: bytes, base: Tree, side: Tree) -> str | None:
    """Where the side that no longer has path moved it: a file it did not have before with the same content, or with the
    same name and at least half of the lines somebody wrote in it. One that went to trash/ was deleted, a like one elsewhere (from
    the same template) is another note. Never from private/ to elsewhere: the text would be shown to agents."""
    name, lines = path.rsplit("/", 1)[-1], ownLines(was)
    found = []
    if any(new.startswith("trash/") and new not in base and new.split("/", 2)[-1] == path and not re.search("-deleted|-replaced", new.split("/")[1])
           for new in side):  # those: the loss brake's guess, an old version of a living note (sync/guard.py)
        return None
    for new, (_, now) in side.items():
        if new in base or new.startswith("trash/") or fsUtil.isPrivate(path) and not fsUtil.isPrivate(new):
            continue
        if now == sha and was.strip():
            found.append(new)
        elif new.rsplit("/", 1)[-1] == name:
            found += [new] if lines and 2 * len(lines & ownLines(blob(brain, now))) >= len(lines) else []
    return found[0] if len(found) == 1 else None


def copy(brain: Path, path: str, machine: str, data: bytes, out: Merged) -> str:
    p = PurePosixPath(path)
    stem, ext = (p.stem, p.suffix) if p.suffix else (p.name, "")
    end = f".conflict-{machine}-{datetime.now():%Y-%m-%d}"
    n, new = 1, None
    while new is None or new in out.tree or (Path(brain) / new).exists():
        tail = (end if n == 1 else f"{end}-{n}") + ext
        new = p.with_name(stem[:names.COPY_CUT if len(stem.encode("utf-8", "replace")) > 180 else None] + tail).as_posix()
        n += 1
    out.tree[new] = (FILE, keep(brain, data))
    out.copies.append(new)
    return new


def free(path: str, trees: list[Tree]) -> str:
    """The same name with -2, -3 ... that no tree uses (letter case ignored)."""
    p, used = PurePosixPath(path), {x.lower() for t in trees for x in t}
    n = 2
    while (new := p.with_name(f"{p.stem}-{n}{p.suffix}").as_posix()).lower() in used:
        n += 1
    return new


SYSTEM = re.compile(r"\.brain/|\.(?:claude|agents)/skills/brain-")
VERSION, MANIFEST = ".brain/version.txt", ".brain/manifest.json"


def shipped(brain: Path, side: Tree) -> set[str]:
    """The system files a brain's own manifest names, with the two that deploy writes beside them."""
    try:
        files = json.loads(blob(brain, side[MANIFEST][1]))["files"]
        return {p for p in files if SYSTEM.match(p)} | {MANIFEST, VERSION}
    except (KeyError, TypeError, ValueError):  # none, or unreadable: all of them
        return {p for p in side if SYSTEM.match(p)}


def newest(brain: Path, base: Tree, ours: Tree, theirs: Tree, out: Merged) -> set[str]:
    """Both machines updated brain itself: the files of the newer version, all of them, and no conflict copies. A file there
    that brain did not ship (a skill or note of the user) is none of them. Returns the files that were chosen this way."""
    b, o, t = (x.get(VERSION) for x in (base, ours, theirs))
    if not o or not t or o == t or b in (o, t):
        return set()
    number = lambda entry: [int(x) for x in re.findall(r"\d+", blob(brain, entry[1]).decode("utf-8", "replace").split("\n")[0])]  # noqa: E731
    side = ours if number(o) > number(t) else theirs
    system = shipped(brain, ours) | shipped(brain, theirs)
    copies = {c for c in out.copies if names.CONFLICT_COPY.sub(lambda m: m[1] or "", c) in system}
    out.tree = {p: e for p, e in out.tree.items() if p not in system and p not in copies} | {p: e for p, e in side.items() if p in system}
    out.copies = [c for c in out.copies if c not in copies]
    return system


def portable(ours: Tree, out: Merged) -> None:
    """Names that every system can hold: two files whose names differ only in letter case, a file where the other side has a
    folder, characters Windows refuses. The file this machine does not have yet (else the later one) gets another name."""
    good = {p: "/".join(map(plain, p.split("/"))) if any(map(fsUtil.badName, p.split("/"))) else p for p in out.tree}
    folders = {str(q).lower() for p in good.values() for q in PurePosixPath(p).parents} - {"."}
    seen: dict[str, str] = {}
    for path in sorted(out.tree, key=lambda p: (p not in ours, p)):
        new = good[path]
        while new.lower() in folders:
            new += "-file"
        if new.lower() in seen or new != path and new in out.tree:
            new = free(new, [out.tree, dict.fromkeys(seen), dict.fromkeys(folders)])
        seen[new.lower()] = new
        if new != path:
            out.tree[new] = out.tree.pop(path)
            out.renamed[path] = new


def plain(part: str) -> str:
    """A file name Windows can hold."""
    new = fsUtil.BAD_CHARS.sub("-", part).rstrip(". ") or "-"
    return new if not fsUtil.badName(new) else f"{new.split('.')[0]}-{new[len(new.split('.')[0]):]}"


def write(brain: Path, start: str | None, was: Tree, now: Tree) -> str:
    """The sha of the tree `now`, built from the tree-ish start (was: its content) in an index of its own."""
    index = home(brain) / "merge.index"
    extra = {"GIT_INDEX_FILE": str(index)}
    try:
        other = ("-c", "core.protectNTFS=false")  # start may hold a name Windows refuses; `now` does not (portable)
        git.run(brain, *other, "read-tree", start or git.EMPTY_TREE, extra=extra)
        drop = [f"0 {'0' * 40}\t{p}" for p in was if p not in now]
        add = [f"{m} {sha}\t{p}" for p, (m, sha) in now.items() if was.get(p) != (m, sha)]
        if drop or add:
            git.run(brain, *other, "update-index", "-z", "--index-info", extra=extra, data=git.lines(drop + add))
        sha = git.text(brain, *other, "write-tree", extra=extra)
        if len(ls(brain, sha)) != len(now):  # git drops a file without a word when a folder of its name comes
            raise GitError("the merge would lose a file; nothing was changed")
        return sha
    finally:
        index.unlink(missing_ok=True)


# ---------- git -> the brain's files ----------

def readWaiting(brain: Path) -> dict:
    try:
        data = json.loads((home(brain) / WAITING).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:  # never "nothing waits": the files would be taken for this machine's changes
        raise GitError(f"{WAITING} cannot be read ({e.__class__.__name__})") from e


def writeWaiting(brain: Path, data: dict) -> None:
    file = home(brain) / WAITING
    if data.get("paths") or data.get("started"):
        fsUtil.atomicWrite(file, json.dumps(data))
    else:
        file.unlink(missing_ok=True)


def switch(brain: Path, commit: str, was: Tree, now: Tree, touched: set | None = None) -> None:
    """HEAD and the index go to commit; the files that differ between was (ours) and now are put in place.
    touched: gets the paths of files made or changed here."""
    before = readWaiting(brain).get("paths", {})
    waiting = dict(before)
    for path in {**was, **now}:
        have, want = was.get(path), now.get(path)
        if have != want:
            waiting[path] = [have, want]
            if path in before:
                waiting |= onTop(brain, path, have, before[path], want, now)
    cased = sameFileRenames(was, now) if os.name == "nt" or sys.platform == "darwin" else {}
    for old, new in cased.items():  # one file on this system: deleting the old name would delete the new one
        waiting |= onTop(brain, new, was[old], waiting.pop(old), waiting[new][1], now)
    writeWaiting(brain, {"commit": commit, "started": True, "paths": waiting, "before": before})
    git.run(brain, "update-ref", "-m", "brain sync", "HEAD", commit)
    for old, new in cased.items():
        try:
            os.rename(fsUtil.longPath(Path(brain) / old), fsUtil.longPath(Path(brain) / new))
        except OSError:
            pass  # open in a program: only the letters of its name stay old
    finish(brain, touched)


def onTop(brain: Path, path: str, head, before: list, new, now: Tree) -> dict:
    """What comes for a file that still waits (before: what is there, what was to come) when `new` comes. What was to come may
    hold text of this machine that HEAD does not have yet (saved while the file waited): it is merged with new, and a delete
    does not win over it."""
    there, pending = before
    if not pending or head and pending[1] == head[1]:
        return {path: [there, new]}
    if not new:
        return {path: [there, pending]}
    text, other = notes.combine(path, blob(brain, head[1]) if head else None, blob(brain, pending[1]), blob(brain, new[1]))
    out = {path: [there, [new[0], keep(brain, text)]]}
    if other is not None:
        out |= late(brain, path, other, now)
    return out


def late(brain: Path, path: str, other: bytes, now: Tree) -> dict:
    """A conflict copy that is only on this machine until the next turn sends it."""
    side = Merged(dict(now))
    new = copy(brain, path, "late", other, side)
    return {new: [None, list(side.tree[new])]}


def sameFileRenames(was: Tree, now: Tree) -> dict[str, str]:
    """old name -> new name where only upper and lower case differ."""
    new = {p.lower(): p for p in now if p not in was}
    return {p: new[p.lower()] for p in was if p not in now and p.lower() in new}


def finish(brain: Path, touched: set | None = None) -> list[str]:
    """Go on with what waits (after a kill, or a file that was open). Returns the paths that still wait. touched: see switch."""
    touched = set() if touched is None else touched
    data = readWaiting(brain)
    if not data:
        return []
    waiting = data.get("paths", {})
    if data.get("started"):
        if git.text(brain, "rev-parse", "-q", "--verify", "HEAD", check=False) != data.get("commit"):
            waiting = data.get("before", {})  # killed before HEAD moved: nothing was put in place, the turn starts over
        git.run(brain, "read-tree", "--reset", "HEAD")
    for _ in range(3):
        touched |= waiting.keys()
        waiting, again = apply(brain, waiting)
        if not again:
            break
        waiting.update(again)
    writeWaiting(brain, {"commit": data.get("commit"), "paths": waiting})
    shutil.rmtree(fsUtil.longPath(home(brain) / INCOMING), ignore_errors=True)
    return sorted(waiting)


def home(brain: Path) -> Path:
    return Path(brain) / ".git" / "brain"


def apply(brain: Path, waiting: dict) -> tuple[dict, dict]:
    """One pass. Returns (paths that must wait, paths that were changed meanwhile: merged, to put in place now)."""
    brain, left, again = Path(brain), {}, {}
    incoming = export(brain, {p: want for p, (_, want) in waiting.items() if want})
    for path, (have, want) in sorted(waiting.items(), key=lambda x: (x[1][1] is not None, x[0])):  # deletes first
        target = Path(fsUtil.longPath(brain / path))
        try:
            now = sha(brain, path, target, [x[1] for x in (have, want) if x])
            if now == (want and want[1]):
                if want:
                    setMode(target, want[0])
            elif now == (have and have[1]):
                replace(brain, incoming / path, target, want, lambda: sha(brain, path, target, [now] if now else []) == now)
            elif now is None:  # deleted or moved here meanwhile, changed there: a delete never wins over an edit
                replace(brain, incoming / path, target, want, lambda: not os.path.lexists(target))
            elif want:
                text, other = notes.combine(path, blob(brain, have[1]) if have else None, blob(brain, now), blob(brain, want[1]))
                again[path] = [[FILE, now], [want[0], keep(brain, text)]]
                if other is not None:
                    again |= late(brain, path, other, {path: want})
        except OSError:
            left[path] = [have, want]
    return left, again


def export(brain: Path, wanted: dict) -> Path:
    """The new contents, written by git (its filters count) to .git/brain/incoming/<path>."""
    folder = home(brain) / INCOMING
    shutil.rmtree(fsUtil.longPath(folder), ignore_errors=True)
    if wanted:
        extra = {"GIT_INDEX_FILE": str(home(brain) / "incoming.index")}
        try:
            git.run(brain, "read-tree", "--empty", extra=extra)
            git.run(brain, "update-index", "-z", "--index-info", extra=extra,
                    data=git.lines(f"{mode} {sha_}\t{p}" for p, (mode, sha_) in wanted.items()))
            git.run(brain, "checkout-index", "-a", "-f", f"--prefix={folder.as_posix()}/", extra=extra, timeout=600)
        finally:
            (home(brain) / "incoming.index").unlink(missing_ok=True)
    return Path(fsUtil.longPath(folder))


def sha(brain: Path, path: str, target: Path, known: list[str]) -> str | None:
    """The file's git id, or None when it is not there. Equal to a known one as it is, else through git's filters."""
    if os.path.islink(target):
        data = os.fsencode(os.readlink(target))
        found = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        if found not in known:
            git.run(brain, "hash-object", "-w", "--stdin", data=data)  # like a file below: apply() reads it from git
        return found
    try:
        if stat.S_ISDIR(os.stat(target).st_mode):
            raise IsADirectoryError(path)
        h = hashlib.new("sha256" if known and len(known[0]) == 64 else "sha1", b"blob %d\0" % os.path.getsize(target))
        with open(target, "rb") as f:
            while piece := f.read(1 << 20):
                h.update(piece)
    except (FileNotFoundError, NotADirectoryError):
        return None
    if h.hexdigest() in known:
        return h.hexdigest()
    out = git.run(brain, "hash-object", "-w", "--", path, check=False)
    if out.returncode != 0:
        raise PermissionError(path)
    return out.stdout.decode().strip()


def replace(brain: Path, new: Path, target: Path, want, same=lambda: True) -> None:
    """target gets the content of new (want None: it goes); all or nothing. same: it still holds what it is replaced for."""
    if want is None:
        attempt(lambda: os.unlink(target), target, same)
        for folder in target.parents:  # like git: no empty folder stays
            if folder == Path(fsUtil.longPath(brain)):
                break
            try:
                folder.rmdir()
            except OSError:
                break
        return
    if not os.path.lexists(new):
        raise FileNotFoundError(str(new))
    target.parent.mkdir(parents=True, exist_ok=True)
    if not os.path.islink(new):
        with open(new, "r+b") as f:  # on the disk before it replaces the old one: a power cut leaves no empty note
            os.fsync(f.fileno())
    if not same():  # saved while that took its time: it waits, and the next look merges it
        raise PermissionError(str(target))
    attempt(lambda: os.replace(new, target), target, same)


def attempt(act, target: Path, same) -> None:
    """A few quick tries (Windows: an antivirus or indexer holds a file for a moment); a read-only file is not spared. The
    program that held it may have saved before it let go: then it waits, and the next look merges it."""
    for n in range(4):
        try:
            return act()
        except FileNotFoundError:
            if not os.path.lexists(target):
                return None
            raise
        except PermissionError:
            if n == 3:
                raise
            if fsUtil.readOnly(target):
                os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            time.sleep(0.05 * (n + 1))
            if not same():
                raise


def setMode(target: Path, mode: str) -> None:
    if os.name == "posix" and mode in (FILE, PROGRAM) and not os.path.islink(target):
        now = os.stat(target).st_mode
        new = now | 0o111 if mode == PROGRAM else now & ~0o111
        if new != now:
            os.chmod(target, new)
