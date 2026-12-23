"""Session cards: one file per session in lastSessions/, kept short without losing anything (session start,
`brain doctor --fix`, `brain cards`).

File: lastSessions/session-YYYY-MM-DD-HHmm-<agent>-<session8>.md (core/names.py; name order = time order; agent claude, codex or
antigravity; `unknown` when the client gives no session id, then `-2`, `-3` ... if the name is taken). Session start
names the file (cardPath: the session's existing file, else a new name from the start time); each session writes only
its own file, so parallel sessions never touch each other's card (decision 2026-12-13).
Card text: `## YYYY-MM-DD HH:mm · topic · <session8>`, optional ` [keep]` at the end (parse()), 1-3 `- ` lines,
`**Decision:**`, `**Open:**`, `**Project:**` lines. A file without such a heading still counts (date and time from its name).
Which cards move, by the heading's date (never by file order):
  - date: a card stays if it is dated today or on the newest earlier day that has cards (after a break the
    last working day is still there); older cards move. `[keep]` cards stay.
  - cap: while all cards together are over CAP characters, the oldest move too, even today's; `[keep]` cards
    move only after all others; the newest card never moves.
Where a moving card goes, oldest first:
  - diary/diary-<card date>.md under `## Sessions` as `### HH:mm · topic · <session8>` with all the card's text (file
    from templates/diary.md if missing); an identical entry already there is not added again.
  - each `**Open:**` line -> memory/threads.md: `### <topic>`, `Status: open (<card date>)`, `Next step:`,
    only if no `### <topic>` exists yet.
  - each `**Decision:**` line -> projects/<p>/<p>.md `## Decisions` as `- <card date>: <text>`, once; <p> from a
    `**Project:** <p>` line, else a topic equal to a project name; no such project note: skipped (no guessing).
All of these are written first, each only if it still has the text it was read with (else everything is read again: a
parallel session edits threads.md too), and looked up again. The card file is removed last, and only if nobody changed it
meanwhile (its text is in the diary by then: nothing is lost, K17). After a crash the next run skips what is already
there. A card that is not UTF-8 is shown but stays where it is until `brain doctor --fix` has converted it.
The whole run holds the brain's "cards" lock (core/lock.py): two session starts never archive at once.
"""

import re
import sys
from datetime import datetime
from pathlib import Path

from core import fsUtil, lock, names
from core.sections import appendTo, closed, headingsAt, inCode, withoutFences

DIR = "lastSessions"
CAP = 3000  # characters of all card files together
UNKNOWN_SESSION = "--------"  # session8 when the client gives no session id
UNKNOWN_NAME = "unknown"  # the same in a file name
AGENTS = ("claude", "codex", "antigravity")
KEEP_MARK = re.compile(r"\s*\[keep\]\s*$", re.I)  # only at the end of the heading
# `## YYYY-MM-DD HH:mm · topic · <session8>` (current) or `## YYYY-MM-DD HH:mm · topic` (older cards). session8 is
# hex (all clients give UUID-like ids) or `--------`, so `· website · redesign` stays one topic.
HEADING = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s*(?:·\s*)?(.*?)"
                     r"(?:\s*·\s*([0-9A-Fa-f]{8}|-{8}))?\s*$")
NAME = re.compile(r"^(?:session-)?(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})-([a-z]+)-([0-9A-Za-z_]{1,8})(?:-(\d+))?\.md$")
FRONT = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
TRIES = 5  # of an archive that meets a parallel edit
SAID = r"(\s*)([-*]\s+)?\*\*%s:\*\*\s*(.*?)\s*$"  # one line: `**Open:** ...`, `- **Open:** ...`
UNDER = re.compile(r"(\s*)[-*]\s+(?!\*\*\w+:\*\*)(.+?)\s*$")
PROJECT = re.compile(r"^\s*(?:[-*]\s+)?\*\*Project:\*\*[ \t]*\[*([^\]\n]*?)\]*[ \t]*$", re.M)
LISTED = re.compile(r"(?m)^\s*-\s+(?:\d{4}-\d{2}-\d{2}:\s*)?(.+)$")  # a `- YYYY-MM-DD: decision` line
EMPTY = {"", "-", "none", "n/a", "na", "no", "nothing", "yok", "hiçbiri", "hicbiri"}  # `**Open:** none` carries nothing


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
    at = headingsAt(text)
    return text[:at[0]] if at else text, [text[a:b] for a, b in zip(at, [*at[1:], len(text)])]


