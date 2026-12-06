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
