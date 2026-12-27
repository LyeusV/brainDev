"""Windows: Task Scheduler for repeating jobs, pythonw for jobs without a window."""

import os
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

PYTHON = "python"
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
BREAKAWAY = 0x01000000  # CREATE_BREAKAWAY_FROM_JOB: a service started by a scheduled task outlives the task
MANAGED = False  # no service manager keeps the sync service alive: the safety task and the session start do
SERVICE_REV = 2  # the form of the safety task; a service that finds another rev installs it again


def alive(pid: int) -> bool:
    """The process still runs (a dead server's record must not look busy, web/control.py)."""
    import ctypes
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        ok = kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


def pythonw() -> str:
    """pythonw.exe next to this Python (no console window); python.exe if there is none."""
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.is_file() else exe)


def detach(args: list[str]) -> None:
    """Run `python args...` in the background; returns at once, survives the caller (hook timeouts)."""
    subprocess.Popen([pythonw(), *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=DETACHED | NO_WINDOW, close_fds=True)


ABOUT = "brain sync safety check: starts the sync service if it stopped (brain sync service off removes it)"


def taskXml(args: list[str], hours: int, about: str = ABOUT) -> str:
    command = " ".join(f'"{a}"' if " " in a or not a else a for a in args)
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{escape(about)}</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>{escape(os.environ.get("USERDOMAIN", ""))}\\{escape(os.environ.get("USERNAME", ""))}</UserId></LogonTrigger>
    <TimeTrigger><Enabled>true</Enabled><StartBoundary>2026-01-01T00:00:00</StartBoundary>
      <Repetition><Interval>PT{hours}H</Interval></Repetition></TimeTrigger>
  </Triggers>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT10M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>{escape(pythonw())}</Command><Arguments>{escape(command)}</Arguments></Exec>
  </Actions>
</Task>
"""


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([*cmd], capture_output=True, text=True, creationflags=NO_WINDOW)


def installService(name: str, runArgs: list[str], ensureArgs: list[str], hours: int, workDir: Path, about: str = ABOUT) -> None:
    """Create or replace task `name`: at logon and every `hours`, run `pythonw ensureArgs...` (starts the service
    if it is not running). The service itself is started by the caller (startService)."""
    xml = workDir / f"{name}.xml"
    workDir.mkdir(parents=True, exist_ok=True)
    xml.write_text(taskXml(ensureArgs, hours, about), encoding="utf-16")
    try:
        out = run(["schtasks", "/Create", "/TN", name, "/XML", str(xml), "/F"])
    finally:
        xml.unlink(missing_ok=True)
    if out.returncode != 0:
        raise OSError((out.stderr or out.stdout).strip())


def removeService(name: str) -> bool:
    """Remove the task; False if there was none. The running service is stopped by the caller (stop file)."""
    return run(["schtasks", "/Delete", "/TN", name, "/F"]).returncode == 0


def serviceInstalled(name: str) -> bool:
    return run(["schtasks", "/Query", "/TN", name]).returncode == 0


def startService(name: str, runArgs: list[str]) -> None:
    """Start the service as its own process: it must outlive a scheduled task's job (breakaway when allowed)."""
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    try:
        subprocess.Popen([pythonw(), *runArgs], creationflags=DETACHED | NO_WINDOW | BREAKAWAY, **kw)
    except OSError:  # the job does not allow breakaway: then it does not kill its children either
        subprocess.Popen([pythonw(), *runArgs], creationflags=DETACHED | NO_WINDOW, **kw)


def restartService(name: str) -> None:
    raise OSError("not managed on Windows")


def writesOutside(name: str) -> list[str]:
    return [f"Task Scheduler task {name}"]
