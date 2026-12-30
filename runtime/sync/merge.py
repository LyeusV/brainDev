"""Put two versions of one note together when both machines changed it (used by sync/sync.py).

combine(rel, base, ours, theirs) -> (text, other): the text for the note, and the other side's version when the two
could not be put together (the caller saves it next to the note as a conflict copy), else None.

plans/repeats.md: by repeat (tasks/repeats.py combine). plans/ and diary/ are merged by item, not by line: a checkbox item is known by its text and the items it stands under, so one side's tick, the other
side's new item and a deletion all hold (the git union merge used until 0.21.0 kept both versions of a changed line:
a ticked item came back unticked, a deleted one came back). Every other note: git's own three-way merge.
Nothing written on one side is ever dropped: an item both sides changed keeps both notes, an item one side deleted and
the other changed stays. Brain's own blocks (## Related, ## Contents) are taken out first and put back at the end: each machine
works them out anew, they are no reason for a conflict, and nothing lands between their marks.
"""

import json
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from core.sections import BLOCKS, cutBlocks
from tasks import repeats

CARD_HEAD = re.compile(rb"##\s+\d{4}-\d{2}-\d{2}\s")
DAYS = ("plans/", "diary/", "panels/done/")
ITEM = re.compile(r"^(\s*[-*]\s+\[)([ xX])(\]\s*)(.*?)\s*$")
BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
MARK = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
FENCE = re.compile(r"^\s*(`{3,}(?=[^`]*$)|~{3,})")
HEADING = re.compile(r"^#{1,6}\s+\S")
MARKERS = (b"<<<<<<< ", b"=======", b">>>>>>> ", b"||||||| ")


@dataclass
class Unit:
    """What moves as a whole: a checkbox item or a bullet with the text lines under it (a list line under it is a unit
    of its own), a table, a fenced block, or any other line."""
    key: tuple  # (kind, text, texts of the items above it, how many like it came before)
    head: str
    notes: list[str] = field(default_factory=list)
    blanks: int = 0  # empty lines before it
    parent: tuple | None = None  # key of the item it stands under

    def body(self) -> tuple:
        m = ITEM.match(self.head)
        return (m.group(2).lower() if m else "", tuple(self.notes))

    def depth(self) -> int:
        return len(self.key[2])


@dataclass
class Section:
    key: tuple
    heading: str | None
    blanks: int
    units: list[Unit]
    tail: int  # empty lines after the last unit
    over: tuple = ()  # the headings it stands under, outermost first; not the title (the first `# `): it may differ or be missing
    parent: tuple | None = None  # key of the last of them

    def depth(self) -> int:
        return len(self.over)


def indent(line: str) -> int:
    line = line.expandtabs(4)
    return len(line) - len(line.lstrip())


def fenceEnd(lines: list[str], at: int) -> int | None:
    """The last line of the fenced block opened at `at` (it ends with its list item, see core/sections.py fences); None: no
    fence there, or it is never closed."""
    if not (m := FENCE.match(lines[at])):
        return None
    for n in range(at + 1, len(lines)):
        if (c := FENCE.match(lines[n])) and c.group(1).startswith(m.group(1)) and not lines[n].strip(" \t`~"):
            return n
        if not c and indent(lines[n]) < indent(lines[at]) and (BULLET.match(lines[n]) or lines[n].startswith("##")):
            return n - 1
    return None


