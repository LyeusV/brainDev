"""How a panel is written: one Markdown note, panels/<name>.md, that a person can write by hand.

  ---
  type: day            day, week, table, calendar or window (window.py)
  remind: 10           optional: minutes before a row with a time
  order: 1             optional: its place among the others
  ---
  # Title
  - 07:30 Get up                    rows above the first `## `: every day
  ## Mon-Fri                        a heading that begins with days: rows of these days; after the days it may have a name
  - 09:00-12:00 Work                (`## Mon: chest`). Also Pzt-Cum, Pazartesi, hafta içi, weekend, every day ...
  ## Sat Sun
  - 07:30 Sleep on                  the same time as a row of more days: this one counts
  type table: Markdown tables under such headings. type calendar: `- 2027-01-12 09:00 Exam`.

web/src/features/panel/text.ts reads and changes them the same way (both are tested with web/test/panelCases.json)."""

import re
import unicodedata

DAYS = {name: n for n, names in enumerate((
    "monday mon pazartesi pzt pts", "tuesday tue tues sali sal", "wednesday wed carsamba car crs", "thursday thu thur thurs persembe per prs",
    "friday fri cuma cum", "saturday sat cumartesi cmt cts", "sunday sun pazar paz pzr")) for name in names.split()}
MANY = {"every day": range(7), "daily": range(7), "her gun": range(7), "weekdays": range(5), "weekday": range(5), "hafta ici": range(5),
        "weekend": (5, 6), "weekends": (5, 6), "hafta sonu": (5, 6)}
WORD = re.compile(r"\s*([-–,+&/]|[^\W\d_]+)")
HEAD = re.compile(r"^#{2,6}\s+(.*?)\s*#*\s*$")
ITEM = re.compile(r"^\s{0,1}[-*+]\s+(?:\[[ xX]\]\s+)?(\S.*?)\s*$")
TIME = re.compile(r"^(\d{1,2})[:.](\d{2})(?:\s*[-–]\s*(\d{1,2})[:.](\d{2}))?(?:\s+|$)(.*)$")
DATE = re.compile(r"^(?:(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})\.(\d{1,2})\.(\d{4}))(?:\s+|$)(.*)$")
RULE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


def plain(text: str) -> str:
    text = text.replace("İ", "i").replace("I", "i").lower().replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def daysOf(heading: str) -> tuple[list[int] | None, str]:
    """(days 0 Monday .. 6, or None; the rest of the heading)."""
    found, at, span, last = set(), 0, False, None
    while m := WORD.match(heading, at):
        word, two = plain(m[1]), WORD.match(heading, m.end())
        if m[1] in "-–":
            if last is None:
                break
            span, at = True, m.end()
            continue
        if m[1] in ",+&/" or word in ("and", "ve"):
            if last is None:
                break
            after = WORD.match(heading, m.end())
            if not after or plain(after[1]) not in DAYS:
                break
            at = m.end()
            continue
        both = f"{word} {plain(two[1])}" if two else ""
        if word in DAYS:
            day = DAYS[word]
            found |= {(last + n) % 7 for n in range((day - last) % 7 + 1)} if span else {day}
            last, at = day, m.end()
        elif both in MANY or word in MANY:
            found |= set(MANY[both] if both in MANY else MANY[word])
            last, at = max(found), (two if both in MANY else m).end()
        else:
            break
        span = False
    if not found:
        return None, heading.strip()
    return sorted(found), re.sub(r"^[\s:·|(–-]+|\)\s*$", "", heading[at:]).strip()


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
    return f"{int(h):02d}:{m}" if int(h) < 24 and int(m) < 60 else None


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
        if 1 <= mo <= 12 and 1 <= d <= 31:
            out.update(date=f"{y:04d}-{mo:02d}-{d:02d}", text=m[7])
    if (m := TIME.match(out["text"])) and (at := clock(m[1], m[2])):
        out.update(time=at, end=(clock(m[3], m[4]) or "") if m[3] else "", text=m[5])
    return out


