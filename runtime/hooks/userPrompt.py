"""Hook entry point, UserPromptSubmit (Claude, Codex): flag a likely user correction, no text kept (memory/corrections.py),
then recall: up to 3 notes that fit the prompt (context/recall.py).
This path never changes (linked projects point to it); the work lives in the feature folder.
Run through core/hookSafe.py: a crash never breaks the agent's turn (fails open, error class to hookError.json)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # runtime folder; also under python -I
try:
    from core import hookSafe  # noqa: E402
except BaseException:  # broken or half-deployed core/: still fail open (Antigravity expects JSON)
    sys.stdout.write("{}" if "antigravity" in sys.argv else "")
    sys.exit(0)

hookSafe.run("userPrompt", "context.prompt")
