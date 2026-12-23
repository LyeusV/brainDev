"""The parts of a note that brain writes into: `## name` sections, and the marked blocks brain writes itself.

  section(text, name)          (start, end) of a section, heading line included
  appendTo(text, name, entry)  entry at the end of that section
  blockSpan(text, kind)        (start, end) of a marked block (BLOCKS: ## Related, ## Contents; links/auto.py writes them)
  blockStart(text)             where the first marked block starts, or None
  foreign(block, kind)         text inside a block that brain did not write
  withoutCode(text)            the text without fenced and inline code (withoutFences: without the fenced)
  cutBlocks(text)              the text without its marked blocks, and the blocks

A section ends at the next `## ` heading, or where a marked block starts: the block's start mark stands above its own
heading, so text put "at the end of the section" by headings alone would land inside the block and be wiped with it at the
next links pass (0.24.1). A `## ` line in a fenced code block is no heading.
"""

import re

BLOCKS = {
    "related": ("<!-- brain:related start: written by brain, edits here are replaced -->", "<!-- brain:related end -->"),
    "contents": ("<!-- brain:contents start: written by brain, edits here are replaced -->",
                 "<!-- brain:contents end -->"),
}
OURS = re.compile(r"^- \[\[(?:(?!\[\[).)+\]\]\s*$")  # a line of our blocks: one link (`[draft] a` is a name too), nothing else
# a line that opens or closes a code fence (```like this``` on one line does neither), a list line, a heading
STOPS = re.compile(r"(?m)^([ \t]*)(?:(`{3,}(?=[^`\n]*$)|~{3,})([^\n]*)|(?:[-*+]|\d{1,9}[.)]|#{2,6})[ \t][^\n]*)$")


def fences(text: str) -> tuple[list[tuple[int, int]], str]:
    """(start, end) of the code fences, and the mark (with its indentation) of one that is still open at the end. One that is
    never closed is no fence for what follows it, but one inside a list item ends with that item, as in Markdown: the next
    list line or heading that stands further left is text again."""
    spans, at, left, dead = [], 0, "", []
    while "```" in text or "~~~" in text:
        start = mark = None
        for m in STOPS.finditer(text, at):
            indent = len(m[1].expandtabs(4))
            if mark is None:
                if m[2] and not any(m[2].startswith(k) and indent <= d for k, d in dead):  # what never ended one ends no like one
                    start, mark, depth = m, m[2], indent
            elif m[2] and m[2].startswith(mark) and not m[3].strip("`~ \t"):
                spans.append((start.start(), m.end()))
                mark = None
            elif not m[2] and indent < depth:
                spans.append((start.start(), m.start()))
                mark = None
        if mark is None:
            break
        left, at = left or start[1] + mark, start.end()
        dead.append((mark, depth))
    return spans, left


def inCode(text: str):
    """at -> it stands in a code fence."""
    spans, _ = fences(text)
    return lambda at: any(a <= at < b for a, b in spans)


QUOTED = re.compile(r"(?m)^[ \t]{0,3}(?:>[ \t]?)+(?=[ \t]*(?:```|~~~))")
INLINE = re.compile(r"`[^`\n]*`")


def withoutFences(text: str) -> str:
    """text without its code fences, also those in a list or a quote."""
    if "```" in text or "~~~" in text:
        text, parts, at = QUOTED.sub("", text), [], 0
        for a, b in fences(text)[0]:
            parts.append(text[at:a])
            at = b
        text = "".join([*parts, text[at:]])
    return text


def withoutCode(text: str) -> str:
    """text without its code fences and inline code: what stands there is an example."""
    return INLINE.sub("", withoutFences(text))


def closed(text: str) -> str:
    """text with a code fence that was left open closed: what is put under it would become code."""
    left = fences(text)[1]
    return f"{text}\n{left}" if left else text


def marks(text: str, mark: str) -> list[int]:
    """Where a block's mark stands; one in a code fence is an example."""
    if mark not in text:
        return []
    code = inCode(text)
    return [m.start() for m in re.finditer(re.escape(mark), text) if not code(m.start())]