def said(content: str, mark: str) -> list[str]:
    """What the card says after `**<mark>:**`; nothing on that line: the list under it."""
    out, lines = [], withoutFences(content).split("\n")
    for n, line in enumerate(lines):
        if not (m := re.match(SAID % mark, line)):
            continue
        found = [m.group(3)] if m.group(3) else []
        for below in lines[n + 1:] if not found else ():
            b = UNDER.match(below)
            if not b or m.group(2) and len(b.group(1)) <= len(m.group(1)):
                break
            found.append(b.group(2))
        out += [x for x in found if x.rstrip(".").lower() not in EMPTY]
    return out


def low(text: str) -> str:
    """To compare topics: a dotless i is an i too (the card says "isik", threads.md says it with Turkish letters)."""
    return text.replace("\u0130", "i").lower().replace("\u0131", "i")


def closedOn(text: str, topic: str) -> str | None:
    """The newest day under `### topic` in this part of threads.md ("": none is given); None: the topic is not in it."""
    found = [part for part in re.split(r"(?m)^(?=###?\s)", text)
             if (m := re.match(r"###\s+(.+?)\s*$", part.split("\n", 1)[0])) and low(m.group(1)) == low(topic)]
    if not found:
        return None
    status = "\n".join(x for part in found for x in part.split("\n") if "status" in x.lower())
    return max(re.findall(r"\d{4}-\d{2}-\d{2}", status or "\n".join(found)), default="")


def same(decision: str) -> str:
    """Decision text for the once-only check: case, a trailing `Why: ...` and end dots ignored."""
    return re.split(r"\s+why:", decision.strip().lower())[0].rstrip(". ")


def diaryStart(brain: Path, day: str) -> str:
    """A new diary note: the template, plus `Plan: [[plans/plan-<day>]]` under the heading when that day has a plan
    (the day's two notes link in the graph)."""
    template = brain / "templates" / "diary.md"
    if template.is_file():
        text = fsUtil.readText(template)
        for tag in ("{{date:YYYY-MM-DD}}", "{{date}}", "{{title}}"):
            text = text.replace(tag, day)
    else:
        text = f"# {day}\n"
    link = names.dayLink("plans", day)
    if names.dayPath(brain, "plans", day).is_file() and link not in text:
        head, sep, rest = text.partition("\n")
        text = f"{head}\n\nPlan: {link}\n" + (("\n" + rest.lstrip("\n")) if rest.strip() else "")
    return text


def findProject(brain: Path, name: str) -> Path | None:
    """projects/<p>/<p>.md for a project named exactly name (case ignored), or None."""
    name = name.strip().removesuffix(".md")
    if name.startswith("projects/"):  # a link with its whole path
        name = name.split("/")[1]
    root = brain / "projects"
    if not name or not root.is_dir():
        return None
    for folder in sorted(root.iterdir()):
        if folder.is_dir() and folder.name.lower() == name.lower():
            note = folder / f"{folder.name}.md"
            return note if note.is_file() else None
    return None


# ---- card files ----

def nameSession(session8: str) -> str:
    """session8 as it goes into a file name: UNKNOWN_NAME when there is none."""
    return UNKNOWN_NAME if not session8 or session8 == UNKNOWN_SESSION else (re.sub(r"[^0-9A-Za-z_]", "", session8)[:8] or UNKNOWN_NAME)


def ofSession(brain: Path, agent: str, session8: str) -> list[Path]:
    """The session's card files by name (normally one), oldest first; [] without a session id."""
    sid = nameSession(session8)
    return [] if sid == UNKNOWN_NAME else sorted((brain / DIR).glob(f"*-{agent}-{sid}.md"))


def cardPath(brain: Path, agent: str, session8: str, when: datetime | None = None) -> Path:
    """This session's card file: the one it already has (a resumed session), else a new name from when."""
    folder = brain / DIR
    sid = nameSession(session8)
    agent = agent if agent in AGENTS else UNKNOWN_NAME
    if mine := ofSession(brain, agent, session8):
        return mine[-1]
    base = f"{names.SESSION}-{(when or datetime.now()):%Y-%m-%d-%H%M}-{agent}-{sid}"
    path, n = folder / f"{base}.md", 2
    while sid == UNKNOWN_NAME and path.exists():
        path, n = folder / f"{base}-{n}.md", n + 1
    return path


def nameInfo(name: str) -> dict | None:
    m = NAME.match(name)
    if not m:
        return None
    day, hh, mm, agent, sid, _ = m.groups()
    return {"date": day, "time": f"{hh}:{mm}", "agent": agent, "session": None if sid == UNKNOWN_NAME else sid}


def headings(text: str) -> list[str]:
    return [part.split("\n", 1)[0] for part in split(text)[1]]


