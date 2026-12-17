"""Linux: systemd user timer for repeating jobs (needs `loginctl enable-linger` to run without a login)."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

PYTHON = "python3"


def alive(pid: int) -> bool:
    """The process still runs (a dead server's record must not look busy, web/control.py)."""
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError, ValueError):
        return True
    return True


def unitDir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "systemd" / "user"


def detach(args: list[str]) -> None:
    subprocess.Popen([sys.executable, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)


def systemctl(*args: str) -> subprocess.CompletedProcess:
    if not shutil.which("systemctl"):
        raise OSError("systemctl not found (no systemd): run `brain sync tick` from cron instead")
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def schedule(name: str, args: list[str], minutes: int, workDir: Path) -> None:
    d = unitDir()
    d.mkdir(parents=True, exist_ok=True)
    command = " ".join(f'"{a}"' for a in [sys.executable, *args])
    (d / f"{name}.service").write_text(
        f"[Unit]\nDescription=brain sync tick (brain sync schedule off removes it)\n\n"
        f"[Service]\nType=oneshot\nExecStart={command}\nTimeoutStartSec=600\n", encoding="utf-8")
    (d / f"{name}.timer").write_text(
        f"[Unit]\nDescription=brain sync tick every {minutes} min\n\n"
        f"[Timer]\nOnBootSec=1min\nOnUnitActiveSec={minutes}min\nPersistent=true\n\n"
        f"[Install]\nWantedBy=timers.target\n", encoding="utf-8")
    systemctl("daemon-reload")
    out = systemctl("enable", "--now", f"{name}.timer")
    if out.returncode != 0:
        raise OSError(out.stderr.strip())


def unschedule(name: str) -> bool:
    d = unitDir()
    found = (d / f"{name}.timer").exists()
    if found:
        try:
            systemctl("disable", "--now", f"{name}.timer")
        except OSError:
            pass
    for suffix in (".timer", ".service"):
        (d / f"{name}{suffix}").unlink(missing_ok=True)
    if found:
        try:
            systemctl("daemon-reload")
        except OSError:
            pass
    return found


def scheduled(name: str) -> bool:
    return (unitDir() / f"{name}.timer").exists()


def writesOutside(name: str) -> list[str]:
    return [str(unitDir() / f"{name}.timer"), str(unitDir() / f"{name}.service")]
