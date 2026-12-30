---
name: brain-weekly-review
description: Weekly review of the user's work (plans, diary, unfinished items, threads); suggests next week's focus. Use when asked to review the week or plan the next.
---

# brain-weekly-review

1. Read `diary/` (day notes and moved session cards `diary-<date>-<time>-...`) and `plans/` notes of the last 7 days (unchecked plan items are not done), the cards in `lastSessions/`, `memory/threads.md`, and active project notes `projects/<p>/<p>.md` (only the status and next parts).
2. Write a section in `diary/diary-<today>.md` (create from `templates/diary.md` if missing):
   ```
   ## Weekly Review (YYYY-MM-DD to YYYY-MM-DD)
   - done: main results, grouped by project or area
   - open: unfinished items and threads
   - stale: threads or projects with no progress this week
   - next week: 3-5 suggested focus items
   ```
3. Ask the user to confirm or change "next week"; then update `memory/threads.md` (format as in AGENTS.md; finished topics under `## Closed`) and mark finished projects `status: done` (suggest moving them to `archive/`, do not move without a yes).
This is the user's work, not the AI's memory: do not read or write `memory/journal.md` (only `brain-dream` writes it).
4. Report a short summary and `saved: ...`.

Local additions: if `skillsLocal/brain-weekly-review.md` exists in the brain, read it and follow it too; it wins on conflict.
