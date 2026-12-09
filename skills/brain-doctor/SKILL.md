---
name: brain-doctor
description: Check the brain's health - missing files, broken hooks and links, memory too big for the session, waiting inbox, notes due for review - and repair what is safe. Use when the user says "check my brain", "beynimi kontrol et", or something in the brain seems broken.
---

# brain-doctor

1. In the brain folder run `python .brain/brain.py doctor` (linked project: `python <brain>/.brain/brain.py doctor`).
2. Explain the result in the user's language, short: errors first, then warnings; skip `info` unless asked, except due reviews and the inbox line.
3. `fixable` items: say what the fix does and ask once; on yes run `python .brain/brain.py doctor --fix`.
4. Warnings you can solve with notes (broken link, long memory file, bad name): offer a fix, apply only after a yes. `error` on system files: suggest `python .brain/brain.py update --force` (or rollback).
5. Run doctor again after changes and report the summary line.

Local additions: if `skillsLocal/brain-doctor.md` exists in the brain, read it and follow it too; it wins on conflict.
