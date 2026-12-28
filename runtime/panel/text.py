"""How a panel is written: one Markdown note, panels/<name>.md, that a person can write by hand.

  ---
  type: day            day, week, table, calendar, reminders or window (window.py)
  remind: 10           optional: minutes before a row with a time
  order: 1             optional: its place among the others
  ---
  # Title
  - 07:30 Get up                    rows above the first `## `: every day
  ## Mon-Fri                        a heading that begins with days: rows of these days; after the days it may have a name
  - 09:00-12:00 Work                (`## Mon: chest`). Also Pzt-Cum, Pazartesi, hafta içi, weekend, every day ...
  ## Sat Sun
  - 07:30 Sleep on                  the same time as a row of more days: this one counts
  type table: Markdown tables under such headings. type calendar: `- 2027-01-12 09:00 Exam`. type reminders: the same rows, each told once on
  time (`remind:` minutes before) and ticked when done.

web/src/features/panel/text.ts reads and changes them the same way (both are tested with web/test/panelCases.json)."""

import re
import unicodedata
from datetime import date

DAYS = {name: n for n, names in enumerate((
    "monday mon pazartesi pzt pts", "tuesday tue tues sali sal", "wednesday wed carsamba car crs", "thursday thu thur thurs persembe per prs",
    "friday fri cuma cum", "saturday sat cumartesi cmt cts", "sunday sun pazar paz pzr")) for name in names.split()}
MANY = {"every day": range(7), "daily": range(7), "her gun": range(7), "weekdays": range(5), "weekday": range(5), "hafta ici": range(5),
        "weekend": (5, 6), "weekends": (5, 6), "hafta sonu": (5, 6)}
WORD = re.compile(r"\s*([-–,+&/]|[^\W\d_]+)")
# For a line without the spaces at its end. Notes come from anywhere: no expression here may try the same letters again and again.
HEAD = re.compile(r"^#{2,6}(?=\s)")
ITEM = re.compile(r"^ ?[-*+]\s+(?:\[[ xX]\]\s+)?(\S.*)$")
TIME = re.compile(r"^([0-9]{1,2})[:.]([0-9]{2})(?:\s*[-–]\s*([0-9]{1,2})[:.]([0-9]{2}))?(?:\s+|$)(.*)$")
DATE = re.compile(r"^(?:([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})|([0-9]{1,2})\.([0-9]{1,2})\.([0-9]{4}))(?:\s+|$)(.*)$")
NUMBER = re.compile(r"[0-9]{1,6}")
DASHES = re.compile(r":?-+:?")
FENCE = re.compile(r"^\s*(```|~~~)")


def heading(line: str) -> str | None:
    """What a `## ` line says; None: it is none."""
    line = line.rstrip()
    m = HEAD.match(line)
    return line[m.end():].strip().rstrip("#").rstrip() if m else None


def rule(line: str) -> bool:
    """The line under a table's head."""
    line = line.strip().removeprefix("|").removesuffix("|")
    return "-" in line and all(DASHES.fullmatch(c.strip()) for c in line.split("|"))


def under(line: str) -> bool:
    """Indented text: it belongs to the row right above it."""
    return line[:1] in (" ", "\t") and bool(line.strip()) and not ITEM.match(line.rstrip())


def plain(text: str) -> str:
    text = text.replace("İ", "i").replace("I", "i").lower().replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def daysOf(text: str) -> tuple[list[int] | None, str]:
    """(days 0 Monday .. 6, or None; the rest of the heading)."""
    found, at, span, last, word = set(), 0, False, None, ""
    while m := WORD.match(text, at):
        now, two = plain(m[1]), WORD.match(text, m.end())
        if m[1] in "-–":
            if last is None:
                break
            span, at = True, m.end()
            continue
        if m[1] in ",+&/" or now in ("and", "ve"):
            if last is None:
                break
            after = WORD.match(text, m.end())
            if not after or plain(after[1]) not in DAYS:
                break
            at = m.end()
            continue
        both = f"{now} {plain(two[1])}" if two else ""
        if now in DAYS:
            day = DAYS[now]
            found |= {(last + n) % 7 for n in range((day - last) % 7 + 1)} if span else {day}
            last, at = day, m.end()
        elif both in MANY or now in MANY:
            found |= set(MANY[both] if both in MANY else MANY[now])
            last, at = max(found), (two if both in MANY else m).end()
        else:
            break
        span, word = False, now
    if not found or len(word) < 4 and re.match(r"\s*[^\W\d_]", text[at:]):  # "Car care": a short name needs a sign after it
        return None, text.strip()
    return sorted(found), re.sub(r"^[\s:·|(–-]+|\)\s*$", "", text[at:]).strip()


