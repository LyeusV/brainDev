"""UserPromptSubmit (Claude, Codex): the correction flag (memory/corrections.py, prints nothing), then recall
(context/recall.py: up to 3 fitting notes, a few lines; nothing when none fits or recall is off).
Claude and Codex both add plain stdout of this hook to the model's context."""

import argparse
import json
import sys

from memory import corrections


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", default="claude", choices=["claude", "codex", "antigravity"])
    agent = parser.parse_args().agent
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        data = None
    if not isinstance(data, dict):
        return
    corrections.record(agent, data)
    from context import recall  # after the flag: a recall failure never loses it
    text = recall.answer(agent, data)
    if text:
        sys.stdout.flush()
        sys.stdout.buffer.write((text + "\n").encode("utf-8"))  # bytes: no CRLF on Windows
        sys.stdout.buffer.flush()
