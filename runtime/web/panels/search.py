"""Search: ranked full-text search of visible notes (search/index.py: BM25, English stemming, all words first, else
any word), and one note's text for the preview. Without FTS5 in this Python's SQLite: the old scan (all words must
appear, case ignored)."""

from search import index
from web.panels.base import PanelError, cut, titleOf
from web.store import NotAllowed

NAME = "search"
LIMIT = 30
MIN_CHARS = 2
SNIPPET = 220


def snippet(text: str, word: str) -> str:
    i = text.casefold().find(word)
    if i < 0:
        return " ".join(text[:SNIPPET].split())
    start = max(0, i - SNIPPET // 3)
    part = " ".join(text[start:start + SNIPPET].split())
    return ("..." if start else "") + part + ("..." if start + SNIPPET < len(text) else "")


def note(store, rel: str) -> dict:
    try:
        text = store.read(rel)
        path = store.path(rel)
    except NotAllowed as e:
        raise PanelError(404 if str(e) == "missing" else 403, "notAllowed")
    body, short = cut(text)
    return {"path": rel, "text": body, "truncated": short, "chars": len(text),
            "modified": path.stat().st_mtime}


def data(store, query: dict) -> dict:
    if query.get("path"):
        return note(store, query["path"])
    q = (query.get("q") or "").strip()
    words = [w for w in q.casefold().split() if w]
    if len(q) < MIN_CHARS or not words:
        return {"q": q, "results": [], "more": False}
    if index.available():
        showPrivate = index.PRIVATE not in store.hidden
        found = index.search(store.brain, q, LIMIT + 1, private=showPrivate, prefix=bool(query.get("prefix")))
        found = [h for h in found if not store.hiddenRel(h["path"])]
        return {"q": q, "results": [{"path": h["path"], "title": titleOf(store.brain / h["path"]), "hits": h["score"], "snippet": h["snippet"]}
                                    for h in found[:LIMIT]], "more": len(found) > LIMIT}
    return scan(store, q, words)


def scan(store, q: str, words: list) -> dict:
    hits = []
    for rel, path in store.notes():
        text = store.text(path)
        hay = (rel + "\n" + text).casefold()
        if all(w in hay for w in words):
            count = sum(hay.count(w) for w in words)
            try:
                when = path.stat().st_mtime
            except OSError:
                when = 0
            hits.append((count, when, rel, text))
    hits.sort(key=lambda h: (-h[0], -h[1]))
    results = [{"path": rel, "title": titleOf(store.brain / rel), "hits": count, "snippet": snippet(text, words[0])}
               for count, _, rel, text in hits[:LIMIT]]
    return {"q": q, "results": results, "more": len(hits) > LIMIT}


ACTIONS = {}
