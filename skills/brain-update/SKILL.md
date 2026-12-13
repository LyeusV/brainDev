---
name: brain-update
description: Update the brain's system files (instructions, skills, hooks, runtime) to a newer brain version; notes and memory stay. Use when the user says "update my brain", "beynimi güncelle", or asks whether a new version exists.
---

# brain-update

Run commands in the brain folder with `python .brain/brain.py` (or `brain` if on PATH).

1. `python .brain/brain.py update --check`. Up to date: say so and stop. Could not check: show the reason, do not say "up to date", stop.
2. Show the user the version change and the file list from that output in a few lines. Ask for a yes.
3. `python .brain/brain.py update`. It backs up the whole brain first, then deploys.
4. Verify: `.brain/version.txt` shows the new version and `python .brain/brain.py doctor` reports 0 errors. Only then say it worked. Something wrong: offer `python .brain/brain.py rollback` (system files back, notes stay).
5. Output says `migration pending`: show the planned lines, ask for a yes, then `python .brain/brain.py migrate` (backup first; nothing is deleted). Report its `leave` lines: they need the user.
6. Tell the user: open a new session so the new instructions load.

Local additions: if `skillsLocal/brain-update.md` exists in the brain, read it and follow it too; it wins on conflict.
