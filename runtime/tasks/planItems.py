"""The `- [ ]` items of a plan file (plans/plan-<day>.md) as the trees they are: find them, add one, take one or the open
ones out, put a deleted one back. Texts here have LF line ends (fsUtil.rewrite).

A deleted item is a file in the trash like every other delete (K17): trash/<stamp>/plans/plan-<day>.item<line>.md
holds its raw lines; restoring it writes them back into that day's plan, not a file.
"""

import re
from dataclasses import dataclass, field

from core.sections import blockStart, fences, section

ITEM = re.compile(r"^(\s*[-*]\s+\[)([ xX])(\]\s*)(.*?)\s*$")
BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])(?:\s|$)")
TRASHED = re.compile(r"^plans/plan-(\d{4}-\d{2}-\d{2})\.item(\d+)\.md$")


@dataclass
class Branch:
    """A list line with everything under it: lines[start:end]. done: None for a plain list line (no box)."""
    start: int
    end: int
    done: bool | None
    text: str
    depth: int
    under: list["Branch"] = field(default_factory=list)

    def walk(self):
        yield self
        for b in self.under:
            yield from b.walk()


def depthOf(line: str) -> int:
    line = line.expandtabs(4)
    return len(line) - len(line.lstrip())


def fenced(text: str) -> set[int]:
    """Line numbers inside code fences (the marks too): a box there is an example, no item."""
    out: set[int] = set()
    for start, end in fences(text)[0]:
        first = text.count("\n", 0, start)
        out.update(range(first, first + text[start:end].rstrip("\n").count("\n") + 1))
    return out


def trees(text: str) -> list[Branch]:
    """The outermost list lines of text. Under one stands what is indented deeper, also after an empty line."""
    top: list[Branch] = []
    above: list[Branch] = []  # the open branches, outermost first
    code = fenced(text)
    for n, line in enumerate(text.split("\n")):
        if not line.strip():
            continue
        depth, m = depthOf(line), None if n in code else ITEM.match(line)
        if n in code and n - 1 in code and above:  # code is as deep as its first line
            depth = above[-1].depth + 1
        above = [b for b in above if b.depth < depth]
        if n not in code and BULLET.match(line):
            b = Branch(n, n, m.group(2) != " " if m else None, m.group(4) if m else "", depth)
            (above[-1].under if above else top).append(b)
            above.append(b)
        for b in above:
            b.end = n + 1
    return top


def items(text: str) -> list[Branch]:
    """Every item in the order of the file; `- [ ]` alone is the template's empty line."""
    return [b for t in trees(text) for b in t.walk() if b.done is not None and b.text]


def noteCount(lines: list[str], item: Branch) -> int:
    """How many lines right under the item are its notes: all up to its end or the first item under it."""
    first = next((b.start for u in item.under for b in u.walk() if b.done is not None), item.end)
    while not lines[first - 1].strip():
        first -= 1
    return first - item.start - 1


def lead(line: str) -> str:
    return line[:len(line) - len(line.lstrip())]


def shifted(lines: list[str], to: str = "") -> list[str]:
    """lines moved left or right together, so that the least indented one begins with `to`."""
    leads = [lead(x) for x in lines if x.strip()]
    cut = len(min(leads, key=len)) if leads else 0
    return [to + x[min(cut, len(lead(x))):] if x.strip() else "" for x in lines]


def addLines(text: str, new: list[str]) -> str:
    """text with these lines at the end of `## Plan` (in place of the template's empty `- [ ]`)."""
    lines, span = text.split("\n"), section(text, "Plan")
    if not span:
        at = blockStart(text)  # never under brain's own block
        head, tail = (text, "") if at is None else (text[:at], "\n" + text[at:])
        return head.rstrip("\n") + "\n\n## Plan\n" + "\n".join(new) + "\n" + tail
    start = text[:span[0]].count("\n") + 1
    end = text[:span[1]].count("\n") if span[1] < len(text) else len(lines)
    empty = next((t.start for t in trees(text) if start <= t.start < end and t.done is False and not t.text and t.end == t.start + 1), None)
    if empty is not None:
        lines[empty:empty + 1] = new
        return "\n".join(lines)
    last = max((i for i in range(start, end) if lines[i].strip()), default=start - 1)
    lines[last + 1:last + 1] = new
    return "\n".join(lines)


def addItem(text: str, entry: str, mark: str = " ", under: list[str] | None = None) -> str:
    """text with `- [ ] entry` (mark x: done) and the lines under it at the end of `## Plan`."""
    return addLines(text, [f"- [{mark}] {entry}", *(under or [])])


