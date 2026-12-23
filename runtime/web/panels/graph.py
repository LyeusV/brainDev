"""Graph: every visible note as a node and its links ([[wiki]] and [text](path.md)) as edges, like Obsidian's graph.

Links resolve the way Obsidian (and doctor) does: exact path from the brain root, then a unique path suffix (a bare
name = the file name anywhere; on a tie the shortest path), then relative to the linking note; no extension means
.md; case-insensitive. A [[link]] to a note that does not exist yet is a "ghost" node (the page can hide them).
Links in code are examples, not links. Read only: no actions. A node shows the note's file name.
"""

from links.parse import links, resolver  # noqa: F401  (resolver, links: also used by tests)

NAME = "graph"
GHOST = "?"  # id prefix of a note that does not exist yet


def data(store, query: dict) -> dict:
    return store.checked(NAME, lambda: drawn(store))


def drawn(store) -> dict:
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
