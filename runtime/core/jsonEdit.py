"""Change a JSON text only where its data changes: spaces, line ends, order and spelling of everything else stay as the
user wrote them. For files brain shares with the user (agent settings, hook files).

  patch(text, new)    text whose data is `new`; an entry added at the end and taken out again gives the same text back
"""

import difflib
import json
import re

SPACE = re.compile(r"[ \t\r\n]*")
SCALAR = re.compile(r'"(?:[^"\\]|\\.)*"|[^\s,\]}]+')


class Node:
    """A value in the text: [start, end), its data, and for { and [ the values in it with where each entry starts."""

    def __init__(self, start: int, end: int, data, kids: list | None = None):
        self.start, self.end, self.data, self.kids = start, end, data, kids  # kids: [(entry start, key or None, Node)]


def parse(text: str, at: int = 0) -> Node:
    """The node tree of a text json.loads accepts."""
    at = SPACE.match(text, at).end()
    if text[at] not in "{[":
        end = SCALAR.match(text, at).end()
        return Node(at, end, json.loads(text[at:end]))
    isObject, start, kids = text[at] == "{", at, []
    at = SPACE.match(text, at + 1).end()
    while text[at] not in "}]":
        first, key = at, None
        if isObject:
            end = SCALAR.match(text, at).end()
            key = json.loads(text[at:end])
            at = SPACE.match(text, end).end() + 1  # the colon
        node = parse(text, at)
        kids.append((first, key, node))
        at = SPACE.match(text, node.end).end()
        if text[at] == ",":
            at = SPACE.match(text, at + 1).end()
    return Node(start, at + 1, {k: n.data for _, k, n in kids} if isObject else [n.data for _, _, n in kids], kids)


def same(a, b) -> bool:
    """Equal data; 1, 1.0 and true are not the same."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


class Patch:
    def __init__(self, text: str):
        self.text, self.edits = text, []
        self.newline = "\r\n" if "\r\n" in text else "\n"
        found = re.search(r"^([ \t]+)\S", text, re.M)
        self.unit = found.group(1) if found else "  "
        self.flat = "\n" not in text.strip() and text.strip() not in ("{}", "[]")  # the user keeps it on one line

    def dump(self, value, indent: str) -> str:
        """value as text; its further lines start with indent."""
        if self.flat or indent is None:
            return json.dumps(value, ensure_ascii=False)
        return json.dumps(value, ensure_ascii=False, indent=self.unit).replace("\n", self.newline + indent)

    def entry(self, key, value, indent) -> str:
        return ("" if key is None else json.dumps(key, ensure_ascii=False) + ": ") + self.dump(value, indent)

    def lineIndent(self, at: int) -> str:
        line = self.text.rfind("\n", 0, at) + 1
        return self.text[line:SPACE.match(self.text, line).end()] if line <= at else ""

    def value(self, node: Node, new) -> None:
        if same(node.data, new):
            return
        if isinstance(node.data, dict) and isinstance(new, dict):
            last = {key: i for i, (_, key, _) in enumerate(node.kids)}  # a key written twice: the last one counts
            keep = {i: new[key] for key, i in last.items() if key in new}
            self.kids(node, keep, {len(node.kids): [(k, v) for k, v in new.items() if k not in last]})
        elif isinstance(node.data, list) and isinstance(new, list):
            self.kids(node, *self.matched(node.data, new))
        else:
            self.edits.append((node.start, node.end, self.dump(new, self.lineIndent(node.start))))

    @staticmethod
    def matched(old: list, new: list) -> tuple[dict, dict]:
        """(old index -> its new value, old index -> new values that come before it)."""
        a, b = ([json.dumps(v, sort_keys=True) for v in x] for x in (old, new))
        keep, add = {}, {}
        for _, i, i2, j, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            pairs = min(i2 - i, j2 - j)
            keep.update({i + n: new[j + n] for n in range(pairs)})
            if j + pairs < j2:
                add[i + pairs] = [(None, v) for v in new[j + pairs:j2]]
        return keep, add

    def kids(self, node: Node, keep: dict, add: dict) -> None:
        """Entries not in keep go, the others get their new value, add (before index) comes in."""
        kids, opened, closed = node.kids, node.start + 1, node.end - 1
        if not keep:
            fresh = [e for i in sorted(add) for e in add[i]]
            indent = self.lineIndent(node.start)
            if self.flat or not fresh:
                text = ", ".join(self.entry(k, v, None) for k, v in fresh)
            else:
                text = ",".join(f"{self.newline}{indent}{self.unit}{self.entry(k, v, indent + self.unit)}" for k, v in fresh)
                text += self.newline + indent
            self.edits.append((opened, closed, text))
            return
        ends = [n.end for _, _, n in kids]
        gap = self.text[self.text.index(",", ends[-2]) + 1:kids[-1][0]] if len(kids) > 1 else self.text[opened:kids[0][0]] or " "
        indent = gap.rpartition("\n")[2] if "\n" in gap else None  # None: entries on one line
        first = min(keep)
        for i in range(len(kids) + 1):
            fresh = [self.entry(k, v, indent) for k, v in add.get(i, [])]
            if i <= first and fresh:
                self.edits.append((kids[first][0], kids[first][0], "".join(f"{e},{gap}" for e in fresh)))
            elif fresh:
                self.edits.append((ends[i - 1], ends[i - 1], "".join(f",{gap}{e}" for e in fresh)))
            if i == len(kids):
                break
            if i in keep:
                self.value(kids[i][2], keep[i])
            elif i < first:
                self.edits.append((kids[i][0], kids[i + 1][0], ""))
            else:
                self.edits.append((ends[i - 1], ends[i], ""))


def patch(text: str, new) -> str:
    """text (JSON, or empty) with the data `new`. No change in the data: the same text."""
    if not text.strip():
        return json.dumps(new, ensure_ascii=False, indent=2) + "\n"
    job = Patch(text)
    job.value(parse(text), new)
    out, at = [], 0
    for start, end, fresh in sorted(job.edits, key=lambda e: e[:2]):
        out += [text[at:start], fresh]
        at = end
    result = "".join(out) + text[at:]
    if not same(json.loads(result), new):  # never seen; a wrong place must not reach the user's file
        return json.dumps(new, ensure_ascii=False, indent=job.unit) + "\n"
    return result
