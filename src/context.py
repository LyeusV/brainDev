"""Print brain context for an agent session (SessionStart hook).

  python .brain/context.py

Prints memory files and today's daily note, within a character budget.
Files with `private: true` frontmatter are skipped.
"""

import sys
from datetime import datetime
from pathlib import Path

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


def build(brain: Path = BRAIN, now: datetime | None = None) -> str:
    now = now or datetime.now()
    paths = FILES + [f"daily/{now:%Y-%m-%d}.md"]
    parts = [f"# brain context ({brain})", f"Now: {now:%Y-%m-%d %H:%M}"]
    if needsOnboarding(brain):
        parts.append(ONBOARDING)
    used = sum(len(p) for p in parts)
    for rel in paths:
        file = brain / rel
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8").strip()
        if not text or isPrivate(text):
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


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(build())
