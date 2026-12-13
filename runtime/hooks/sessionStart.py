"""Hook entry point, SessionStart: print the brain context for the session (context/build.py).
This path never changes (linked projects point to it); the work lives in the feature folder."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # runtime folder; also under python -I
from context import build  # noqa: E402

build.main()
