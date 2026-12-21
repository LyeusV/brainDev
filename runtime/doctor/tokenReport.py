"""brain doctor --tokenReport: the tokens brain itself adds to agent sessions, feature by feature.

Only on request; nothing of this runs at session start.
1. Static estimate (always): what a Claude session started in the brain loads (session start context per section,
   as build() really prints it, AGENTS.md managed part and user block, CLAUDE.md, the brain-* skill list: name and
   description as the client lists them), what loads only sometimes (Stop reminder, PreToolUse block message), what
   loads only on use (skill bodies), and each linked folder's session start.
   Tokens are an ESTIMATE: characters / CHARS_PER_TOKEN (about right for English; Turkish and code need more tokens).
2. Real use (when Claude session logs exist): <claude dir>/projects/<slug of the brain or a linked folder>/*.jsonl,
   changed in the last `days` days, and only logs whose `cwd` field is the brain or a linked folder (slugs of other
   folders can be the same: `C:\a b` and `C:\a-b`). Numbers only, never note text: per session the API calls and their usage fields
   (input, cache write, cache read, output tokens; one count per message id), the first call's whole input, how much
   of it brain put there before that call (hook output, brain AGENTS.md/CLAUDE.md, brain skill list lines; chars
   estimated as tokens; a resume, /clear or compact later in the session is not added),
   Stop reminders, and Claude's own cost figure when the log has one. Read-only. Lines it cannot read or does not
   know are skipped and counted. <claude dir>: CLAUDE_CONFIG_DIR if set, else ~/.claude.
"""

import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from clients.link import LINKS_FILE, linksOf
from context import build as context
from context import recall
from install import userBlock
from memory import cardReminder, cards
from safety import secretScan

CHARS_PER_TOKEN = 4  # estimate only: English text ~4 characters per token; Turkish and code are denser
LARGEST = 3          # every-session items flagged "largest"
DAYS = 30            # real use: session logs changed in this many days
SKILLS = Path(".claude") / "skills"
SKILL_PREFIX = "brain-"
LOADS = {"start": "every session", "sometimes": "sometimes", "onUse": "on use", "linked": "linked start"}


