"""brain path on|off|status: make the `brain` command work everywhere.
Windows: <brain>/.brain on the user PATH. Linux/macOS: symlink ~/.local/bin/brain (runPosix).

Changes one entry in HKCU\\Environment\\Path; every other entry and the value type are kept.
New terminals see the change; already open ones do not.
"""

import os
import sys
from pathlib import Path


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
