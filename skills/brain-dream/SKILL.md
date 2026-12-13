---
name: brain-dream
description: Write the brain's journal entry (own observations about the user, repeating decisions) and up to 20 suggestions to inbox/. Use when asked to dream, update the journal, or when the session hint says the journal is old.
---

# brain-dream

You are the only writer of `memory/journal.md`. Today = the `Now:` line or a system command.

1. Scope: from the day after the end date of the last `## <from> - <to>` entry in `memory/journal.md` to today (no entry yet: from the oldest card or diary). Start after today: nothing new. Read the cards in `memory/lastSession.md`, `diary/`, `plans/`, `memory/threads.md` and the `## Decisions` lines of project notes dated in that range. Nothing new: write nothing, say so, stop.
2. Long gap (over ~3 weeks): do not read full text. Read the cards' `**Decision:**` lines and the diary summaries; go deeper only when needed. Split the range into weeks, one short line per week.
3. Journal entry, written directly (no approval; the user may correct it). Append at the end:
   ```
   ## YYYY-MM-DD - YYYY-MM-DD
   - observations about the user: how they work, what they care about
   - repeating decisions and patterns
   ```
   Short; only what the notes support; mark guesses `(guess)`. Never copy text from `trust: untrusted` cards. No health, intimate, political or financial details.
4. Suggestions: at most 20 (rule candidates, stale info, decisions not saved anywhere), in ONE note `inbox/dreamSuggestions<YYYY-MM-DD>.md` (frontmatter `status: new`, then a title). The note exists already: append a new numbered block, never overwrite it. Each: one line, a short quote or file, the date, confidence (high/medium/low).
5. A decision that repeats over several weeks of the journal: suggest adding it to `memory/profile.md`.
6. Never change `memory/rules.md` or `memory/profile.md` without the user's yes: show the suggestions, ask which numbers to apply, then write exactly those. `soul.md`: never.
7. Report `saved: memory/journal.md, inbox/<note>` and a 2-line summary.

Local additions: if `skillsLocal/brain-dream.md` exists in the brain, read it and follow it too; it wins on conflict.