def tokens(chars: int) -> int:
    return -(-chars // CHARS_PER_TOKEN)


def item(loads: str, name: str, chars: int, trimmed: bool = False) -> dict:
    return {"loads": loads, "item": name, "chars": chars, "tokens": tokens(chars), "trimmed": trimmed}


def readText(path: Path) -> str:
    return path.read_bytes().decode("utf-8-sig", errors="replace") if path.is_file() else ""


def description(skill: Path) -> str:
    """`description:` of a SKILL.md frontmatter (one line, as skills are written here)."""
    m = re.search(r"^description:\s*(.*)$", readText(skill).split("\n---", 1)[0], re.M)
    return m.group(1).strip() if m else ""


def links(brain: Path, linksFile: Path) -> dict[str, str]:
    """Linked folders of this brain: {path: project name}; a broken or wrong-shaped links.json counts as empty."""
    return {p: (i["name"] if isinstance(i.get("name"), str) and i["name"] else Path(p).name)
            for p, i in linksOf(brain, linksFile).items()}


def static(brain: Path, now: datetime | None = None, linksFile: Path = LINKS_FILE) -> dict:
    now = now or datetime.now()
    sizes: dict = {}
    text = context.build(brain, now, session=cards.UNKNOWN_SESSION, report=sizes)
    cut = set(context.truncated(text))
    items = [item("start", "context: " + ("header (time, notices)" if rel == "(header)" else rel), n, rel in cut)
             for rel, n in sizes.items() if n > 1]  # 1: an empty section (its newline only)
    clients = {"claude": len(context.output(text, "claude"))}
    for agent in ("codex", "antigravity"):
        clients[agent] = len(context.output(context.build(brain, now, session=cards.UNKNOWN_SESSION, agent=agent), agent))
    agentsText = readText(brain / userBlock.FILE)
    span = userBlock.find(agentsText)
    user = span[1] - span[0] if span else 0
    items += [item("start", "AGENTS.md managed part", len(agentsText) - user),
              item("start", "AGENTS.md user block", user), item("start", "CLAUDE.md", len(readText(brain / "CLAUDE.md")))]
    for skill in sorted((brain / SKILLS).glob(f"{SKILL_PREFIX}*/SKILL.md")):
        name = skill.parent.name
        items.append(item("start", f"skill list: {name}", len(f"- {name}: {description(skill)}\n")))
        body = len(readText(skill)) + len(readText(brain / "skillsLocal" / f"{name}.md"))
        items.append(item("onUse", f"skill body: {name}", body))
    items.append(item("sometimes", "Stop reminder (at most once per session, no card)",
                      len(json.dumps({"decision": "block", "reason": cardReminder.reason(
                          "abcd1234", brain / cards.DIR / "session-2026-01-01-0000-claude-abcd1234.md")}))))
    items.append(item("sometimes", "recall: fitting notes for a message (at most, when one fits; brain recall off)",
                      recall.BUDGET + 80))
    items.append(item("sometimes", "PreToolUse block (secret in a write)", len(secretScan.blockMessage(["GitHub token"]))))
    for path, name in sorted(links(brain, linksFile).items()):
        linked = context.build(brain, now, project=name, session=cards.UNKNOWN_SESSION)
        items.append(item("linked", f"linked {name}: session start context", len(linked), bool(context.truncated(linked))))
    start = sorted((i for i in items if i["loads"] == "start"), key=lambda i: -i["chars"])
    for i in start[:LARGEST]:
        i["largest"] = True
    total = sum(i["chars"] for i in start)
    features: dict[str, int] = {}
    for i in start:
        name = i["item"].split(":")[0].replace(" managed part", "").replace(" user block", "")
        features[name] = features.get(name, 0) + i["chars"]
    return {"items": items, "clients": clients, "sessionStart": {"chars": total, "tokens": tokens(total)},
            "features": dict(sorted(features.items(), key=lambda x: -x[1])),
            "contextBudget": context.TOTAL_BUDGET}


# ---- real use: Claude session logs ----

def claudeDir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def slug(folder: Path) -> str:
    """Claude Code's project folder name: every character but a letter or digit becomes `-`."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(folder))


def textLen(value) -> int:
    """Characters of a hook output field (a string, or strings inside lists and objects)."""
    if isinstance(value, str):
        return len(value)
    if isinstance(value, list):
        return sum(textLen(v) for v in value)
    if isinstance(value, dict):
        return sum(textLen(v) for v in value.values())
    return 0


def number(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def normPath(value) -> str:
    return os.path.normcase(os.path.normpath(value)) if isinstance(value, str) and value else ""


def readSession(path: Path, brain: Path, folders: set[str] | None = None) -> dict | None:
    """Numbers of one session log; never any text. folders (normPath): None if the log's first `cwd` is not one
    of them, or it has none. brainChars: only what came before the first API call."""
    usage: dict[str, dict] = {}  # message id: usage (a message is logged once per content block)
    out = {"session": path.stem[:8], "date": "", "skipped": 0, "brainChars": 0, "reminders": 0, "cost": None}
    skillSeen, called, cwdSeen = False, False, False
    root = str(brain).lower().replace("/", "\\").rstrip("\\") + "\\"
    with path.open(encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f):
            try:
                e = json.loads(line)
            except (ValueError, RecursionError):
                out["skipped"] += 1
                continue
            if not isinstance(e, dict):
                out["skipped"] += 1
                continue
            if folders is not None and not cwdSeen and isinstance(e.get("cwd"), str):
                if normPath(e["cwd"]) not in folders:
                    return None
                cwdSeen = True
            if not out["date"] and isinstance(e.get("timestamp"), str) and re.match(r"\d{4}-\d{2}-\d{2}", e["timestamp"]):
                out["date"] = e["timestamp"][:10]
            a = e.get("attachment")
            if isinstance(a, dict):
                kind = str(a.get("type", ""))
                if kind.startswith("hook") and a.get("hookEvent") == "Stop" and cardReminder.MARK in json.dumps(a):
                    out["reminders"] += 1
                elif called:
                    pass  # after the first call: a resume, /clear or compact runs SessionStart again
                elif kind.startswith("hook") and a.get("hookEvent") == "SessionStart" and ".brain" in str(a.get("command", "")):
                    out["brainChars"] += textLen(a.get("content"))
                elif kind == "instructions" and isinstance(a.get("files"), list):
                    out["brainChars"] += sum(textLen(x.get("content")) for x in a["files"] if isinstance(x, dict)
                                             and str(x.get("path", "")).lower().replace("/", "\\").startswith(root))
                elif kind == "skill_listing" and not skillSeen and isinstance(a.get("content"), str):
                    skillSeen = True
                    out["brainChars"] += sum(len(l) + 1 for l in a["content"].splitlines() if l.startswith(f"- {SKILL_PREFIX}"))
            elif e.get("type") == "cost-state" and isinstance(e.get("totalCostUSD"), (int, float)):
                out["cost"] = e["totalCostUSD"]
            m = e.get("message")
            if e.get("type") == "assistant" and isinstance(m, dict) and isinstance(m.get("usage"), dict):
                usage[str(m.get("id") or f"line{n}")] = m["usage"]
                called = True
    calls = list(usage.values())
    keys = {"input": "input_tokens", "cacheWrite": "cache_creation_input_tokens", "cacheRead": "cache_read_input_tokens",
            "output": "output_tokens"}
    if folders is not None and not cwdSeen:
        return None
    for k, field in keys.items():
        out[k] = sum(number(u.get(field)) for u in calls)
    out["calls"] = len(calls)
    first = calls[0] if calls else {}
    out["firstInput"] = sum(number(first.get(keys[k])) for k in ("input", "cacheWrite", "cacheRead"))
    out["brainTokens"] = tokens(out["brainChars"])
    return out


def real(brain: Path, days: int = DAYS, today: date | None = None, linksFile: Path = LINKS_FILE) -> dict:
    root = claudeDir() / "projects"
    linked = links(brain, linksFile)
    folders = {slug(brain).lower()} | {slug(Path(p)).lower() for p in linked}
    cwds = {normPath(str(brain))} | {normPath(p) for p in linked}
    since = datetime.combine((today or date.today()) - timedelta(days=days), datetime.min.time()).timestamp()
    sessions, skipped, found = [], 0, []
    try:
        dirs = [d for d in root.iterdir() if d.is_dir() and d.name.lower() in folders]
    except OSError:
        dirs = []
    for d in sorted(dirs):
        found.append(d.name)
        for f in sorted(d.glob("*.jsonl")):
            try:
                if f.stat().st_mtime < since:
                    continue
                s = readSession(f, brain, cwds)
            except OSError:
                skipped += 1
                continue
            if s is None:
                continue  # a log of another folder with the same slug
            skipped += s.pop("skipped")
            if s["calls"]:
                sessions.append(s)
    sessions.sort(key=lambda s: (s["date"], s["session"]))
    avg = {}
    if sessions:
        for k in ("calls", "input", "cacheWrite", "cacheRead", "output", "firstInput", "brainTokens", "reminders"):
            avg[k] = round(sum(s[k] for s in sessions) / len(sessions))
        costs = [s["cost"] for s in sessions if s["cost"] is not None]
        avg["cost"] = round(sum(costs) / len(costs), 4) if costs else None
    return {"logDir": str(root), "folders": found, "days": days, "sessions": sessions, "average": avg,
            "skippedLines": skipped}


# ---- output ----

def share(s: dict) -> str:
    return f"{100 * s['brainTokens'] // s['firstInput']}%" if s["firstInput"] else "-"


def table(items: list[dict]) -> list[str]:
    return [f"{i['chars']:>7} {i['tokens']:>7}  {i['item']}" + (" [trimmed]" if i["trimmed"] else "")
            + ("  <- largest" if i.get("largest") else "") for i in sorted(items, key=lambda i: -i["chars"])]


def text(report: dict) -> list[str]:
    st, rl = report["static"], report["real"]
    c = st["clients"]
    out = [f"token report: {report['brain']}",
           f"tokens are estimates (chars / {CHARS_PER_TOKEN}; Turkish and code need more). Nothing here runs at session start.",
           f"Session start, Claude in the brain: ~{st['sessionStart']['tokens']} tokens ({st['sessionStart']['chars']} chars)",
           f"  hook output: claude {c['claude']}, codex {c['codex']}, antigravity {c['antigravity']} chars "
           f"(context budget {st['contextBudget']})",
           "  by feature: " + ", ".join(f"{k} ~{tokens(v)}" for k, v in st["features"].items()), "  chars  tokens  item"]
    groups = [("start", None), ("sometimes", "Sometimes:"), ("onUse", "On use only (skill bodies):"),
              ("linked", "Linked folders (their own session start):")]
    for loads, title in groups:
        rows = [i for i in st["items"] if i["loads"] == loads]
        if rows:
            out += ([title] if title else []) + table(rows)
    out.append("")
    if not rl["sessions"]:
        out.append(f"Real use: no Claude session logs of the last {rl['days']} days for this brain (looked in {rl['logDir']})")
    else:
        out += [f"Real use: {len(rl['sessions'])} Claude sessions, last {rl['days']} days (numbers only; brain = what brain "
                "put into the first call, estimated)",
                "date        session   calls    input  cacheWrite  cacheRead  output  firstInput  brain       cost"]
        for s in rl["sessions"] + [{**rl["average"], "date": "average", "session": "", "firstInput": rl["average"]["firstInput"]}]:
            cost = f"${s['cost']:.2f}" if s.get("cost") is not None else "-"
            out.append(f"{s['date']:<11} {s['session']:<8} {s['calls']:>6} {s['input']:>8} {s['cacheWrite']:>11} "
                       f"{s['cacheRead']:>10} {s['output']:>7} {s['firstInput']:>11}  {s['brainTokens']:>6} {share(s):>4}  {cost}")
    if rl["skippedLines"]:
        out.append(f"skipped {rl['skippedLines']} log lines it could not read (format changed?)")
    return out


def run(brain: Path, days: int = DAYS, asJson: bool = False, linksFile: Path = LINKS_FILE) -> int:
    report = {"brain": str(brain), "charsPerToken": CHARS_PER_TOKEN, "static": static(brain, linksFile=linksFile),
              "real": real(brain, days, linksFile=linksFile)}
    print(json.dumps(report, indent=1, ensure_ascii=False) if asJson else "\n".join(text(report)))
    return 0
