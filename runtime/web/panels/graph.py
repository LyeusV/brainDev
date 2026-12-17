"""Graph: every visible note as a node and its links ([[wiki]] and [text](path.md)) as edges, like Obsidian's graph.

Links resolve the way Obsidian (and doctor) does: exact path from the brain root, then a unique path suffix (a bare
name = the file name anywhere; on a tie the shortest path), then relative to the linking note; no extension means
.md; case-insensitive. A [[link]] to a note that does not exist yet is a "ghost" node (the page can hide them).
Links in code are examples, not links. Read only: no actions.
"""

import posixpath
import re
from urllib.parse import unquote

from doctor.doctor import CODE, MDLINK, WIKILINK

NAME = "graph"
GHOST = "?"  # id prefix of a note that does not exist yet


def resolver(rels: list[str]):
    lower = {r.lower(): r for r in rels}
    byName: dict[str, list[str]] = {}
    for r in sorted(lower, key=lambda x: (x.count("/"), len(x), x)):
        byName.setdefault(r.rsplit("/", 1)[-1], []).append(r)

    def resolve(target: str, source: str) -> str | None:
        t = target.replace("\\", "/").strip().lstrip("/").lower()
        if not t:
            return None
        for cand in (t, t + ".md"):
            if cand in lower:
                return lower[cand]
            for r in byName.get(cand.rsplit("/", 1)[-1], []):
                if r == cand or r.endswith("/" + cand):
                    return lower[r]
            near = posixpath.normpath(posixpath.join(posixpath.dirname(source.lower()), cand))
            if near in lower:
                return lower[near]
        return None
    return resolve


def links(text: str, source: str, resolve) -> list[tuple[str, str]]:
    """(kind, target) of each link: kind "note" with the target's rel, or "ghost" with the name as written."""
    out = []
    text = CODE.sub("", text)
    for inner in WIKILINK.findall(text):
        target = inner.split("|", 1)[0].split("#", 1)[0].strip().rstrip("\\").strip()  # [[a\|b]] in a table
        if not target:
            continue  # [[#heading]]: the same note
        rel = resolve(target, source)
        if rel:
            out.append(("note", rel))
        elif posixpath.splitext(target)[1].lower() in ("", ".md"):  # [[image.png]] is not a note
            out.append(("ghost", target[:-3] if target.lower().endswith(".md") else target))
    for target in MDLINK.findall(text):
        target = target[1:-1] if target.startswith("<") else target
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
            continue  # web links, same-note headings
        path = unquote(target.split("#", 1)[0]).strip()
        if path.lower().endswith(".md") and (rel := resolve(path, source)):
            out.append(("note", rel))
    return out


def data(store, query: dict) -> dict:
    notes = list(store.notes())
    resolve = resolver([rel for rel, _ in notes])
    nodes = {rel: {"id": rel, "name": path.stem, "folder": rel.split("/", 1)[0] if "/" in rel else "",
                   "private": store.isPrivate(rel), "links": 0} for rel, path in notes}
    edges: set[tuple[str, str]] = set()
    for rel, path in notes:
        for kind, target in links(store.text(path), rel, resolve):
            if kind == "ghost":
                key = GHOST + target.lower()
                nodes.setdefault(key, {"id": key, "name": target, "folder": "", "private": False, "links": 0,
                                       "ghost": True})
                target = key
            if target != rel:
                edges.add((rel, target))
    pairs = {tuple(sorted(e)) for e in edges}  # a link both ways counts once
    for a, b in pairs:
        nodes[a]["links"] += 1
        nodes[b]["links"] += 1
    return {"nodes": list(nodes.values()), "edges": [{"source": a, "target": b} for a, b in sorted(pairs)]}


ACTIONS = {}
