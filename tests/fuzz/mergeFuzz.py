"""The merge of one note changed on two machines (sync/merge.py): random trees of headings, items, bullets and text; every new
line must stand under its own parent, nothing old may move, a tick of one side counts."""

import copy
import random

from tests.fuzz import common  # noqa: F401  (the runtime on the path)

from sync import merge

RANK = {"text": 0, "bullet": 1, "item": 1, "heading": 2}  # as Markdown reads them: text, then lists, then headings


class Node:
    def __init__(self, kind: str, name: str, done: bool = False):
        self.kind, self.name, self.done, self.kids = kind, name, done, []


def lines(node: Node, indent: int = 0, level: int = 1) -> list[str]:
    out = []
    for k in node.kids:
        if k.kind == "heading":
            out += ["#" * level + " " + k.name, *lines(k, 0, level + 1)]
        elif k.kind == "text":
            out.append("  " * indent + k.name)
        else:
            box = f"[{'x' if k.done else ' '}] " if k.kind == "item" else ""
            out += ["  " * indent + f"- {box}{k.name}", *lines(k, indent + 1)]
    return out


def textOf(node: Node) -> str:
    return "\n".join(lines(node)) + "\n"


def order(node: Node) -> None:
    node.kids.sort(key=lambda k: RANK[k.kind])
    for k in node.kids:
        order(k)


def walk(node: Node):
    for k in node.kids:
        yield k
        yield from walk(k)


def parse(text: str) -> dict[str, list]:
    """name -> [(parents, done)] of every place it stands at."""
    out, heads, stack = {}, [], []
    for line in filter(str.strip, text.split("\n")):
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            heads, stack = [h for h in heads if h[0] < level], []
            above, name = tuple(h[1] for h in heads), line.lstrip("# ")
            out.setdefault("@".join([name, *above]), []).append((above, None))
            heads.append((level, name))
            continue
        indent, s, done = len(line) - len(line.lstrip()), line.strip(), None
        stack = [x for x in stack if x[0] < indent]
        if s.startswith("- ["):
            done, name = s[3] == "x", s[6:]
        else:
            name = s.removeprefix("- ")
        out.setdefault(name, []).append((tuple(h[1] for h in heads) + tuple(x[1] for x in stack), done))
        if s.startswith("- "):
            stack.append((indent, name))
    return out


def tree(r: random.Random, sameNames: bool) -> Node:
    """A note with headings in headings; sameNames: "Morning" and "Evening" under both."""
    root, made = Node("root", ""), iter(range(1, 999))

    def new(kind: str) -> Node:
        return Node(kind, f"w{next(made)}", kind == "item" and r.random() < .3)
    base = root
    if r.random() >= .3:
        base = Node("heading", "2026-12-24")
        root.kids.append(base)
    for top in ("Work", "Home"):
        h = Node("heading", top)
        base.kids.append(h)
        for name in (("Morning", "Evening") if sameNames else (top + "Part",)):
            part = Node("heading", name)
            h.kids.append(part)
            for _ in range(r.randint(1, 3)):
                item = new(r.choice(["item", "item", "bullet"]))
                part.kids.append(item)
                for _ in range(r.randint(0, 2)):
                    kid = new(r.choice(["item", "bullet", "text"]))
                    item.kids.append(kid)
                    if kid.kind != "text" and r.random() < .4:
                        kid.kids.append(new(r.choice(["item", "bullet", "text"])))
    order(root)
    return root


def change(r: random.Random, root: Node, who: str) -> tuple[Node, set[str]]:
    """A copy that one machine changed (adds, ticks, deletes), and the names it added."""
    n, added = copy.deepcopy(root), set()
    for _ in range(r.randint(1, 4)):
        k, what = r.choice([x for x in walk(n) if x.kind != "text"]), r.random()
        if what < .6:
            x = Node(r.choice(["item", "bullet"] + (["text"] if k.kind != "heading" else [])), f"{who}{len(added)}")
            k.kids.insert(r.randint(0, len(k.kids)), x)
            added.add(x.name)
        elif what < .8 and k.kind == "item" and not k.name.startswith(who):
            k.done = not k.done
        elif k.kind in ("item", "bullet"):
            next(p for p in [n, *walk(n)] if k in p.kids).kids.remove(k)
    order(n)
    return n, added


def run(seed: int) -> str | None:
    r = random.Random(seed)
    root = tree(r, seed % 2 == 0)
    (ours, ourNew), (theirs, theirNew) = change(r, root, "o"), change(r, root, "t")
    old, left, right = parse(textOf(root)), parse(textOf(ours)), parse(textOf(theirs))
    for a, b in ((ours, theirs), (theirs, ours)):
        merged = merge.byItem(textOf(root), textOf(a), textOf(b))
        got = parse(merged)
        bad = [f"{name} stands there twice" for name, places in got.items() if len(places) > 1]
        for src, own in ((left, ourNew), (right, theirNew)):
            for name in own & src.keys():
                if name not in got:
                    bad.append(f"{name} is lost")
                elif got[name][0][0] != src[name][0][0]:
                    bad.append(f"{name} came under {got[name][0][0]}, not {src[name][0][0]}")
        for name in old.keys() & left.keys() & right.keys():
            if "@" in name or old[name][0][1] is None and name in ("2026-12-24", "Work", "Home"):
                continue
            if name not in got:
                bad.append(f"{name} is lost")
                continue
            was, one, two = (x[name][0][1] for x in (old, left, right))
            if got[name][0][0] != old[name][0][0]:
                bad.append(f"{name} moved")
            elif got[name][0][1] != (two if one == was else one):
                bad.append(f"the tick of {name} is wrong")
        if bad:
            return "\n".join([*bad[:4], "--- base", textOf(root), "--- ours", textOf(a), "--- theirs", textOf(b), "--- merged", merged])
    return None
