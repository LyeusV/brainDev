"""brain path on|off|status: make the `brain` command work everywhere.
Windows: <brain>/.brain on the user PATH, and a brain.exe in it (makeExe). Linux/macOS: symlink ~/.local/bin/brain (runPosix).

Changes one entry in HKCU\\Environment\\Path; every other entry and the value type are kept.
New terminals see the change; already open ones do not.
"""

import importlib.util
import io
import os
import platform
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import host
from core import fsUtil

EXE = "brain.exe"  # in .brain/, made on this computer: not in the manifest, not synced
PYTHON = re.compile(rb'#!"([^"\r\n]+)"\r\nPK')  # the Python it starts, between the starter and the script (makeExe)
MAIN = """import os, runpy, sys
f = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "brain.py")
sys.argv[0] = f
runpy.run_path(f, run_name="__main__")
"""
LATER = """import os, sys, time
for _ in range(100):
    time.sleep(0.3)
    try:
        os.unlink(sys.argv[1])
    except FileNotFoundError:
        break
    except OSError:
        pass
"""


def norm(entry: str) -> str:
    return entry.strip().rstrip("\\/").lower()


def withEntry(value: str, entry: str) -> str:
    """Append entry; the rest of the value stays byte for byte the same."""
    if hasEntry(value, entry):
        return value
    sep = ";" if value and not value.endswith(";") else ""
    return value + sep + entry


def withoutEntry(value: str, entry: str) -> str:
    """Drop only entry (and the separator before it); empty and other entries stay."""
    parts = value.split(";")
    kept = [p for p in parts if not (p.strip() and norm(p) == norm(entry))]
    return ";".join(kept)


def hasEntry(value: str, entry: str) -> bool:
    return any(norm(p) == norm(entry) for p in value.split(";"))


def starter() -> bytes | None:
    """The small program pip puts in front of every command it installs (pip.exe is one): it starts Python with a script that
    is packed behind it. From Python's own copy of pip, else from the installed one."""
    name = f"pip/_vendor/distlib/{ {'arm64': 't64-arm', 'x86': 't32'}.get(platform.machine().lower(), 't64')}.exe"
    for wheel in (Path(os.__file__).parent / "ensurepip" / "_bundled").glob("pip-*.whl"):
        try:
            return zipfile.ZipFile(wheel).read(name)
        except (OSError, KeyError, zipfile.BadZipFile):
            continue
    pip = importlib.util.find_spec("pip")
    file = Path(pip.origin).parent.parent / name if pip and pip.origin else None
    return file.read_bytes() if file and file.is_file() else None


def python() -> str:
    """The full path of the Python that runs now (not a venv's, not the one without a window)."""
    exe = Path(getattr(sys, "_base_executable", None) or sys.executable)
    window = exe.with_name("python.exe")
    return str(window if exe.name.lower() == "pythonw.exe" and window.is_file() else exe)


def startsPython(exe: Path) -> bool:
    """This brain.exe names its Python by the full path, and that is there. One that only says `python` (until 0.27.0) would also
    run a python.exe lying in the current folder; after a new Python in another folder the old path is gone."""
    try:
        found = PYTHON.search(exe.read_bytes())
        return bool(found) and Path(found[1].decode("utf-8")).is_file()
    except (OSError, ValueError):
        return False