def blockSpan(text: str, kind: str) -> tuple[int, int] | None:
    """(start, end) of the first complete block: a start mark whose next mark is its end. A start without its end (cut
    by hand, or quoted in the text) is no block: what follows it is the user's."""
    start, end = BLOCKS[kind]
    starts = marks(text, start)
    ends = marks(text, end) if starts else []
    for n, i in enumerate(starts):
        j = next((e for e in ends if e > i), None)
        if j is None:
            return None
        if n + 1 == len(starts) or j < starts[n + 1]:
            return i, j + len(end)
    return None


def blockStart(text: str) -> int | None:
    return min((span[0] for span in (blockSpan(text, kind) for kind in BLOCKS) if span), default=None)


def foreign(block: str, kind: str) -> str:
    """Text inside the marks that brain did not write (an agent or an older version put it there): never wiped, it goes
    above the block (links/auto.py)."""
    lines = block[len(BLOCKS[kind][0]):-len(BLOCKS[kind][1])].split("\n")
    return "\n".join(x for x in lines if x.rstrip() not in ("## Related", "## Contents") and not OURS.match(x)).strip("\r\n")


def cutBlocks(text: str) -> tuple[str, dict[str, str]]:
    """(text without brain's marked blocks, kind -> block). What others wrote inside one stays in the text, where the block was."""
    found: dict[str, str] = {}
    for kind, (start, end) in BLOCKS.items():
        while span := blockSpan(text, kind):
            block = text[span[0]:span[1]]
            lines = [x.rstrip() for x in block[len(start):-len(end)].split("\n")]
            found.setdefault(kind, "\n".join([start, *(x for x in lines if x in ("## Related", "## Contents") or OURS.match(x)), end]))
            parts = [text[:span[0]].rstrip("\r\n"), foreign(block, kind), text[span[1]:].strip("\r\n")]
            text = "\n\n".join(x for x in parts if x) + "\n"
    return text, found


def headingsAt(text: str) -> list[int]:
    """Where the `## ` headings start (not one in a closed code fence)."""
    code = inCode(text)
    return [m.start() for m in re.finditer(r"(?m)^## ", text) if not code(m.start())]


def nextHeading(text: str, at: int) -> int | None:
    return next((i for i in headingsAt(text) if i >= at), None)


def section(text: str, name: str) -> tuple[int, int] | None:
    code = inCode(text)
    m = next((m for m in re.finditer(rf"(?m)^## {re.escape(name)}[ \t]*$", text) if not code(m.start())), None)
    if not m:
        return None
    ends = [nextHeading(text, m.end())]
    block = blockStart(text[m.end():])
    ends.append(None if block is None else m.end() + block)
    return m.start(), min((e for e in ends if e is not None), default=len(text))


def appendTo(text: str, name: str, entry: str) -> str:
    """text with entry at the end of section `## name` (the section is added at the end if missing). A code fence left open
    above it is closed: a fence in the entry would make the heading code."""
    if section(text, name) is None:
        at = blockStart(text)  # never under brain's own block
        head, tail = (text, "") if at is None else (text[:at], "\n" + text[at:])
        text = closed(head.rstrip("\n")) + f"\n\n## {name}\n" + tail
    start, end = section(text, name)
    if (above := closed(text[:start].rstrip("\n"))) != text[:start].rstrip("\n"):
        text = above + "\n\n" + text[start:]
        start, end = section(text, name)
    body = text[start:end].rstrip("\n") + "\n" + entry
    return text[:start] + body + ("\n" + text[end:] if end < len(text) else "")


FRAME = re.compile(r"\A\ufeff?---\n.*?\n---\n|<!--.*?-->|^#{2,6} [^\n]*$|^Project: \[\[[^\n]*\]\][ \t]*$", re.S | re.M)


def ownLines(text: bytes) -> set[str]:
    """The lines somebody wrote: without the frontmatter, brain's blocks, the template's comments and headings, a task's project."""
    body = cutBlocks(text.decode("utf-8", "replace").replace("\r\n", "\n"))[0]
    return {x.strip() for x in FRAME.sub("", body).split("\n") if x.strip()}
