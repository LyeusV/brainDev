---
name: brain-daily-review
description: End-of-day review in the brain - compare today's plan with what was done, record the day in the diary, update threads. Use when the user asks to review or close the day.
---

# brain-daily-review

1. Read `plans/plan-<today>.md`, `diary/diary-<today>.md`, today's cards in `lastSessions/` (files named `session-<today>-*`; already moved ones: `diary/diary-<today>-*`), and `memory/threads.md`. Find notes whose `reviewAt:` is today or earlier (search frontmatter) and list them for the user.
2. Ask in one short message: anything done today that is not in the notes? (skip if the user already told you)
3. Done plan items: tick `[x]` in `plans/plan-<today>.md` and move them to the diary (step 4). Unfinished items stay unchecked in `plans/` (not copied to other days).
4. In `diary/diary-<today>.md` (create from `templates/diary.md` if missing): add the done items under `## Done` (no duplicates), and at the end (never inside a `<!-- brain:... -->` block):
   ```
   ## Review
   - not done: ...
   - notes: ...
   ```
5. Update `memory/threads.md`: new open topic `### <topic>`, `Status: <state> (YYYY-MM-DD)`, `Next step: <step>`; refresh status and date of touched ones; move finished ones under `## Closed`.
6. Report a 3-line summary and `saved: ...`.

Local additions: if `skillsLocal/brain-daily-review.md` exists in the brain, read it and follow it too; it wins on conflict.
