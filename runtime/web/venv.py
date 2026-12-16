"""The web view's Python packages (requirements.txt) in their own venv in the disposable data folder (K6):
<data>/web/venv. Made on the first `brain web` (needs the internet once), renewed when requirements.txt changes.
Nothing is installed globally. BRAIN_WEB_PYTHON names a Python that has the packages already (the container)."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

from core import paths

REQUIREMENTS = Path(__file__).resolve().parent / "requirements.txt"
VENV = paths.DATA_DIR / "web" / "venv"
MARK = "brainRequirements.sha"


class VenvError(Exception):
    pass


def python(venv: Path = VENV) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def wanted() -> str:
    return hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()[:16]


def ready(venv: Path = VENV) -> bool:
    try:
        return python(venv).is_file() and (venv / MARK).read_text(encoding="utf-8").strip() == wanted()
    except OSError:
        return False


def ensure(venv: Path = VENV) -> str:
    if os.environ.get("BRAIN_WEB_PYTHON"):
        return os.environ["BRAIN_WEB_PYTHON"]
    if ready(venv):
        return str(python(venv))
    print(f"brain web: installing its packages once into {venv} (FastAPI, uvicorn, PyJWT) ...")
    if not python(venv).is_file():
        out = subprocess.run([sys.executable, "-m", "venv", str(venv)], capture_output=True, text=True)
        if out.returncode != 0:
            raise VenvError("could not make the venv: " + (out.stderr.strip().splitlines() or ["?"])[-1]
                            + (" (Ubuntu: sudo apt install python3-venv)" if os.name != "nt" else ""))
    out = subprocess.run([str(python(venv)), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                          "-r", str(REQUIREMENTS)], capture_output=True, text=True)
    if out.returncode != 0:
        raise VenvError("pip install failed (internet?): " + (out.stderr.strip().splitlines() or ["?"])[-1])
    (venv / MARK).write_text(wanted() + "\n", encoding="utf-8")
    return str(python(venv))
