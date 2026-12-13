"""Legacy hook path, kept so old linked folders keep working (doctor still reports it as stale).
Run as a script it runs hooks/sessionStart.py (same stdin, stdout, exit code).
This file has the same name as the context/ package, so imports would find it first: __path__ makes it
act as that package (from context import build still works)."""
# legacy hook path, kept so old linked folders keep working
import runpy
from pathlib import Path

__path__ = [str(Path(__file__).resolve().parent / "context")]

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parent / "hooks" / "sessionStart.py"), run_name="__main__")
