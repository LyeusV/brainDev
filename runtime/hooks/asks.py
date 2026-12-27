"""Hook entry point, Notification (Claude) and PermissionRequest (Codex): the agent waits for the user (notify/hook.py). Written into
the hook files only while the notifications are on (brain feature on notify). Says nothing, decides nothing.
Run through core/hookSafe.py: a crash never breaks the agent's turn (fails open, error class to hookError.json)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # runtime folder; also under python -I
try:
    from core import hookSafe  # noqa: E402
except BaseException:  # broken or half-deployed core/: still fail open
    sys.exit(0)

hookSafe.run("asks", "notify.hook", "asksMain")
