---
name: brain-check-memory
description: Review the brain's memory files for outdated, duplicate, contradicting or bloated entries and stale threads; propose fixes and apply only with approval. Use when the user asks to check, clean up or review their memory.
---

# brain-check-memory

1. Read `memory/profile.md`, `memory/rules.md`, `memory/threads.md`, `memory/lastSession.md`.
2. Find problems:
   - outdated facts (contradicted by newer notes or cards; dates in the past)
   - duplicates and near-duplicates, also across files
   - contradictions (say which entry looks newer)
   - entries in the wrong file (a rule in profile, a fact in rules ...)
   - threads not touched in 14+ days (check `lastSession.md` and `daily/`)
   - `lastSession.md` with more than 5 cards; any file over ~60 lines
3. Show one numbered list: problem, file, proposed fix. Nothing found: say so and stop.
4. Ask which numbers to apply ("all", "1 3", "none"). Never change anything before the answer.
5. Apply exactly the approved fixes, then report `saved: <files>`.

Local additions: if `skillsLocal/brain-check-memory.md` exists in the brain, read it and follow it too; it wins on conflict.