def parse(text: str, twice: frozenset = frozenset()) -> list[Section]:
    """twice: headings whose name says too little (`### Morning` under two others): they are told apart by those above them."""
    sections = [Section(("", 0), None, 0, [], 0)]
    heads, title = [], False  # the headings the next line stands under; the note's title was there
    seen: dict = {}
    above: list[Unit] = []  # the items the next line may stand under, outermost first
    blanks = n = 0
    lines = text.replace("\r\n", "\n").split("\n")[: None if not text.endswith("\n") else -1]

    def nth(*what) -> int:
        seen[what] = count = seen.get(what, -1) + 1
        return count

    while n < len(lines):
        line, now = lines[n], sections[-1]
        n += 1
        if not line.strip():
            blanks += 1
            continue
        end = fenceEnd(lines, n - 1)
        whole = lines[n:end + 1] if end is not None else []  # the rest of a fenced block
        if HEADING.match(line):
            now.tail, name = blanks, line.strip()
            level = lambda h: len(h.lstrip()) - len(h.lstrip().lstrip("#"))  # noqa: E731
            heads = [s for s in heads if level(s.heading) < level(line)]
            under = heads[-1].key if heads and name in twice else ()
            sections.append(Section((name, nth("section", name, under), under), line, 0, [], 0, tuple(s.key[0] for s in heads),
                                    heads[-1].key if heads else None))
            if level(line) > 1 or title:
                heads.append(sections[-1])
            title = title or level(line) == 1
            above, blanks = [], 0
            continue
        n += len(whole)
        last, m = now.units[-1] if now.units else None, ITEM.match(line)
        if last and not blanks and not BULLET.match(line) and last.key[0] in ("item", "bullet") and indent(line) > indent(last.head):
            last.notes += [line, *whole]
            continue
        if last and not blanks and last.key[0] == "table" and line.lstrip().startswith("|"):
            last.notes.append(line)
            continue
        kind = "item" if m else "block" if whole else "table" if line.lstrip().startswith("|") else "bullet" if BULLET.match(line) else "line"
        name = m.group(4) if m else "\n".join([line, *whole]) if whole else line.strip()
        above = [u for u in above if indent(u.head) < indent(line)]
        chain = tuple(MARK.sub("", u.key[1]) if u.key[0] == "bullet" else u.key[1] for u in above)  # under `- a` and `- [ ] a`: under a
        unit = Unit((kind, name, chain, nth(kind, now.key, chain, name)), line, whole, blanks, above[-1].key if above else None)
        now.units.append(unit)
        if kind in ("item", "bullet"):
            above.append(unit)
        blanks = 0
    sections[-1].tail = blanks
    return sections


def render(sections: list[Section]) -> str:
    out: list[str] = []
    for s in sections:
        if s.heading is not None:
            out.append(s.heading)
        for u in s.units:
            out += [""] * u.blanks + [u.head, *u.notes]
        out += [""] * s.tail
    return "\n".join(out) + "\n" if out else ""


def notesOf(base: list[str], ours: list[str], theirs: list[str]) -> list[str]:
    if ours == base or ours == theirs:
        return theirs
    if theirs == base:
        return ours
    new = theirs[len(base):] if theirs[:len(base)] == base else [x for x in theirs if x not in base]
    if any(FENCE.match(x) for x in new):  # a fenced block stays whole
        return ours if all(x in ours for x in new) else ours + new
    return ours + [x for x in new if x not in ours]


def unitOf(base: Unit | None, ours: Unit, theirs: Unit) -> Unit:
    """Both sides have it: each change counts."""
    out = Unit(ours.key, ours.head, list(ours.notes), ours.blanks, ours.parent)
    m, t = ITEM.match(ours.head), ITEM.match(theirs.head)
    if m and t:
        was = base.body()[0] if base else " "
        mark = theirs.body()[0] if ours.body()[0] == was else ours.body()[0]
        out.head = m.group(1) + mark + ours.head[m.end(2):]
    out.notes = notesOf(base.notes if base else [], ours.notes, theirs.notes)
    return out


def staying(side: list, base: dict, other: dict, kept) -> set:
    """Keys of one side that stay: the other side has them too, or they are new or changed here. With them the items they
    stand under: a changed item under a deleted one must not end up under its neighbour. An item that stays keeps the lines
    under it."""
    keys = {x.key: x for x in side}
    out = {x.key for x in side if x.key in other or x.key not in base or not kept(base[x.key], x)}
    for key in list(out):
        while (key := keys[key].parent) in keys and key not in out:
            out.add(key)
    for x in side:
        if isinstance(x, Unit) and x.key[0] != "item" and x.parent in out and x.parent not in other:
            out.add(x.key)
    return out


