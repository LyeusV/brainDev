"""The parts of a note that brain writes into: `## name` sections, and the marked blocks brain writes itself.

  section(text, name)          (start, end) of a section, heading line included
  appendTo(text, name, entry)  entry at the end of that section
  blockSpan(text, kind)        (start, end) of a marked block (BLOCKS: ## Related, ## Contents; links/auto.py writes them)
  blockStart(text)             where the first marked block starts, or None
  foreign(block, kind)         text inside a block that brain did not write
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
FENCED = re.compile(r"(?ms)^[ \t]*(`{3,}(?=[^`\n]*\n)|~{3,})[^\n]*\n.*?^[ \t]*\1[`~]*[ \t]*$")  # ```like this``` on one line opens nothing


def inCode(text: str):
    """at -> it stands in a closed code fence."""
    spans = [m.span() for m in FENCED.finditer(text)] if "```" in text or "~~~" in text else []
    return lambda at: any(a <= at < b for a, b in spans)


def closed(text: str) -> str:
    """text with a code fence that was left open closed: what is put under it would become code."""
    fence = ""
    for line in text.split("\n"):
        if m := re.match(r"[ \t]*(`{3,}(?=[^`]*$)|~{3,})", line):
            if not fence:
                fence = m.group(1)
            elif line.strip().startswith(fence) and not line.strip().strip("`~"):
                fence = ""
    return f"{text}\n{fence}" if fence else text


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
    """text with entry at the end of section `## name` (the section is added at the end if missing)."""
    if section(text, name) is None:
        text = text.rstrip("\n") + f"\n\n## {name}\n"
    start, end = section(text, name)
    body = text[start:end].rstrip("\n") + "\n" + entry
    return text[:start] + body + ("\n" + text[end:] if end < len(text) else "")
