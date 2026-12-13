"""brain hotkey on|off|status: a Start Menu shortcut with a key (default Ctrl+Alt+B) that runs
`brain capture --ask --console` on the clipboard (Windows) in a small Windows Terminal window (decision 5.1/7,
2026-12-13: fastest terminal start, ~200 ms). No Windows Terminal: cmd.exe and the capture window (window.py).

Writes one file: %APPDATA%/Microsoft/Windows/Start Menu/Programs/brainCapture.lnk. No background process.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

LNK = (Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
       / "brainCapture.lnk")
DEFAULT_KEY = "ctrl+alt+b"
TERMINAL_SIZE = "72,12"  # columns,rows of the Windows Terminal window: compact


def hotkeyString(key: str) -> str:
    """'ctrl+alt+b' -> 'Ctrl+Alt+B' (WScript.Shell format)."""
    parts = [p.strip() for p in key.split("+") if p.strip()]
    mods = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift"}
    if len(parts) < 2 or any(p.lower() not in mods for p in parts[:-1]) or len(parts[-1]) != 1:
        raise ValueError(f"bad key {key!r}; use something like ctrl+alt+b")
    return "+".join([mods[p.lower()] for p in parts[:-1]] + [parts[-1].upper()])


def _powershell(script: str, env: dict) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                       env={**os.environ, **env})
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip())
    return r.stdout.decode("utf-8", "replace").strip()


def target(brain: Path) -> tuple[str, str]:
    """(program, arguments) of the shortcut: Windows Terminal running python directly (no shell, no profile),
    else cmd.exe with the capture window."""
    runtime = brain / ".brain"
    wt = shutil.which("wt")
    python = Path(sys.executable)
    python = python.with_name("python.exe") if python.name.lower() == "pythonw.exe" else python
    if wt:
        return wt, f'-w new --size {TERMINAL_SIZE} "{python}" "{runtime / "brain.py"}" capture --ask --console'
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"), \
        f'/c ""{runtime / "brain.cmd"}" capture --ask"'


def run(action: str, brain: Path, key: str = DEFAULT_KEY) -> None:
    if sys.platform != "win32":
        sys.exit("error: brain hotkey only supports Windows for now.")
    if action == "status":
        if not LNK.exists():
            print("hotkey is off")
            return
        current = _powershell("(New-Object -ComObject WScript.Shell).CreateShortcut($env:BRAIN_LNK).Hotkey",
                              {"BRAIN_LNK": str(LNK)})
        print(f"hotkey is on: {current} ({LNK})")
        return
    if action == "off":
        if LNK.exists():
            LNK.unlink()
            print(f"removed {LNK}")
        else:
            print("hotkey is already off")
        return
    try:
        keyText = hotkeyString(key)
    except ValueError as e:
        sys.exit(f"error: {e}")
    program, args = target(brain)
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:BRAIN_LNK);"
              "$s.TargetPath=$env:BRAIN_PROGRAM;"
              "$s.Arguments=$env:BRAIN_ARGS;$s.WorkingDirectory=$env:BRAIN_DIR;"
              "$s.Hotkey=$env:BRAIN_KEY;$s.Description='brain capture (clipboard)';$s.Save()")
    _powershell(script, {
        "BRAIN_LNK": str(LNK),
        "BRAIN_PROGRAM": program,
        "BRAIN_ARGS": args,
        "BRAIN_DIR": str(brain),
        "BRAIN_KEY": keyText,
    })
    print(f"hotkey on: {keyText} -> brain capture in {'Windows Terminal' if 'wt' in Path(program).stem.lower() else 'cmd'} (shortcut: {LNK})")
    print("copy a link, text or file, then press the key. If it does not react, sign out and in once.")
