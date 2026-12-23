"""`brain task add|list|done|move|show` (tasks/tasks.py)."""

import json
import sys
from pathlib import Path

from tasks import tasks

MARK = {"late": " LATE", "today": " today"}


def run(brain: Path, action: str, values: list[str], opts: dict) -> int:
    try:
        if action == "add":
            rel = tasks.add(brain, " ".join(values), opts.get("project") or "", opts.get("due") or "",
                            opts.get("doneWhen") or "", opts.get("status") or "inbox", opts.get("owner") or "")
            print(f"saved: {rel}")
            return 0
        if action == "list":
            found = tasks.all(brain)
            if not opts.get("everything") and not opts.get("status"):
                found = [t for t in found if t["status"] in tasks.OPEN]
            if opts.get("status"):
                found = [t for t in found if t["status"] == opts["status"]]
            if opts.get("project"):
                found = [t for t in found if tasks.ofProject(t, opts["project"])]
            if opts.get("asJson"):
                print(json.dumps(found, ensure_ascii=False))
                return 0
            if not found:
                print("no open tasks" if not opts.get("everything") and not opts.get("status") else "no tasks")
                return 0
            current = None
            for t in found:
                if t["status"] != current:
                    current = t["status"]
                    print(f"{current}:")
                extra = (f" due {t['due']}" if t["due"] else "") + MARK.get(tasks.due(t), "")
                extra += f" [{t['project']}]" if t["project"] else ""
                print(f"  {Path(t['path']).stem}: {t['title']}{extra}")
            return 0
        if not values:
            print("error: give the task (name, path or part of the title)", file=sys.stderr)
            return 1
        name = " ".join(values)  # a title may come without quotes
        if action == "show":
            t = tasks.find(brain, name)
            print(json.dumps(t, ensure_ascii=False, indent=1))
            return 0
        if action == "done":
            t = tasks.done(brain, name, opts.get("proof") or "")
        elif action == "move":
            if len(values) < 2:
                print(f"error: give the new status: {', '.join(tasks.STATUSES)}", file=sys.stderr)
                return 1
            t = tasks.move(brain, " ".join(values[:-1]), values[-1], proof=opts.get("proof") or "")
        else:
            print(f"error: unknown action {action}", file=sys.stderr)
            return 1
        print(f"saved: {t['path']} ({t['status']})")
        return 0
    except tasks.TaskError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
