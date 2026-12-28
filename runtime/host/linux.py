"""Linux: the sync service as a systemd user service with a safety timer (needs `loginctl enable-linger` to run
without a login).

Timer lesson (2026-12-21): a timer with only OnBootSec + OnUnitActiveSec never fires again after it is restarted
(both already lie in the past), which stopped a server's sync for 3 days. Use OnCalendar (wall clock) + Persistent.
"""

import getpass
import os
import shutil
import subprocess
import sys
from pathlib import Path

PYTHON = "python3"
MANAGED = True   # systemd keeps the service alive (Restart=on-failure, exit 75 = new code)
SERVICE_REV = 2  # the form of the unit files; a service that finds another rev writes them again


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


def unitEscape(text: str) -> str:
    """systemd expands % and $ in ExecStart and Environment."""
    return text.replace("%", "%%").replace("$", "$$")


ABOUT = "brain sync service (brain sync service off removes it)"


def unitTexts(name: str, runArgs: list[str], hours: int, about: str = ABOUT) -> dict[str, str]:
    """The service: restarted on a crash or new code (exit 75), not after a normal leave (sync off, manual);
    SIGTERM lets the running turn finish (KillMode=mixed: git children are not killed first).
    PATH of the installing shell, so git and rclone in ~/.local/bin are found."""
    command = " ".join(f'"{unitEscape(a)}"' for a in [sys.executable, *runArgs])
    path = unitEscape(os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"))
    return {
        f"{name}.service": (f"# brain rev {SERVICE_REV}\n[Unit]\nDescription={about}\n"
                            f"Wants=network-online.target\nAfter=network-online.target\n\n"
                            f"[Service]\nExecStart={command}\nEnvironment=\"PATH={path}\"\nRestart=on-failure\n"
                            f"RestartSec=10\nKillMode=mixed\nTimeoutStopSec=120\n\n"
                            f"[Install]\nWantedBy=default.target\n"),
        f"{name}.timer": (f"# brain rev {SERVICE_REV}\n[Unit]\nDescription=safety check every {hours} h: {about}\n\n"
                          f"[Timer]\nOnCalendar=*-*-* 00/{hours}:00:00\nPersistent=true\nUnit={name}.service\n\n"
                          f"[Install]\nWantedBy=timers.target\n"),
    }


def installService(name: str, runArgs: list[str], ensureArgs: list[str], hours: int, workDir: Path, about: str = ABOUT) -> None:
    """Write (or rewrite) the service and its safety timer, enable both and start them."""
    d = unitDir()
    d.mkdir(parents=True, exist_ok=True)
    for file, text in unitTexts(name, runArgs, hours, about).items():
        (d / file).write_text(text, encoding="utf-8")
    systemctl("daemon-reload")
    for unit in (f"{name}.service", f"{name}.timer"):
        out = systemctl("enable", "--now", unit)
        if out.returncode != 0:
            raise OSError(out.stderr.strip())
    systemctl("restart", f"{name}.timer")  # an old timer (before rev 2) is replaced by the new one at once


def removeService(name: str) -> bool:
    d = unitDir()
    found = any((d / f"{name}{s}").exists() for s in (".timer", ".service"))
    if found:
        for unit in (f"{name}.timer", f"{name}.service"):
            try:
                systemctl("disable", "--now", unit)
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


def serviceInstalled(name: str) -> bool:
    return (unitDir() / f"{name}.service").exists() and (unitDir() / f"{name}.timer").exists()


def startService(name: str, runArgs: list[str]) -> None:
    if not (unitDir() / f"{name}.service").exists():  # no systemd units: a plain background process
        detach(runArgs)
        return
    out = systemctl("start", f"{name}.service")  # nothing happens when it already runs
    if out.returncode != 0:
        raise OSError(f"systemctl start {name}.service: {out.stderr.strip()}")


def restartService(name: str) -> None:
    out = systemctl("restart", f"{name}.service")
    if out.returncode != 0:
        raise OSError(out.stderr.strip())


def serviceNote() -> str:
    """A warning when systemd stops user services at logout."""
    try:
        out = subprocess.run(["loginctl", "show-user", getpass.getuser(), "-p", "Linger"],
                             capture_output=True, text=True)
    except OSError:
        return ""
    return "linger is off, the service stops at logout: sudo loginctl enable-linger $USER" \
        if out.stdout.strip() == "Linger=no" else ""


def writesOutside(name: str) -> list[str]:
    return [str(unitDir() / f"{name}.service"), str(unitDir() / f"{name}.timer")]
