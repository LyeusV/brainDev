"""Hook entry point, Stop: remind once per session to write a session card (memory/cardReminder.py).
This path never changes (linked projects point to it); the work lives in the feature folder."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # runtime folder; also under python -I
from memory import cardReminder  # noqa: E402

cardReminder.main()