def threeWay(base: list, ours: list, theirs: list, both, kept) -> list:
    """Ours in its order, plus what only theirs added (after the same neighbour), minus what one side deleted and the
    other left as it was."""
    b, t, have = ({x.key: x for x in side} for side in (base, theirs, ours))
    mine, other = staying(ours, b, t, kept), staying(theirs, b, have, kept)
    out = [both(b.get(x.key), x, t[x.key]) if x.key in t else x for x in ours if x.key in mine]
    rank = {key: n for n, key in enumerate(b)}
    place, last = {}, -1  # what ours added: the old item it stands behind
    for x in ours:
        last = rank.get(x.key, last)
        if x.key not in b:
            place[x.key] = last
    before, old = None, -1
    for x in theirs:
        if x.key not in have and x.key in other:
            at = next((i + 1 for i, o in enumerate(out) if o.key == before), 0)
            while at < len(out) and out[at].key not in t and place.get(out[at].key, len(b)) <= old and out[at].depth() >= x.depth():
                at += 1  # behind what ours added at the same place
            while at < len(out) and out[at].depth() > x.depth():
                at += 1  # never between an item and what stands under it
            out.insert(at, x)
        if x.key in mine or x.key in other:
            before = x.key
        old = rank.get(x.key, old)
    return out


def ambiguous(base: list[Section], ours: list[Section], theirs: list[Section]) -> frozenset:
    """Headings that are more than once in one of the texts, and new ones that both sides wrote under different headings."""
    out = {s.key[0] for side in (base, ours, theirs) for s in side if s.key[1]}
    was, mine, other = ({s.key[0]: s.over for s in side} for side in (base, ours, theirs))
    return frozenset(out | {n for n in mine if n in other and n not in was and mine[n] != other[n]})


def byItem(base: str, ours: str, theirs: str) -> str:
    sameUnit = lambda was, now: was.body() == now.body()  # noqa: E731
    sameSection = lambda was, now: [(u.key, u.body()) for u in was.units] == [(u.key, u.body()) for u in now.units]  # noqa: E731

    def section(was: Section | None, one: Section, two: Section) -> Section:
        units = threeWay(was.units if was else [], one.units, two.units, unitOf, sameUnit)
        real = [u for u in units if not (u.key[0] == "item" and not u.key[1] and not u.notes)]
        if any(u.key[0] == "item" for u in real):  # the template's empty `- [ ]` goes once there is an item
            units = real
        return Section(one.key, one.heading, one.blanks, units, max(one.tail, two.tail), one.over, one.parent)
    texts = [parse(x) for x in (base, ours, theirs)]
    if twice := ambiguous(*texts):
        texts = [parse(x, twice) for x in (base, ours, theirs)]
    out, last = threeWay(*texts, section, sameSection), {t[-1].key for t in texts}
    for one, two in zip(out, out[1:]):  # what stood at the end of its text has no empty line behind it yet
        if one.key in last and not one.tail and two.heading.startswith("## ") and any(s.tail for s in out):
            one.tail = 1
    return render(out)


def byLine(base: bytes, ours: bytes, theirs: bytes) -> tuple[bytes, bool]:
    """git merge-file: (merged text, clean)."""
    with tempfile.TemporaryDirectory(prefix="brainMerge") as tmp:
        files = [Path(tmp) / n for n in ("ours", "base", "theirs")]
        for f, data in zip(files, (ours, base, theirs)):
            f.write_bytes(data)
        out = subprocess.run(["git", "merge-file", "-p", *map(str, files)], capture_output=True, timeout=60,
                             **({"creationflags": 0x08000000} if subprocess.sys.platform == "win32" else {}))
    return out.stdout, out.returncode == 0


def apart(base: bytes | None, ours: bytes, theirs: bytes) -> tuple[list, dict[str, str]] | None:
    """The three texts without brain's own blocks, and the blocks that go back: the side's that changed it. None: no blocks."""
    try:
        texts = [None if x is None else x.decode("utf-8") for x in (base, ours, theirs)]
    except UnicodeDecodeError:
        return None
    cut = [(None, {}) if x is None else cutBlocks(x) for x in texts]
    if not any(blocks for _, blocks in cut):
        return None
    was, mine, other = (blocks for _, blocks in cut)
    back = {}
    for kind in BLOCKS:
        b, o, t = was.get(kind), mine.get(kind), other.get(kind)
        if block := (t if o == b else o if t == b else o or t):
            back[kind] = block
    ends = [None if x is None else x.rstrip("\r\n") + "\n" for x, _ in cut]  # where a block stood is no change of the text
    return [None if x is None else x.encode("utf-8") for x in ends], back


