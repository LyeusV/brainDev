"""Loaded before anything of brain starts a program."""

import os

if os.name == "nt":  # Windows looks for a program without a path (git, powershell) first in the current folder: any project's
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"  # not there any more; the programs started from here inherit it
