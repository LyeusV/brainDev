"""Keep memory/lastSession.md short without losing anything (session start, `brain doctor --fix`, `brain cards`).

Card heading: `## YYYY-MM-DD HH:mm · topic · <session8>`, optional ` [keep]` at the end (parse(); older cards
have no session8). Which cards move, by the heading's date (never by their order in the file):
  - date: a card stays if it is dated today or on the newest earlier day that has cards (after a break the
    last working day is still there); older cards move. `[keep]` cards stay.
  - cap: while the file would be over CAP characters, the oldest cards move too, even today's; `[keep]` cards
    move only after all others; the newest card never moves.
  - a `## ` section that is no card heading never moves.
Where a moving card goes, oldest first:
  - diary/<card date>.md under `## Sessions` as `### HH:mm · topic · <session8>` (file from templates/diary.md
    if missing); an identical entry already there is not added again.
  - each `**Open:**` line -> memory/threads.md: `### <topic>`, `Status: open (<card date>)`, `Next step:`,
    only if no `### <topic>` exists yet.
  - each `**Decision:**` line -> projects/<p>/<p>.md `## Decisions` as `- <card date>: <text>`, once; <p> from a
    `**Project:** <p>` line, else a topic equal to a project name; no such project note: skipped (no guessing).
All of these are written first, memory/lastSession.md last (and only if nobody changed it meanwhile): a crash can
only leave duplicates, and the next run skips what is already there. Nothing is deleted (K17).
"""

import re
import sys
from datetime import datetime
from pathlib import Path

from core import fsUtil

CAP = 3000  # characters of memory/lastSession.md
UNKNOWN_SESSION = "--------"  # session8 when the client gives no session id
KEEP_MARK = re.compile(r"\s*\[keep\]\s*$", re.I)  # only at the end of the heading
# `## YYYY-MM-DD HH:mm · topic · <session8>` (format 1) or `## YYYY-MM-DD HH:mm · topic` (older cards). session8 is
# hex (all clients give UUID-like ids) or `--------`, so `· website · redesign` stays one topic.
HEADING = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s*(?:·\s*)?(.*?)"
                     r"(?:\s*·\s*([0-9A-Fa-f]{8}|-{8}))?\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
OPEN = re.compile(r"^\s*(?:[-*]\s+)?\*\*Open:\*\*\s*(.*?)\s*$", re.M)
DECISION = re.compile(r"^\s*(?:[-*]\s+)?\*\*Decision:\*\*\s*(.*?)\s*$", re.M)
PROJECT = re.compile(r"^\s*(?:[-*]\s+)?\*\*Project:\*\*\s*\[*([^\]\n]*?)\]*\s*$", re.M)
LISTED = re.compile(r"(?m)^\s*-\s+(?:\d{4}-\d{2}-\d{2}:\s*)?(.+)$")  # a `- YYYY-MM-DD: decision` line
EMPTY = {"", "-", "none", "n/a", "na", "no", "nothing"}  # `**Open:** none` carries nothing


def parse(heading: str) -> dict | None:
    """Parts of a card heading line: date, time, topic, session (None for old cards), keep; None if no card heading."""
    line = heading.strip()
    keep = bool(KEEP_MARK.search(line))
    m = HEADING.match(KEEP_MARK.sub("", line))
    if not m:
        return None
    day, time, topic, session = m.groups()
    return {"date": day, "time": time, "topic": (topic or "").strip(), "session": session, "keep": keep}


def split(text: str) -> tuple[str, list[str]]:
    """(text before the first card, sections); a section starts with '## ' outside a code fence."""
    head, parts, fence = [], [], False
    for line in text.splitlines(keepends=True):
        if FENCE.match(line):
            fence = not fence
        if line.startswith("## ") and not fence:
            parts.append([line])
        else:
            (parts[-1] if parts else head).append(line)
    return "".join(head), ["".join(p) for p in parts]


def join(head: str, parts: list[str]) -> str:
    body = "".join(p.rstrip("\n") + "\n\n" for p in parts)
    return (head + body).rstrip("\n") + "\n"


