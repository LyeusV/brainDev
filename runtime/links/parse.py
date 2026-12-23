"""Links in notes, read the way Obsidian (and doctor) does: [[wiki]] and [text](path.md), code is no link.

  resolver(rels)              -> resolve(target, source): the linked note's rel, or None
  links(text, source, resolve) -> (kind, target) pairs: ("note", rel) or ("ghost", name as written)
  namer(rels)                 -> name(rel): the shortest [[...]] that reaches rel (its name; folder/name when the name is
                              not unique)

Resolution: exact path from the brain root, then a unique path suffix (a bare name = the file name anywhere; on a tie
the shortest path), then relative to the linking note; no extension means .md; case-insensitive.
"""

import posixpath
import re
from collections import Counter
from urllib.parse import unquote

from core.sections import withoutCode
from doctor.doctor import MDLINK, WIKILINK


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
    text = withoutCode(text)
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


def namer(rels):
    counts = Counter(r.rsplit("/", 1)[-1].lower() for r in rels)

    def name(rel: str) -> str:
        """[[name]] if no other note has that file name, else [[folder/name]] (path without .md)."""
        path = rel[:-3] if rel.lower().endswith(".md") else rel
        stem = path.rsplit("/", 1)[-1]
        return stem if counts[stem.lower() + ".md"] <= 1 else path
    return name
