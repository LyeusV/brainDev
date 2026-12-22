# Changelog

What changed for users, newest first. `tools/release.py` publishes a version's part as the text of its release.

## 0.24.1 (2026-12-22)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.24.1.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

- Fixed (loss of notes): a session card, a decision or a plan item could be written inside the `## Related` block at the end of a note and was wiped by the next links pass. New text now always lands above the block, and text that is already inside one is moved out instead of wiped.

## 0.24.0 (2026-12-22)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.24.0.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

- Removed: `brain extract`, `brain extras` and `brain capture --extract`. When you say "process the inbox", the AI reads web pages, PDF, DOCX and pictures itself. YouTube subtitles and speech in audio and video are not read for now. Texts extracted before stay where they are.

## 0.23.3 (2026-12-22)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.23.3.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

New:
- Pictures in notes on the web page: `![[picture.png]]` is shown, and a picture you paste (`Ctrl+V`) or drop into a note is saved and linked.
- `brain status`: version, health, today's plan, tasks, inbox and sync in a few lines.
- Plans: one button moves what is not done today to tomorrow.
- brainDev now has a license: MIT.
- Search finds words with the Turkish dotless i typed either way.
- On a server the web page starts again by itself when a new version arrives. Coming from 0.23.2 or older, run `docker compose restart` one last time.

Fixed:
- `brain undo` of a Codex or Antigravity session no longer touches your `private/` notes, and `--diff` shows the changes.
- Captures and files sent from the web page can be taken back with `brain undo`.
- The `## Related` list no longer gets into a task's own text on the web page.
- `brain extract --all --force` takes finished cards again; `brain trash empty` works with very long paths; `brain capture` reads the clipboard on Linux.
- Sync warnings at session start are never cut off.

## 0.23.2 (2026-12-22)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.23.2.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install). Coming from a trial version older than 0.23.1: make a new brain.

- Installing now warns when the `python` command does not work on your computer. Before, brain installed without a word and then remembered nothing, because its hooks could not run. `brain setup` and `brain doctor` check the same, and also notice the Microsoft Store placeholder on Windows.
- With a Python older than 3.10 brain says so, instead of failing with a long error.
- The file to download is named `LyeusV-brainDev-<version>.zip`.
- The README explains what to do when something does not work and how to report it.

## 0.23.1 (2026-12-22)

First public release: a demo to try before 1.0.