def section(text: str, name: str) -> tuple[int, int] | None:
    """(start, end) of the `## name` section (heading line included), or None."""
    m = re.search(rf"(?m)^## {re.escape(name)}[ \t]*$", text)
    if not m:
        return None
    nxt = re.search(r"(?m)^## ", text[m.end():])
    return m.start(), (m.end() + nxt.start() if nxt else len(text))


def appendTo(text: str, name: str, entry: str) -> str:
    """text with entry at the end of section `## name` (the section is added at the end if missing)."""
    if section(text, name) is None:
        text = text.rstrip("\n") + f"\n\n## {name}\n"
    start, end = section(text, name)
    body = text[start:end].rstrip("\n") + "\n" + entry
    return text[:start] + body + ("\n" + text[end:] if end < len(text) else "")


def same(decision: str) -> str:
    """Decision text for the once-only check: case, a trailing `Why: ...` and end dots ignored."""
    return re.split(r"\s+why:", decision.strip().lower())[0].rstrip(". ")


def diaryStart(brain: Path, day: str) -> str:
    template = brain / "templates" / "diary.md"
    if template.is_file():
        text = fsUtil.readText(template)
        for tag in ("{{date:YYYY-MM-DD}}", "{{date}}", "{{title}}"):
            text = text.replace(tag, day)
        return text
    return f"# {day}\n"


def findProject(brain: Path, name: str) -> Path | None:
    """projects/<p>/<p>.md for a project named exactly name (case ignored), or None."""
    name = name.strip()
    root = brain / "projects"
    if not name or not root.is_dir():
        return None
    for folder in sorted(root.iterdir()):
        if folder.is_dir() and folder.name.lower() == name.lower():
            note = folder / f"{folder.name}.md"
            return note if note.is_file() else None
    return None