def load(brain: Path) -> list[dict]:
    """Card files of lastSessions/, newest first: {path, text, info (date, time, topic, session, keep), heading, utf8}.
    A file without a card heading takes date and time from its name; a file with neither is no card (left alone)."""
    folder = brain / DIR
    out = []
    for f in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        utf8 = True
        try:
            text = fsUtil.readText(f)
        except UnicodeDecodeError:
            text, utf8 = fsUtil.readNote(f), False
        except OSError:
            continue
        first = next((line for line in text.splitlines() if line.startswith("## ")), "")
        info, heading = parse(first), True
        named = nameInfo(f.name)
        if info is None:
            if named is None:
                continue
            info, heading = {"date": named["date"], "time": named["time"], "topic": "",
                             "session": named["session"], "keep": False}, False
        else:  # several headings (added below instead of rewritten): the newest says when it was last written
            newest = max((h for h in map(parse, headings(text)) if h), key=lambda h: (h["date"], h["time"]), default=info)
            own = "" if info["date"] == newest["date"] else info["date"] + " "
            info = {**info, "date": newest["date"], "time": newest["time"], "keep": info["keep"] or newest["keep"],
                    "began": own + info["time"]}
        if heading and info["session"] is None and named and named["session"]:
            info["session"] = named["session"]
        out.append({"path": f, "text": text, "info": info, "heading": heading, "utf8": utf8})
    return sorted(out, key=lambda c: (c["info"]["date"], c["info"]["time"], c["path"].name), reverse=True)


def pieces(card: dict) -> tuple[str, str, str, str]:
    """(frontmatter without its fences, other text above the heading, the heading line, the text below it); without a
    card heading all but the frontmatter is the text below."""
    front, text = "", card["text"]
    if m := FRONT.match(text):
        front, text = m.group(1).strip("\n"), text[m.end():]
    lines = text.splitlines()
    at = next((i for i, line in enumerate(lines) if line.startswith("## ")), None) if card["heading"] else None
    if at is None:
        return front, "", "", text.strip()
    return front, "\n".join(lines[:at]).strip(), lines[at], "\n".join(lines[at + 1:]).strip()


def liveText(brain: Path) -> tuple[str, str]:
    """(source shown in context, all cards as one `## `-sectioned text, newest first); no frontmatter, no `# ` title."""
    parts = []
    for c in load(brain):
        i = c["info"]
        _, above, heading, below = pieces(c)
        above = re.sub(r"\A# .*\n*", "", above)
        heading = heading or f"## {i['date']} {i['time']} · {c['path'].stem} · {i['session'] or UNKNOWN_SESSION}"
        parts.append("\n".join(x for x in (heading, above, below) if x))
    return f"{DIR}/", "\n\n".join(parts)


def body(card: dict) -> str:
    """All the card's text but its heading, for the diary: what stood above the heading first. Its other headings go two
    levels down, so they stay under the card's own `### `. brain's block marks that it quotes are marks no more: the next pass
    would take the text between them for a block of the diary."""
    front, above, _, below = pieces(card)
    code = inCode(below)
    below = re.sub(r"<!-- brain:(?=(?:related|contents) )", lambda m: m.group() if code(m.start()) else "<!-- brain ", below)
    code = inCode(below)
    below = re.sub(r"(?m)^#{1,6}(?=[ \t])", lambda m: m.group() if code(m.start()) else ("##" + m.group())[:6], below)
    return closed("\n".join(x for x in (front, above, below.strip()) if x))


# ---- archive ----