def parse(text: str) -> dict:
    """{type, title, remind, order, sections: [{heading, title, days, rows, columns}]}; rows of a table: {line, key, cells}."""
    head, at = front(text)
    lines, title, fence = text.split("\n"), "", False
    sections = [{"heading": "", "title": "", "days": None, "rows": [], "columns": []}]
    for n in range(at, len(lines)):
        line, now = lines[n], sections[-1]
        if FENCE.match(line):
            fence = not fence
        if fence or FENCE.match(line):
            continue
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif m := HEAD.match(line):
            days, name = daysOf(m[1])
            sections.append({"heading": line.strip(), "title": name, "days": days, "rows": [], "columns": []})
        elif line.strip().startswith("|") and not RULE.match(line):
            if n + 1 < len(lines) and RULE.match(lines[n + 1]) and "|" in lines[n + 1]:
                now["columns"] = cells(line)
            else:
                all_ = cells(line)
                now["rows"].append({"line": line.rstrip(), "key": next((c for c in all_ if c), ""), "cells": all_})
        elif m := ITEM.match(line):
            now["rows"].append(row(line.rstrip(), m[1]))
        elif line.strip() and line[:1] in " \t" and now["rows"] and "more" in now["rows"][-1]:
            now["rows"][-1]["more"].append(line.strip())
    remind = head.get("remind", "")
    order = head.get("order", "")
    return {"type": head.get("type", "").lower(), "title": title, "remind": int(remind) if remind.isdecimal() and int(remind) <= 1440 else None,
            "order": int(order) if order.isdecimal() else 999, "sections": sections}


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


def nth(lines: list[str], line: str, at: int) -> int:
    found = [n for n, x in enumerate(lines) if x.rstrip() == line]
    if at >= len(found):
        raise Gone(line)
    return found[at]


def coded(lines: list[str]) -> list[bool]:
    """Which lines are in a block of code."""
    out, inside = [], False
    for line in lines:
        mark = bool(FENCE.match(line))
        out.append(inside or mark)
        inside ^= mark
    return out


def setFront(text: str, key: str, value: str) -> str:
    """One line of the frontmatter; '' takes it out."""
    _, end = front(text)
    lines = text.split("\n")
    if not end:
        return f"---\n{key}: {value}\n---\n" + text if value else text
    out = [x for x in lines[1:end - 1] if x.split(":", 1)[0].strip().lower() != key]
    return "\n".join([lines[0], *out, *([f"{key}: {value}"] if value else []), *lines[end - 1:]])


def apply(text: str, op: dict) -> str:
    """op.do: "edit" (line, at: which of the same lines, text: the new line, '' deletes it with what is indented under it), "add" (heading:
    the section's whole line, '' the rows before the first; text; columns: the table's head line when the section has no table), "move"
    (line, at and the ones of "add": from one section to another, with what is indented under it), "front" (key, value). Raises Gone."""
    if op["do"] == "front":
        return setFront(text, op["key"], op["value"])
    lines = text.split("\n")
    if op["do"] in ("edit", "move"):
        n = nth(lines, op["line"], op.get("at", 0))
        if op["text"] and op["do"] == "edit":
            lines[n] = op["text"]
            return "\n".join(lines)
        end = n + 1
        while end < len(lines) and lines[end].strip() and lines[end][:1] in " \t" and not op["line"].lstrip().startswith("|"):
            end += 1
        under, lines = lines[n + 1:end], lines[:n] + lines[end:]
        text = "\n".join(lines)
        if op["do"] == "edit":
            return text
        op = {**op, "text": "\n".join([op["text"], *under])}
    _, begin = front(text)
    code = coded(lines)
    heads = [n for n in range(begin, len(lines)) if not code[n] and HEAD.match(lines[n])]
    if op["heading"]:
        start = next((n for n in heads if lines[n].strip() == op["heading"]), None)
        if start is None:
            body = "\n".join(lines).rstrip("\n")
            return f"{body}\n\n{op['heading']}\n" + (f"{op['columns']}\n" if op.get("columns") else "") + op["text"] + "\n"
    else:
        start = next((n for n in range(begin, len(lines)) if lines[n].startswith("# ")), begin - 1)
    end = next((n for n in heads if n > start), len(lines))
    last = None
    for n in range(start + 1, end):
        if code[n]:
            continue
        if lines[n].strip().startswith("|") or ITEM.match(lines[n]) or last is not None and last == n - 1 and lines[n][:1] in " \t" and lines[n].strip():
            last = n
    new = ([*op["columns"].split("\n")] if op.get("columns") and not any(x.strip().startswith("|") for x in lines[start + 1:end]) else []) + [op["text"]]
    if last is not None:
        return "\n".join(lines[:last + 1] + new + lines[last + 1:])
    keep = max((n for n in range(start + 1, end) if lines[n].strip()), default=start) + 1
    gap = [""] if keep > start + 1 or not op["heading"] and start >= begin else []
    rest = lines[keep:]
    return "\n".join(lines[:keep] + gap + new + (rest if not rest or not rest[0].strip() else ["", *rest]))
