---
name: brain-daily-review
description: End-of-day review in the brain - compare today's plan with what was done, carry unfinished items to tomorrow, update threads. Use when the user asks to review or close the day.
---

# brain-daily-review

1. Read `daily/<today>.md`, today's cards in `memory/lastSession.md`, and `memory/threads.md`. Find notes whose `review_at:` is today or earlier (search frontmatter) and list them for the user.
2. Ask in one short message: anything done today that is not in the notes? (skip if the user already told you)
3. In `daily/<today>.md`: tick done items `[x]`, add at the end:
   ```
   ## Review
   - done: ...
   - not done: ...
   - notes: ...
   ```
4. Copy unfinished items to `daily/<tomorrow>.md` (create from `templates/daily.md` if missing); do not duplicate.
5. Update `memory/threads.md` (add new open topics, remove finished ones).
6. Report a 3-line summary and `saved: ...`.

Local additions: if `skillsLocal/brain-daily-review.md` exists in the brain, read it and follow it too; it wins on conflict.