def plan(brain: Path, now: datetime | None = None) -> dict | None:
    """What archive() would do: moves, file texts to write (in order), new live text, report lines. None: no file."""
    file = brain / "memory" / "lastSession.md"
    if not file.is_file():
        return None
    original = fsUtil.readText(file)
    head, parts = split(original)
    today = f"{(now or datetime.now()):%Y-%m-%d}"
    cards = [{"text": p, "info": parse(p.partition("\n")[0])} for p in parts]
    dated = sorted((c for c in cards if c["info"]), key=lambda c: (c["info"]["date"], c["info"]["time"]),
                   reverse=True)  # newest first; same time: file order
    others = [c["text"] for c in cards if not c["info"]]
    lastDay = max((c["info"]["date"] for c in dated if c["info"]["date"] < today), default=None)
    for c in dated:
        i = c["info"]
        if not (i["keep"] or i["date"] >= today or i["date"] == lastDay):
            c["why"] = "date"
    stay = [c for c in dated if "why" not in c]
    live = lambda: join(head, [c["text"] for c in stay] + others)  # noqa: E731
    for c in [c for c in reversed(stay[1:]) if not c["info"]["keep"]] + \
             [c for c in reversed(stay[1:]) if c["info"]["keep"]]:  # oldest first, [keep] last, newest never
        if len(live()) <= CAP:
            break
        c["why"] = "cap"
        stay.remove(c)
    moves = [c for c in reversed(dated) if "why" in c]  # oldest first
    result = {"moves": moves, "writes": {}, "live": live() if moves else None, "original": original, "lines": []}
    texts, lines = result["writes"], result["lines"]

    def text(path: Path, start: str) -> str:
        if path not in texts:
            texts[path] = fsUtil.readText(path) if path.is_file() else start
        return texts[path]

    rel = lambda p: p.relative_to(brain).as_posix()  # noqa: E731
    for c in moves:
        i = c["info"]
        title = " · ".join(x for x in (i["time"], i["topic"], i["session"]) if x)
        body = c["text"].partition("\n")[2].rstrip()
        diary = brain / "diary" / f"{i['date']}.md"
        current = text(diary, diaryStart(brain, i["date"]))
        entry = f"### {title}\n{body}\n" if body else f"### {title}\n"
        span = section(current, "Sessions")
        have = [e.strip() for e in re.split(r"(?m)^(?=### )", current[span[0]:span[1]])] if span else []
        lines.append(f"move {i['date']} {title} ({'over ' + str(CAP) + ' chars' if c['why'] == 'cap' else 'older day'})"
                     + (f" -> {rel(diary)} ## Sessions" if entry.strip() not in have else f": already in {rel(diary)}"))
        if entry.strip() not in have:
            texts[diary] = appendTo(current, "Sessions", entry)
        opens = [o for o in OPEN.findall(body) if o.strip().rstrip(".").lower() not in EMPTY]
        if opens:
            topic = i["topic"] or f"session {i['date']} {i['time']}"
            threads = brain / "memory" / "threads.md"
            current = text(threads, "# Open Threads\n\n## Closed\n")
            known = {t.strip().lower() for t in re.findall(r"(?m)^###\s+(.+?)\s*$", current)}
            if topic.lower() in known:
                lines.append(f"  open: memory/threads.md already has ### {topic}")
            else:
                entry = f"### {topic}\nStatus: open ({i['date']})\nNext step: {'; '.join(opens)}\n"
                m = re.search(r"(?m)^## Closed[ \t]*$", current)
                texts[threads] = (current[:m.start()].rstrip("\n") + "\n\n" + entry + "\n" + current[m.start():]
                                  if m else current.rstrip("\n") + "\n\n" + entry)
                lines.append(f"  open -> memory/threads.md ### {topic}")
        decisions = [d for d in DECISION.findall(body) if d.strip().rstrip(".").lower() not in EMPTY]
        if decisions:
            named = PROJECT.search(body)
            name = named.group(1) if named else i["topic"]
            note = findProject(brain, name)
            if note is None:
                lines.append(f"  decision: no project note for {name!r}, stays in the diary only" if named else
                             "  decision: card names no project, stays in the diary only")
                continue
            for d in decisions:
                current = text(note, "")
                if same(d) in {same(x) for x in LISTED.findall(current)}:
                    lines.append(f"  decision: already in {rel(note)}")
                    continue
                texts[note] = appendTo(current, "Decisions", f"- {i['date']}: {d}\n")
                lines.append(f"  decision -> {rel(note)} ## Decisions")
    if moves:
        lines.append(f"memory/lastSession.md: {len(stay)} cards stay, {len(result['live'])} chars (cap {CAP})")
    return result


def archive(brain: Path, now: datetime | None = None, written: list | None = None) -> int:
    """Move due cards out of memory/lastSession.md (see the module doc); number of cards moved. written: the paths
    written are appended to it (the card reminder does not count them as a session's work)."""
    result = plan(brain, now)
    if not result or not result["moves"]:
        return 0
    for path, text in result["writes"].items():
        old = fsUtil.readText(path) if path.is_file() else None
        if text != old:
            fsUtil.atomicWrite(path, text, root=brain)
            if written is not None:
                written.append(path)
    file = brain / "memory" / "lastSession.md"
    if fsUtil.readText(file) != result["original"]:
        return 0  # a session wrote its card meanwhile: leave the live file, the next run finishes the job
    fsUtil.atomicWrite(file, result["live"], root=brain)
    return len(result["moves"])


def run(brain: Path, preview: bool = False, now: datetime | None = None) -> None:
    """`brain cards [--preview]`: print what moves where; with preview nothing is written."""
    if hasattr(sys.stdout, "reconfigure"):  # headings have `·`; a pipe may be cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    result = plan(brain, now)
    if result is None:
        print("no memory/lastSession.md")
        return
    if not result["moves"]:
        n = sum(1 for p in split(result["original"])[1] if parse(p.partition("\n")[0]))
        print(f"nothing to move: {n} cards, {len(result['original'])} chars (cap {CAP})")
        return
    print("\n".join(result["lines"]))
    if preview:
        print("preview: nothing written")
    elif archive(brain, now):
        print("done")
    else:
        print("memory/lastSession.md changed meanwhile: diary and threads written, run again to finish")
