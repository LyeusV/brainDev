"""What differs between operating systems, in one place: one small file per OS (K12).

  host.PYTHON              command that runs Python in hook files ("python" on Windows, "python3" elsewhere)
  host.alive(pid)          the process still runs
  host.detach(args)        start a background process that outlives the caller (no window)
  host.schedule(name, args, minutes) / host.unschedule(name) / host.scheduled(name)
                           a repeating job (also at logon or boot): Task Scheduler, systemd user timer
  host.writesOutside(name) paths the scheduler writes outside the brain (brainDev README, outside writes section)

Adding an OS (macOS: launchd) = one more file with the same names; nothing else changes.
"""

import sys

if sys.platform == "win32":
    from host.windows import PYTHON, alive, detach, schedule, scheduled, unschedule, writesOutside  # noqa: F401
else:  # Linux now; macOS gets its own file (launchd) when needed, until then the Linux one is tried
    from host.linux import PYTHON, alive, detach, schedule, scheduled, unschedule, writesOutside  # noqa: F401
