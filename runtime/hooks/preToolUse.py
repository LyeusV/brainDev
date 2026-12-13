"""Hook entry point, PreToolUse (Claude, Write|Edit|MultiEdit): block secrets written into the brain (safety/secretScan.py).
This path never changes (linked projects point to it); the work lives in the feature folder."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # runtime folder; also under python -I
from safety import secretScan  # noqa: E402

secretScan.main()
