---
name: brain-doctor
description: Check the brain's health - missing files, broken hooks and links, memory too big for the session, too many threads or rules, sync conflicts, waiting inbox, notes due for review - and repair what is safe. Use when the user says "check my brain", "beynimi kontrol et", or something in the brain seems broken.
---

# brain-doctor

1. In the brain folder run `python .brain/brain.py doctor` (linked project: `python <brain>/.brain/brain.py doctor`). The first line says "All fine" or "N items need you"; only the top 5 are listed, then `remind` lines (due reviews, waiting inbox, raw captures to trash; not counted); `--all` shows everything (info too).
2. Explain the result in the user's language, short: errors first, then warnings, then the reminders in one line. Never say "all fine" if a line says `check X failed` or `could not read`: say what could not be checked.
3. `fixable` items: say what the fix does and ask once; on yes run `python .brain/brain.py doctor --fix`.
4. Warnings you can solve with notes (broken link, long memory file, too many threads/rules, bad name, conflict copy): offer a fix, apply only after a yes; never delete, use `brain trash`. `error` on system files: suggest `python .brain/brain.py update --force` (or rollback).
5. Run doctor again after changes and report the first line.
6. "How many tokens does brain cost / what is too big?": run `doctor --tokenReport`; name the largest items and the session start total (numbers are estimates).

Local additions: if `skillsLocal/brain-doctor.md` exists in the brain, read it and follow it too; it wins on conflict.
