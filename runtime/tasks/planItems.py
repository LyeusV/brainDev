"""The `- [ ]` items of a plan file (plans/plan-<day>.md): find an item's notes, add an item, put a deleted one back.

A deleted item is a file in the trash like every other delete (K17): trash/<stamp>/plans/plan-<day>.item<line>.md
holds its raw lines; restoring it writes them back into that day's plan, not a file.
"""

import re

from core.sections import section

ITEM = re.compile(r"^(\s*[-*]\s+\[)([ xX])(\]\s*)(.*?)\s*$")
PLAN = re.compile(r"(?m)^##\s+Plan\s*$")
TRASHED = re.compile(r"^plans/plan-(\d{4}-\d{2}-\d{2})\.item(\d+)\.md$")


def trashRel(day: str, line: int) -> str:
    return f"plans/plan-{day}.item{line}.md"


def noteCount(lines: list[str], line: int) -> int:
    """How many lines under the item at line are its notes: indented deeper and not a checkbox item (list lines are
    notes too)."""
    m = ITEM.match(lines[line])
    depth = len(m.group(1)) - len(m.group(1).lstrip()) if m else 0
    n = 0
    for x in lines[line + 1:]:
        lead = len(x) - len(x.lstrip())
        if not x.strip() or lead <= depth or ITEM.match(x):
            break
        n += 1
    return n


def addItem(text: str, entry: str, mark: str = " ", notes: list[str] | None = None) -> str:
    """text with `- [ ] entry` (mark x: done) and its note lines at the end of `## Plan` (replacing the template's
    empty `- [ ]`)."""
    line = "\n".join([f"- [{mark}] {entry}", *(notes or [])])
    lines = text.split("\n")
    span = section(text, "Plan")
    if not span:
        return text.rstrip("\n") + f"\n\n## Plan\n{line}\n"
    start = text[:span[0]].count("\n") + 1
    end = text[:span[1]].count("\n") if span[1] < len(text) else len(lines)
    for i in range(start, end):
        if re.fullmatch(r"\s*[-*]\s+\[ \]\s*", lines[i]):
            lines[i] = line
            return "\n".join(lines)
    last = max((i for i in range(start, end) if lines[i].strip()), default=start - 1)
    lines.insert(last + 1, line)
    return "\n".join(lines)


def putBack(text: str, line: int, raw: str) -> str:
    """text with the deleted item's raw lines at their old line, or at the end of the Plan when that place is gone."""
    raw = raw.replace("\r\n", "\n").rstrip("\n")
    lines = text.split("\n")
    plan = PLAN.search(text)
    safe = line >= len(lines) or not lines[line][:1].isspace() or ITEM.match(lines[line])  # never inside notes
    if plan and 0 < line <= len(lines) and text[:plan.start()].count("\n") < line and safe:
        lines.insert(line, raw)
        return "\n".join(lines)
    first, *rest = raw.split("\n")
    m = ITEM.match(first)
    if not m:  # not an item any more (edited by hand in the trash): kept as one
        return addItem(text, first.strip() or "?", " ", rest)
    return addItem(text, m.group(4), "x" if m.group(2) != " " else " ", ["  " + x.strip() for x in rest if x.strip()])
