"""brain hotkey on|off|status|run: the capture key (default Ctrl+Alt+B, Windows).

on: writes a Startup shortcut that starts the listener (listener.py, pythonw, no console) at every sign-in, and
starts it now. off: stops it and removes the shortcut. Decision 2026-12-17: a background listener for speed
(the window shows at once; before, each press started Windows Terminal + Python, ~200 ms).

Writes outside the brain (brainDev README, outside writes section): %APPDATA%/Microsoft/Windows/Start Menu/Programs/Startup/
brainCapture.lnk, and losable status files in the data folder. The old Start Menu shortcut (Programs/
brainCapture.lnk, the hotkey before 2026-12-17) is removed by on and off. Windows keeps "start-up app disabled" by
the shortcut's name in the registry (APPROVED), even after the shortcut is removed: on and off clear that mark.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from core import paths

PROGRAMS = Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
STARTUP = PROGRAMS / "Startup" / "brainCapture.lnk"
DEFAULT_KEY = "ctrl+alt+b"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"  # HKCU
SETTINGS = "captureListener.json"  # brain and key of the running listener (deploy restarts it)


def keyText(spec: str) -> str:
    """'ctrl+alt+b' -> 'Ctrl+Alt+B' (checked)."""
    from capture import listener
    listener.keyCode(spec)
    return "+".join(p.strip().capitalize() if len(p.strip()) > 1 else p.strip().upper()
                    for p in spec.split("+") if p.strip())


def command(brain: Path, spec: str) -> tuple[str, list[str]]:
    """(program, arguments): pythonw (no console) running the brain's own runtime."""
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    program = pythonw if pythonw.is_file() else python
    script = brain / paths.RUNTIME_DIR / "brain.py"
    if not script.is_file():
        script = paths.RUNTIME / "brain.py"
    return str(program), [str(script), "hotkey", "run", "--key", spec, "--brain", str(brain)]


def _powershell(script: str, env: dict) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                       env={**os.environ, **env}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip())
    return r.stdout.decode("utf-8", "replace").strip()