def makeExe(runtime: Path) -> bool:
    """brain.exe next to brain.cmd; Windows takes it first. A .cmd cannot pass every argument on: PowerShell hands `a&calc` to
    cmd.exe without quotes, and cmd then runs calc (also | > ^ and %name%). A .ps1 is no way out: Windows PowerShell does not run any
    by default. False: it cannot be made or may not run here (Smart App Control, a company's rule); then brain.cmd stays."""
    exe = runtime / EXE
    if exe.is_file():
        if startsPython(exe):
            return True
        removeExe(runtime)  # moves it aside when it runs right now (`brain update`)
    try:
        if not (program := starter()):
            return False
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("__main__.py", MAIN)
        fsUtil.atomicWrite(exe, program + f'#!"{python()}"\r\n'.encode() + packed.getvalue(), root=runtime.parent)
        if subprocess.run([str(exe), "--help"], capture_output=True, stdin=subprocess.DEVNULL, timeout=60,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0:
            return True
    except (OSError, subprocess.SubprocessError, fsUtil.WriteRefused):
        pass
    removeExe(runtime)
    return False


def removeExe(runtime: Path) -> None:
    """Windows does not delete a program that runs (`brain path off`, `brain delete` started by it), but lets it be moved: out of
    the brain, and a helper deletes it when it has ended."""
    exe = runtime / EXE
    try:
        exe.unlink(missing_ok=True)
    except OSError:
        for folder in (Path(tempfile.gettempdir()), runtime.parent.parent):  # only on the same drive; C:\ itself takes no files
            aside = folder / f"{fsUtil.TEMP_PREFIX}Brain{os.getpid()}{fsUtil.TEMP_SUFFIX}"
            try:
                os.replace(exe, aside)
                break
            except OSError:
                aside = exe
        host.detach(["-I", "-c", LATER, str(aside)])


def refresh(runtime: Path) -> str:
    """After an update: a brain that is on the PATH has its brain.exe, as this version makes it. Returns a line for the user, or ""."""
    if sys.platform != "win32" or (runtime / EXE).is_file():
        heal(runtime)
        return ""
    return "the brain command now passes every argument on as typed (brain.exe)" if isOn(runtime) and makeExe(runtime) else ""


def heal(runtime: Path) -> None:
    """A brain.exe whose Python is gone, or of an older version, is made anew. Also at session start: that hook finds the new
    Python by itself."""
    exe = runtime / EXE
    if sys.platform == "win32" and exe.is_file() and not startsPython(exe):
        makeExe(runtime)


def _registry():
    import winreg
    return winreg, winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                                  winreg.KEY_READ | winreg.KEY_WRITE)


def _broadcast() -> None:
    """Tell Windows the environment changed (new terminals pick it up)."""
    import ctypes
    from ctypes import wintypes
    result = wintypes.DWORD()
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 2, 5000, ctypes.byref(result))


def runPosix(action: str, runtime: Path) -> None:
    """Linux/macOS: a symlink ~/.local/bin/brain -> <brain>/.brain/brain (that folder is on PATH in most setups)."""
    link = Path.home() / ".local" / "bin" / "brain"
    target = runtime / "brain"
    ours = link.is_symlink() and Path(os.readlink(link)) == target
    if action == "status":
        print(f"{link} {'points to ' + str(target) if ours else 'is not set by this brain'}")
    elif action == "on":
        if link.exists() or link.is_symlink():
            sys.exit(f"nothing to do: {link} exists already" if ours else f"error: {link} exists and is not ours")
        link.parent.mkdir(parents=True, exist_ok=True)
        target.chmod(target.stat().st_mode | 0o111)
        link.symlink_to(target)
        print(f"linked {link} -> {target}. If `brain` is not found, add ~/.local/bin to PATH.")
    elif ours:
        link.unlink()
        print(f"removed {link}")
    else:
        print(f"nothing to do: {link} is not ours")


def isOn(runtime: Path) -> bool:
    if sys.platform != "win32":
        link = Path.home() / ".local" / "bin" / "brain"
        return link.is_symlink() and Path(os.readlink(link)) == runtime / "brain"
    import winreg  # noqa: PLC0415
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            return hasEntry(winreg.QueryValueEx(key, "Path")[0], str(runtime))
    except OSError:
        return False


def run(action: str, runtime: Path) -> None:
    if sys.platform != "win32":
        runPosix(action, runtime)
        return
    winreg, key = _registry()
    with key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            value, kind = "", winreg.REG_EXPAND_SZ
        entry = str(runtime)
        if action == "on" and not makeExe(runtime):
            print("note: brain.exe could not be made here; in PowerShell put an argument with & | > ^ or % in double and single "
                  "quotes: '\"a&b\"'")
        if action == "off":
            removeExe(runtime)
        if action == "status":
            print(f"{entry} is {'on' if hasEntry(value, entry) else 'not on'} the user PATH")
            return
        new = withEntry(value, entry) if action == "on" else withoutEntry(value, entry)
        if new == value:
            print(f"nothing to do: {entry} is already {'on' if action == 'on' else 'off'} the user PATH")
            return
        winreg.SetValueEx(key, "Path", 0, kind, new)
    _broadcast()
    print(f"{'added' if action == 'on' else 'removed'} {entry} {'to' if action == 'on' else 'from'} the user PATH. "
          "Open a new terminal to use it.")
