"""Hook entry point, PreToolUse (Claude, Write|Edit|MultiEdit): block secrets written into the brain (safety/secretScan.py).
This path never changes (linked projects point to it); the work lives in the feature folder.
Run through core/hookSafe.py: a crash never breaks the agent's turn (fails open, error class to hookError.json)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # runtime folder; also under python -I
from core import hookSafe  # noqa: E402

hookSafe.run("preToolUse", "safety.secretScan", block=True)