def front(text: str) -> tuple[dict, int]:
    """The frontmatter, and the first line after it."""
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return {}, 0
    for n, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            pairs = (x.split(":", 1) for x in lines[1:n] if ":" in x)
            return {k.strip().lower(): re.sub(r"^([\"'])(.*)\1$", r"\2", v.strip()) for k, v in pairs}, n + 1
    return {}, 0


def clock(h: str, m: str) -> str | None:
    return f"{int(h):02d}:{m}" if int(h) < 24 and int(m) < 60 else "00:00" if (int(h), m) == (24, "00") else None


def cells(line: str) -> list[str]:
    line = line.strip().removeprefix("|")
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", line)]


def row(line: str, text: str) -> dict:
    """A list row: {line, key, text, time, end, date}. key: what a tick of a day remembers."""
    out = {"line": line, "key": " ".join(text.split()), "text": text, "time": "", "end": "", "date": "", "more": []}
    if m := DATE.match(text):
        y, mo, d = (int(x) for x in ((m[1], m[2], m[3]) if m[1] else (m[6], m[5], m[4])))
        try:
            if y >= 1000:
                out.update(date=f"{date(y, mo, d)}", text=m[7])
        except ValueError:  # there is no such day
            pass
    if (m := TIME.match(out["text"])) and (at := clock(m[1], m[2])) and (not m[3] or clock(m[3], m[4])):
        out.update(time=at, end=clock(m[3], m[4]) if m[3] else "", text=m[5])
    return out


def parse(text: str) -> dict:
    """{type, title, remind, order, sections: [{heading, title, days, rows, columns}]}; rows of a table: {line, key, cells}. A second table
    under the same heading is a section of its own."""
    head, at = front(text)
    lines, title, fence, last, headAt = text.split("\n"), "", False, -1, -1  # last: the line of the row above, with what is under it
    sections = [{"heading": "", "title": "", "days": None, "rows": [], "columns": []}]
    for n in range(at, len(lines)):
        line, now = lines[n].rstrip(), sections[-1]
        if FENCE.match(line):
            fence = not fence
        if fence or FENCE.match(line):
            continue
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif (name := heading(line)) is not None:
            days, name = daysOf(name)
            sections.append({"heading": line, "title": name, "days": days, "rows": [], "columns": []})
        elif line.lstrip().startswith("|"):
            all_, first = cells(line), not (n > at and lines[n - 1].lstrip().startswith("|"))
            if rule(line) and (first or headAt == n - 1):
                continue
            if first and n + 1 < len(lines) and rule(lines[n + 1]) and "|" in lines[n + 1]:
                headAt = n
                if now["columns"] or any("cells" in r for r in now["rows"]):
                    now = {**now, "title": "", "rows": []}
                    sections.append(now)
                now["columns"] = all_
            else:
                now["rows"].append({"line": line, "key": " ".join(next((c for c in all_ if c), "").split()), "cells": all_})
        elif m := ITEM.match(line):
            now["rows"].append(row(line, m[1]))
            last = n
        elif under(line) and last == n - 1 and now["rows"]:
            now["rows"][-1]["more"].append(line.strip())
            last = n
    remind, order = (int(head[k]) if NUMBER.fullmatch(head.get(k, "")) else None for k in ("remind", "order"))
    return {"type": head.get("type", "").lower(), "title": title, "remind": remind if remind is not None and remind <= 1440 else None,
            "order": 999 if order is None else order, "sections": sections}


def rowsOn(sections: list[dict], weekday: int) -> list[dict]:
    """The list rows of a day, by time, those without a time last. The same time twice: the row that is for fewer days counts."""
    found = [(7 if s["days"] is None else len(s["days"]), r) for s in sections if s["days"] is None or weekday in s["days"] for r in s["rows"] if "text" in r]
    least = {}
    for many, r in found:
        if r["time"]:
            least[r["time"]] = min(many, least.get(r["time"], 9))
    kept = [r for many, r in found if not r["time"] or many == least[r["time"]]]
    return sorted(kept, key=lambda r: r["time"] or "99")


# ---- changing ----
class Gone(Exception):
    """The line is not there any more."""


def coded(lines: list[str], begin: int) -> list[bool]:
    """Which lines are in a block of code (after the frontmatter)."""
    out, inside = [], False
    for n, line in enumerate(lines):
        mark = n >= begin and bool(FENCE.match(line))
        out.append(inside or mark)
        inside ^= mark
    return out


