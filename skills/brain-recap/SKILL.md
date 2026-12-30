---
name: brain-recap
description: Recap the last N days (default 7) from plans, diary and cards; list stale topics (14+ days without progress). Use when asked what was done lately, for a recap, or what was forgotten.
---

# brain-recap

1. Days: what the user said (default 7). Read `diary/` notes of those days (`diary-<date>.md`, with older session cards under `## Sessions`, and session cards `diary-<date>-<time>-<agent>-<session>.md`), `plans/` of those days and the cards in `lastSessions/`.
2. Recap in three parts, only what the notes say (no notes for a day: skip it): **Done** (3-8 bullets by project or area, newest first; things the agent wrote are marked `unverified`), **Waiting** (open threads, unfinished plan items, blocked on others), **Left for you** (what only the user can do). Something you could not check (no source, unreadable file): never say "all clean", write "could not verify: X".
3. Stale: open topics in `memory/threads.md` (date in `Status:`; not `## Closed`), project notes `projects/<p>/<p>.md` with `status: active`, and notes with `type: task` not done, whose last mention (diary, plans, cards, file date) is 14+ days old. One line each: item, last seen date, suggestion (continue, `waiting`, done, archive, trash).
4. Show both, then ask what to do with the stale items. Change nothing without a yes; apply the answers and report `saved: ...`.
5. Do not save the recap itself unless the user asks (then `diary/diary-<today>.md` under `## Recap`).

Local additions: if `skillsLocal/brain-recap.md` exists in the brain, read it and follow it too; it wins on conflict.
