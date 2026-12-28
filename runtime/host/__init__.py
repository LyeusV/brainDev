"""What differs between operating systems, in one place: one small file per OS (K12).

  host.PYTHON              command that runs Python in hook files ("python" on Windows, "python3" elsewhere)
  host.alive(pid)          the process still runs
  host.detach(args)        start a background process that outlives the caller (no window)
  host.installService(name, runArgs, ensureArgs, hours, workDir, about) / removeService(name) / serviceInstalled(name)
  host.startService(name, runArgs) / restartService(name)
                           the background sync service and its safety check (logon/boot and every few hours):
                           Task Scheduler + a pythonw process (Windows), systemd user service + timer (Linux)
  host.MANAGED             a service manager keeps the service alive (systemd) or not (Windows)
  host.SERVICE_REV         the form of the installed task/units (a newer one is written again)
  host.writesOutside(name) paths the scheduler writes outside the brain (brainDev README, outside writes section)

Adding an OS (macOS: launchd) = one more file with the same names; nothing else changes.
"""

import sys

if sys.platform == "win32":
    from host.windows import (MANAGED, PYTHON, SERVICE_REV, alive, detach, installService, removeService,  # noqa: F401
                              restartService, serviceInstalled, startService, writesOutside)
else:  # Linux now; macOS gets its own file (launchd) when needed, until then the Linux one is tried
    from host.linux import (MANAGED, PYTHON, SERVICE_REV, alive, detach, installService, removeService,  # noqa: F401
                            restartService, serviceInstalled, serviceNote, startService, writesOutside)