def writeShortcut(path: Path, program: str, args: str, workdir: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _powershell("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:BRAIN_LNK);"
                "$s.TargetPath=$env:BRAIN_PROGRAM;$s.Arguments=$env:BRAIN_ARGS;$s.WorkingDirectory=$env:BRAIN_DIR;"
                "$s.WindowStyle=7;$s.Description='brain capture key listener';$s.Save()",
                {"BRAIN_LNK": str(path), "BRAIN_PROGRAM": program, "BRAIN_ARGS": args, "BRAIN_DIR": str(workdir)})


def start(brain: Path, spec: str, wait: float = 6.0) -> str:
    """Start the listener detached; its status line ('ready ...' or 'error: ...')."""
    from capture import listener
    program, args = command(brain, spec)
    try:
        (paths.DATA_DIR / listener.STATUS).unlink()
    except OSError:
        pass
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS, CREATE_NEW_PROCESS_GROUP
    for extra in (0x01000000, 0):  # CREATE_BREAKAWAY_FROM_JOB when the job allows it
        try:
            subprocess.Popen([program, *args], cwd=str(brain), creationflags=flags | extra,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            break
        except OSError:
            if not extra:
                raise
    end = time.monotonic() + wait
    while time.monotonic() < end:
        status = listener.readStatus()
        if status.startswith(("ready", "error")):
            return status
        time.sleep(0.1)
    return "error: the listener did not answer in time; see " + str(paths.DATA_DIR / listener.LOG)


def remember(brain: Path, spec: str) -> None:
    paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (paths.DATA_DIR / SETTINGS).write_text(json.dumps({"brain": str(brain), "key": spec}), encoding="utf-8")


def writeStartup(brain: Path, spec: str) -> None:
    program, args = command(brain, spec)
    quoted = subprocess.list2cmdline  # Windows quoting of the argv list for the shortcut's Arguments
    writeShortcut(STARTUP, program, quoted(args), brain)


def startupDisabled() -> bool:
    """Windows has the shortcut switched off (Task Manager, Startup apps): it does not run at sign-in."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED) as key:
            value = winreg.QueryValueEx(key, STARTUP.name)[0]
    except OSError:
        return False  # no mark: it runs
    return isinstance(value, bytes) and bool(value) and bool(value[0] & 1)


def clearStartupMark() -> None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, STARTUP.name)
    except OSError:
        pass  # no mark


def isOn(brain: Path) -> bool:
    try:
        saved = json.loads((paths.DATA_DIR / SETTINGS).read_text(encoding="utf-8"))
        return STARTUP.is_file() and Path(saved["brain"]).resolve() == Path(brain).resolve()
    except (OSError, ValueError, KeyError, TypeError):
        return False


def problems(brain: Path) -> list[tuple[str, object]]:
    """For the doctor: (message, repair) when the key is on for this brain but would not work."""
    if sys.platform != "win32":
        return []
    from capture import listener
    try:
        saved = json.loads((paths.DATA_DIR / SETTINGS).read_text(encoding="utf-8"))
        if Path(saved["brain"]).resolve() != Path(brain).resolve():
            return []
        key = saved.get("key", DEFAULT_KEY)
    except (OSError, ValueError, KeyError, TypeError):
        return []  # the hotkey is off

    def begin():
        status = start(Path(brain), key)
        if not status.startswith("ready"):
            raise RuntimeError(status)
    out = []
    if not STARTUP.exists():
        out.append((f"capture key: its start-up shortcut is missing, {keyText(key)} stops after the next sign-in",
                    lambda: writeStartup(Path(brain), key)))
    elif startupDisabled():
        out.append((f"capture key: Windows has its start-up entry switched off, so {keyText(key)} does not start at "
                    "sign-in (not wanted any more: brain hotkey off)", clearStartupMark))
    if not listener.running():
        out.append((f"capture key: {keyText(key)} is on, but its listener is not running", begin))
    return out


def restartIfRunning(brain: Path) -> str | None:
    """After a deploy: a running listener for this brain restarts, so it runs the new code."""
    if sys.platform != "win32":
        return None
    from capture import listener
    try:
        saved = json.loads((paths.DATA_DIR / SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not listener.running() or Path(saved.get("brain", "")).resolve() != Path(brain).resolve():
        return None
    if not listener.stop():
        return "capture key: the old listener did not stop; run brain hotkey on"
    status = start(Path(saved["brain"]), saved.get("key", DEFAULT_KEY))
    return "capture key restarted" if status.startswith("ready") else f"capture key: {status}"


def run(action: str, brain: Path, key: str = DEFAULT_KEY) -> None:
    if sys.platform != "win32":
        sys.exit("error: brain hotkey only supports Windows for now.")
    from capture import listener
    if action == "run":
        try:
            sys.exit(listener.run(brain, key))
        except ValueError as e:
            listener.writeStatus(f"error: {e}")
            sys.exit(1)
    if action == "status":
        on = STARTUP.exists()
        state = "running" if listener.running() else "not running"
        print(f"hotkey is {'on' if on else 'off'}; listener {state}" + (f" ({listener.readStatus()})"
                                                                        if listener.running() else ""))
        if on:
            print(f"start at sign-in: {STARTUP}" + (" (switched off in Windows; brain hotkey on switches it on)"
                                                    if startupDisabled() else ""))
        return
    if action == "off":
        stopped = listener.stop()
        if STARTUP.exists():
            STARTUP.unlink()
            print(f"removed {STARTUP}")
        clearStartupMark()
        try:
            (paths.DATA_DIR / SETTINGS).unlink()
        except OSError:
            pass
        print("hotkey off" if stopped else "hotkey off, but the listener did not stop; sign out and in once")
        return
    try:
        text = keyText(key)
    except ValueError as e:
        sys.exit(f"error: {e}")
    try:
        import tkinter  # noqa: F401  the window needs it
    except ImportError:
        sys.exit("error: this Python has no tkinter; install Python from python.org (tkinter included).")
    if not listener.stop():
        sys.exit("error: the running listener did not stop; sign out and in, then try again.")
    writeStartup(brain, key)
    clearStartupMark()
    remember(brain, key)
    status = start(brain, key)
    if not status.startswith("ready"):
        print(f"start at sign-in: {STARTUP}")
        sys.exit(status)
    print(f"hotkey on: {text} opens the capture window (listener running; starts at sign-in: {STARTUP})")
    print("copy something (or just press it), choose sources with Alt+key, Enter saves. Ctrl+F: recall.")
