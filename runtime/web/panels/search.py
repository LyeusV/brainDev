"""Search: words in visible notes (all words must appear, case ignored), and one note's text for the preview."""

from web.panels.base import PanelError, cut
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
    results = [{"path": rel, "hits": count, "snippet": snippet(text, words[0])}
               for count, _, rel, text in hits[:LIMIT]]
    return {"q": q, "results": results, "more": len(hits) > LIMIT}


ACTIONS = {}