def nth(lines: list[str], begin: int, op: dict) -> int:
    """The line op means: of the `of` same ones under the heading `from` the one at `at`. Another number of them: the note is not as the
    page saw it, and the row of another day would be hit."""
    code, now, found = coded(lines, begin), "", []
    for n in range(begin, len(lines)):
        if code[n]:
            continue
        if heading(lines[n]) is not None:
            now = lines[n].rstrip()
        elif now == op["from"] and lines[n].rstrip() == op["line"]:
            found.append(n)
    if len(found) != op["of"] or op["at"] >= len(found):
        raise Gone(op["line"])
    return found[op["at"]]


def below(lines: list[str], n: int) -> int:
    """The first line after a row that does not belong to it. A block of code goes whole, or its last fence would hide what comes after."""
    n += 1
    while n < len(lines) and under(lines[n]):
        n = 1 + (next((k for k in range(n + 1, len(lines)) if FENCE.match(lines[k])), n) if FENCE.match(lines[n]) else n)
    return n


def table(lines: list[str], code: list[bool], columns: str) -> int | None:
    """The last line of the table with this head."""
    def head(line: str) -> list[str]:
        return [" ".join(c.split()) for c in cells(line)]
    want = head(columns.split("\n")[0])
    for n in range(len(lines) - 1):
        if not code[n] and lines[n].strip().startswith("|") and not (n and lines[n - 1].strip().startswith("|")) and rule(lines[n + 1]) and head(lines[n]) == want:
            n += 1
            while n + 1 < len(lines) and lines[n + 1].strip().startswith("|"):
                n += 1
            return n
    return None


def setFront(text: str, key: str, value: str) -> str:
    """One line of the frontmatter; '' takes it out."""
    _, end = front(text)
    lines = text.split("\n")
    if not end:
        return f"---\n{key}: {value}\n---\n" + text if value else text
    out = [x for x in lines[1:end - 1] if x.split(":", 1)[0].strip().lower() != key]
    return "\n".join([lines[0], *out, *([f"{key}: {value}"] if value else []), *lines[end - 1:]])


def apply(text: str, op: dict) -> str:
    """op.do: "edit" (line, from, at, of: nth(); text: the new line, '' deletes it with what is indented under it), "add" (heading:
    the section's whole line, '' the rows before the first; text; columns: the head of the table it belongs to), "move"
    (from one section to another: the ones of both, with what is indented under it), "front" (key, value). Raises Gone."""
    if op["do"] == "front":
        return setFront(text, op["key"], op["value"])
    lines, (_, begin) = text.split("\n"), front(text)
    if op["do"] in ("edit", "move"):
        n = nth(lines, begin, op)
        if op["text"] and op["do"] == "edit":
            lines[n] = op["text"]
            return "\n".join(lines)
        end = n + 1 if op["line"].lstrip().startswith("|") else below(lines, n)
        more, lines = lines[n + 1:end], lines[:n] + lines[end:]
        text = "\n".join(lines)
        if op["do"] == "edit":
            return text
        op = {**op, "text": "\n".join([op["text"], *more])}
    code, columns = coded(lines, begin), op.get("columns") or ""
    heads = [n for n in range(begin, len(lines)) if not code[n] and heading(lines[n]) is not None]
    if op["heading"]:
        start = next((n for n in heads if lines[n].rstrip() == op["heading"]), None)
        if start is None:
            body = "\n".join(lines).rstrip("\n")
            return f"{body}\n\n{op['heading']}\n" + (f"{columns}\n" if columns else "") + op["text"] + "\n"
    else:
        start = next((n for n in range(begin, heads[0] if heads else len(lines)) if lines[n].startswith("# ")), begin - 1)
    end = next((n for n in heads if n > start), len(lines))
    if columns and (found := table(lines[start + 1:end], code[start + 1:end], columns)) is not None:
        found += start + 2
        return "\n".join([*lines[:found], op["text"], *lines[found:]])
    last = None
    for n in range(start + 1, end):
        follows = last is not None and last == n - 1
        if follows and (code[n - 1] or under(lines[n])) if code[n] else lines[n].strip().startswith("|") or ITEM.match(lines[n].rstrip()) or follows and under(lines[n]):
            last = n
    new = [*([""] if last is not None else []), columns, op["text"]] if columns else [op["text"]]
    if last is not None:
        return "\n".join(lines[:last + 1] + new + lines[last + 1:])
    keep = max((n for n in range(start + 1, end) if lines[n].strip()), default=start) + 1
    gap = [""] if keep > start + 1 or not op["heading"] and start >= begin else []
    rest = lines[keep:]
    return "\n".join(lines[:keep] + gap + new + (rest if not rest or not rest[0].strip() else ["", *rest]))