def byKey(base: bytes | None, ours: bytes, theirs: bytes) -> bytes | None:
    """settings.json: each key by itself (and in "features" each part): the side that changed it; both did: ours, and of a list of words
    (the pinned notes) what either side added or took out. None: one is no JSON object."""
    try:
        was, one, two = (json.loads(x.decode("utf-8-sig").strip() or "{}") for x in (base or b"", ours, theirs))
    except ValueError:
        return None
    if not all(isinstance(x, dict) for x in (was, one, two)):
        return None

    def mix(b: dict, o: dict, t: dict, deep: bool) -> dict:
        out = {}
        for k in {**o, **t}:
            x, y, z = b.get(k), o.get(k), t.get(k)
            if deep and isinstance(y, dict | None) and isinstance(z, dict | None) and y != z:
                v = mix(x if isinstance(x, dict) else {}, y or {}, z or {}, False) or None
            elif x != y != z != x and all(i is None or isinstance(i, list) and all(isinstance(w, str) for w in i) for i in (x, y, z)):
                x, y, z = x or [], y or [], z or []
                v = [*(w for w in z if w not in x and w not in y), *(w for w in y if w in z or w not in x)] or None
            else:
                v = z if y == x else y
            if v is not None:
                out[k] = v
        return out
    return (json.dumps(mix(was, one, two, True), ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def combine(rel: str, base: bytes | None, ours: bytes, theirs: bytes) -> tuple[bytes, bytes | None]:
    if ours == theirs or theirs == base:
        return ours, None
    if ours == base:
        return theirs, None
    if not rel.endswith(".md") or not (parts := apart(base, ours, theirs)):
        return together(rel, base, ours, theirs)
    text, left = together(rel, *parts[0])
    text = text.rstrip(b"\r\n") + b"\n" + "".join(f"\n{block}\n" for block in parts[1].values()).encode("utf-8")
    return (text.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n") if b"\r\n" in ours else text), left


def onlyBlocks(was: bytes | None, now: bytes) -> bool:
    """Nothing but brain's own blocks changed: no edit of anybody."""
    if was is None or not (parts := apart(was, was, now)):
        return False
    return parts[0][0].replace(b"\r\n", b"\n") == parts[0][2].replace(b"\r\n", b"\n")


def together(rel: str, base: bytes | None, ours: bytes, theirs: bytes) -> tuple[bytes, bytes | None]:
    if ours == theirs or theirs == base:
        return ours, None
    if ours == base:
        return theirs, None
    if rel.startswith(DAYS) and rel.endswith(".md"):
        try:
            texts = [x.decode("utf-8-sig") for x in (base or b"", ours, theirs)]
            return (repeats.combine(byItem, *texts) if rel == repeats.REL else byItem(*texts)).encode("utf-8"), None
        except UnicodeDecodeError:
            return ours, theirs
    if rel == "settings.json" and (whole := byKey(base, ours, theirs)):
        return whole, None
    if base is not None and b"\0" not in base + ours + theirs:
        merged, clean = byLine(base, ours, theirs)
        if clean:
            return merged, None
    return ours, theirs


def longer(one: bytes, two: bytes, card: bool = False) -> bytes | None:
    """The one that holds every line of the other (the same note, written on further), else None. card: a session's; its heading
    says when it was last written."""
    a, b = ([x.strip() for x in side.splitlines() if x.strip() and not (card and CARD_HEAD.match(x))] for side in (one, two))
    return two if all(x in b for x in a) else one if all(x in a for x in b) else None


def sameButMarkers(one: bytes, two: bytes) -> bool:
    """Equal when the conflict marker lines (their labels differ) are left out."""
    strip = lambda data: [x for x in data.replace(b"\r\n", b"\n").split(b"\n") if not x.startswith(MARKERS)]  # noqa: E731
    return strip(one) == strip(two)
