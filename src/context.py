"""Print brain context for an agent session (SessionStart hook).

  python .brain/context.py                    (in the brain)
  python <brain>/.brain/context.py --project N  (in a linked project folder, see link.py)
  --agent claude|codex|antigravity  output format; codex/antigravity also record the session start
                                     for cardReminder (hook JSON on stdin)

Prints memory files, project notes (linked mode) and today's daily note, within a character budget.
Files with `private: true` frontmatter or in a private/ folder are skipped. Once a day it adds one line if a new brain version
exists (update.notice; off with `brain update --notice off`).
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import cardReminder
import cards
import update

BRAIN = Path(__file__).resolve().parent.parent
FILES = ["memory/profile.md", "memory/rules.md", "memory/threads.md", "memory/lastSession.md"]
FILE_BUDGET = 2500   # max characters per file
TOTAL_BUDGET = 8000  # max characters overall
ONBOARD_MIN_FACTS = 3  # fewer "- " lines in profile.md: add onboarding instruction
ONBOARDING = """
## Onboarding
memory/profile.md is nearly empty. In your first reply, get to know the user: ask 2-3 short
questions at a time (how to address them, work or school, current projects and goals, tools,
how they want you to work). Save answers to memory/profile.md as you go. Stop when they want."""


LINKED = """
## Linked project: {name}
You are in a project folder linked to the brain at {brain}. Save there on your own, like in the brain:
user facts and corrections to memory/, project notes, decisions and todos to projects/{name}/
(create README.md from templates/project.md if missing). Before your first write there, read {brain}/AGENTS.md.
Brain skills (check memory, import memory, process inbox, daily/weekly review, recap, doctor): when asked, read and follow
{brain}/.claude/skills/brain-<name>/SKILL.md."""


def needsOnboarding(brain: Path) -> bool:
    profile = brain / "memory" / "profile.md"
    if not profile.is_file():
        return True
    lines = profile.read_text(encoding="utf-8").splitlines()
    return sum(1 for line in lines if line.lstrip().startswith("- ")) < ONBOARD_MIN_FACTS


def isPrivate(text: str) -> bool:
    if not text.startswith("---"):
        return False
    end = text.find("\n---", 3)
    head = text[3:end] if end != -1 else ""
    return any(line.strip().lower() == "private: true" for line in head.splitlines())


def build(brain: Path = BRAIN, now: datetime | None = None, project: str | None = None,
          checkUpdate: bool = False) -> str:
    now = now or datetime.now()
    paths = list(FILES)
    parts = [f"# brain context ({brain})", f"Now: {now:%Y-%m-%d %H:%M}"]
    if project:
        parts.append(LINKED.format(name=project, brain=brain.as_posix()))
        paths[2:2] = [f"projects/{project}/rules.md", f"projects/{project}/README.md"]
    paths.append(f"daily/{now:%Y-%m-%d}.md")
    if needsOnboarding(brain):
        parts.append(ONBOARDING)
    if checkUpdate and (line := update.notice(brain, now)):
        parts.append(line)
    used = sum(len(p) for p in parts)
    for rel in paths:
        file = brain / rel
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8").strip()
        if not text or isPrivate(text) or "private" in Path(rel).parts:
            continue
        if len(text) > FILE_BUDGET:
            text = text[:FILE_BUDGET] + f"\n[truncated, read {rel} for more]"
        block = f"\n## {rel}\n{text}"
        if used + len(block) > TOTAL_BUDGET:
            parts.append(f"\n[budget reached, skipped {rel}]")
            continue
        parts.append(block)
        used += len(block)
    return "\n".join(parts) + "\n"


def output(text: str, agent: str) -> str:
    """Claude and Codex take plain stdout; Antigravity needs injectSteps JSON."""
    if agent == "antigravity":
        return json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": text}}]}, ensure_ascii=False)
    return text


def readHookInput() -> dict:
    if sys.stdin is None or sys.stdin.isatty():
        return {}
    try:
        return json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return {}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", help="linked project name")
    parser.add_argument("--agent", default="claude", choices=["claude", "codex", "antigravity"])
    args = parser.parse_args()
    if args.agent != "claude":
        cardReminder.markStart(args.agent, readHookInput())
    try:
        cards.archive(BRAIN)  # cards past the newest 5 move to daily/
    except (OSError, ValueError, AttributeError):
        pass  # never break session start
    sys.stdout.write(output(build(project=args.project, checkUpdate=True), args.agent))