def takeOut(lines: list[str], item: Branch) -> tuple[list[str], list[str]]:
    """(the item and its notes, the lines without them). Items under it stay in the plan, one step out: left as they are
    they would hang under the item above."""
    n = item.start + 1 + noteCount(lines, item)
    return lines[item.start:n], lines[:item.start] + shifted(lines[n:item.end], lead(lines[item.start])) + lines[item.end:]


def openPart(lines: list[str], b: Branch) -> tuple[list[str], list[tuple[int, int]]]:
    """(lines that go to another day, the places they leave) of one tree; see openParts."""
    whole = lines[b.start:b.end], [(b.start, b.end)]
    if b.done is False:
        return whole if b.text or b.under else ([], [])
    parts = [openPart(lines, u) for u in b.under]
    if not any(moved for moved, _ in parts):
        return [], []
    if b.done is None and all(cuts == [(u.start, u.end)] for u, (_, cuts) in zip(b.under, parts)):
        return whole
    head = lines[b.start] if b.done is None else ITEM.sub(lambda m: m.group(1).rstrip("[") + m.group(4), lines[b.start])
    return [head, *(x for moved, _ in parts for x in moved)], [c for _, cuts in parts for c in cuts]


def openParts(text: str) -> list[tuple[list[str], list[tuple[int, int]]]]:
    """What "the rest to tomorrow" takes from `## Plan`, tree by tree:
    - an open item goes with everything under it, done items too (they show how far it is);
    - a done item stays, with what is done under it. What is still open under it goes, and stands there under the done
      item's text as a plain line (no box): it is clear what it belongs to, and nothing done is counted twice;
    - a plain list line ("- Morning") is a heading for the items under it: it goes when all of them go, else it stays
      and is written there too.
    Order and indentation stay. Other sections, code blocks and lines without a box are left alone."""
    span = section(text, "Plan")
    if not span:
        return []
    lines, first, last = text.split("\n"), text.count("\n", 0, span[0]), text.count("\n", 0, span[1])
    parts = [openPart(lines, t) for t in trees(text) if first < t.start and (t.start < last or span[1] == len(text))]
    return [(shifted(moved), cuts) for moved, cuts in parts if moved]


def above(lines: list[str], line: int, depth: int) -> str:
    """The list line that something of this depth at this line stands under ("" none)."""
    for x in reversed(lines[:line]):
        if BULLET.match(x) and depthOf(x) < depth:
            return x.strip()
    return ""


def deleted(text: str, item: Branch, raw: list[str]) -> str:
    """What the trash keeps of an item: its lines, and for one under another that one's text: putBack looks for it."""
    parent = above(text.split("\n"), item.start, item.depth) if item.depth else ""
    return "\n".join(raw) + "\n" + (f"<!-- under: {parent.replace('--', '- -')} -->\n" if parent else "")


UNDER = re.compile(r"\n<!-- under: (.*) -->\s*$")


def putBack(text: str, line: int, raw: str) -> str:
    """text with the deleted item's raw lines at their old line, or at the end of the Plan when that place is gone (outside
    the Plan now, or under another item)."""
    raw = raw.replace("\r\n", "\n").rstrip("\n")
    if parent := UNDER.search(raw):
        raw = raw[:parent.start()].rstrip("\n")
    lines = text.split("\n")
    first, *rest = raw.split("\n")
    span = section(text, "Plan")
    if span:
        head = text.count("\n", 0, span[0])
        end = len(lines) if span[1] == len(text) else text.count("\n", 0, span[1])
        last = max((n for n in range(head, end) if lines[n].strip()), default=head)
        free = line >= len(lines) or not lines[line][:1].isspace() \
            or ITEM.match(lines[line]) and depthOf(lines[line]) <= depthOf(first)  # a deeper one is under the item above
        mine = ITEM.sub(r"\4", above(lines, line, depthOf(first))) == ITEM.sub(r"\4", parent[1].replace("- -", "--")) if parent else True
        if head < line <= last + 1 and free and mine and not {line - 1, line} <= fenced(text):
            lines.insert(line, raw)
            return "\n".join(lines)
    m = ITEM.match(first)
    if not m:  # not an item any more (edited by hand in the trash): kept as one
        return addItem(text, first.strip() or "?", " ", rest)
    return addItem(text, m.group(4), "x" if m.group(2) != " " else " ", shifted(rest, "  "))


def trashRel(day: str, line: int) -> str:
    return f"plans/plan-{day}.item{line}.md"
