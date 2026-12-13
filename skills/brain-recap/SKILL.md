---
name: brain-recap
description: Recap the last N days (default 7) from diary and plans notes and session cards, and list stale topics - threads, active projects and tasks with no progress for 14+ days. Use when the user asks what they did lately, for a recap or summary, or what was forgotten or left behind.
---

# brain-recap

1. Days: what the user said (default 7). Read `diary/` notes of those days (also their `## Sessions`), `plans/` of those days and `memory/lastSession.md`.
2. Recap: 3-8 bullets grouped by project or area, newest first. Only what the notes say; no notes for a day: skip it.
3. Stale: open topics in `memory/threads.md` (date in `Status:`; not `## Closed`), project notes `projects/<p>/<p>.md` with `status: active`, and notes with `type: task` not done, whose last mention (diary, plans, cards, file date) is 14+ days old. One line each: item, last seen date, suggestion (continue, `waiting`, done, archive, trash).
4. Show both, then ask what to do with the stale items. Change nothing without a yes; apply the answers and report `saved: ...`.
5. Do not save the recap itself unless the user asks (then `diary/<today>.md` under `## Recap`).

Local additions: if `skillsLocal/brain-recap.md` exists in the brain, read it and follow it too; it wins on conflict.