def plan(brain: Path, now: datetime | None = None) -> dict | None:
    """What archive() would do: moves, file texts to write (in order), the texts they were made from (None: no file),
    report lines. None: no lastSessions/."""
    if not (brain / DIR).is_dir():
        return None
    today = f"{(now or datetime.now()):%Y-%m-%d}"
    cards = load(brain)  # newest first
    lastDay = max((c["info"]["date"] for c in cards if c["info"]["date"] < today), default=None)
    for c in cards:
        i = c["info"]
        if c["utf8"] and not (i["keep"] or i["date"] >= today or i["date"] == lastDay):
            c["why"] = "date"
    stay = [c for c in cards if "why" not in c]
    size = lambda: sum(len(c["text"]) for c in stay)  # noqa: E731
    for c in [c for c in reversed(stay[1:]) if c["utf8"] and not c["info"]["keep"]] + \
             [c for c in reversed(stay[1:]) if c["utf8"] and c["info"]["keep"]]:  # oldest first, [keep] last, newest never
        if size() <= CAP:
            break
        c["why"] = "cap"
        stay.remove(c)
    moves = [c for c in reversed(cards) if "why" in c]  # oldest first
    result = {"moves": moves, "writes": {}, "read": {}, "lines": [], "cards": len(cards), "stay": len(stay), "chars": size()}
    texts, lines = result["writes"], result["lines"]

    def text(path: Path, start: str) -> str:
        if path not in texts:
            old = result["read"][path] = fsUtil.readText(path) if path.is_file() else None
            texts[path] = start if old is None else old
        return texts[path]

    rel = lambda p: p.relative_to(brain).as_posix()  # noqa: E731
    for c in moves:
        i = c["info"]
        title = " · ".join(x for x in (i.get("began", i["time"]), i["topic"], i["session"]) if x)
        content = body(c)
        diary = names.dayPath(brain, "diary", i["date"])
        current = text(diary, diaryStart(brain, i["date"]))
        entry = f"### {title}\n{content}\n" if content else f"### {title}\n"
        there = f"\n{entry.strip()}\n" in f"\n{current}\n"  # anywhere: what it quotes may look like the end of the section
        lines.append(f"move {rel(c['path'])} ({'over ' + str(CAP) + ' chars' if c['why'] == 'cap' else 'older day'})"
                     + (f": already in {rel(diary)}" if there else f" -> {rel(diary)} ## Sessions"))
        if not there:
            texts[diary] = appendTo(current, "Sessions", entry)
        opens = said(content, "Open")
        if opens:
            topic = i["topic"] or f"session {i['date']} {i['time']}"
            threads = brain / "memory" / "threads.md"
            current = text(threads, "# Open Threads\n\n## Closed\n")
            m = re.search(r"(?m)^## Closed[ \t]*$", current)
            before = closedOn(current[m.start():], topic) if m else None
            if closedOn(current[:m.start()] if m else current, topic) is not None:
                lines.append(f"  open: memory/threads.md already has ### {topic}")
            elif before is not None and before >= i["date"]:
                lines.append(f"  open: ### {topic} was closed since ({before})")
            else:
                entry = f"### {topic}\nStatus: open ({i['date']})\nNext step: {'; '.join(opens)}\n"
                texts[threads] = (current[:m.start()].rstrip("\n") + "\n\n" + entry + "\n" + current[m.start():]
                                  if m else current.rstrip("\n") + "\n\n" + entry)
                lines.append(f"  open -> memory/threads.md ### {topic}")
        decisions = said(content, "Decision")
        if decisions:
            named = PROJECT.search(content)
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
        lines.append(f"{DIR}/: {len(stay)} cards stay, {size()} chars (cap {CAP})")
    return result


def archive(brain: Path, now: datetime | None = None, written: list | None = None) -> int:
    """Move due cards out of lastSessions/ (see the module doc); number of cards moved. written: the paths
    written are appended to it (the card reminder does not count them as a session's work). Busy lock: 0, the
    next session start does it."""
    from undo import journal  # noqa: PLC0415
    try:
        with lock.held(brain, "cards"), journal.others(brain, "cards"):  # no session's work (brain undo)
            first = {}  # card path: its text at the first look
            for _ in range(TRIES):
                result = plan(brain, now)
                if not result or not result["moves"]:
                    return 0
                for c in result["moves"]:
                    first.setdefault(c["path"], c["text"])
                todo = [(path, text) for path, text in result["writes"].items() if text != result["read"][path]]
                if not todo:  # all of it is there, read again after the writes: a parallel edit may have undone them
                    break
                try:
                    for path, text in todo:
                        fsUtil.atomicWrite(path, text, root=brain, keepNewlines=True, expect=result["read"][path])
                        if written is not None:
                            written.append(path)
                except fsUtil.Changed:  # a parallel edit: plan again with the new text
                    continue
            else:
                return 0
            moved = 0
            for c in result["moves"]:
                try:
                    if not fsUtil.readText(c["path"]) == c["text"] == first[c["path"]]:
                        continue  # its session wrote meanwhile: stays, the next run moves the new text
                    fsUtil.unlink(c["path"])  # its text is in the diary now (K17: nothing lost)
                    moved += 1
                except OSError:  # gone, or another program holds it: the others still move
                    continue
            return moved
    except (lock.Busy, UnicodeDecodeError):  # a target that is not UTF-8 (brain doctor --fix): the cards wait
        return 0


def run(brain: Path, preview: bool = False, now: datetime | None = None) -> None:
    """`brain cards [--preview]`: print what moves where; with preview nothing is written."""
    if hasattr(sys.stdout, "reconfigure"):  # headings have `·`; a pipe may be cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    result = plan(brain, now)
    if result is None:
        print(f"no {DIR}/ folder")
        return
    if not result["moves"]:
        print(f"nothing to move: {result['cards']} cards, {result['chars']} chars (cap {CAP})")
        return
    print("\n".join(result["lines"]))
    if preview:
        print("preview: nothing written")
    elif archive(brain, now) == len(result["moves"]):
        print("done")
    else:
        print("some cards changed meanwhile, are open in another program (or another session was archiving): run again to finish")
