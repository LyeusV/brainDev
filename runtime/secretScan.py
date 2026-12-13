"""Legacy hook path, kept so old linked folders keep working (doctor still reports it as stale).
Runs hooks/preToolUse.py with the same stdin, stdout and exit code."""
# legacy hook path, kept so old linked folders keep working
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parent / "hooks" / "preToolUse.py"), run_name="__main__")
