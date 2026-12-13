---
name: brain-check-memory
description: Audit memory files and project rules/notes for outdated, duplicate, contradicting, misplaced or unverifiable entries; apply fixes only with approval. Use when asked to check or clean up memory.
---

# brain-check-memory

1. Run `python .brain/brain.py doctor` first and use its output (do not contradict it; list its warnings under Fix or Your call). Then read `memory/profile.md`, `soul.md`, `rules.md`, `threads.md`, the cards in `lastSessions/`, and every `projects/<p>/rules.md` and project note `projects/<p>/<p>.md` (skip private ones).
2. Find problems:
   - outdated facts (contradicted by newer notes or cards; dates in the past)
   - duplicates and near-duplicates, also across files
   - contradictions (say which entry looks newer)
   - entries in the wrong file (a rule in profile, a project fact in memory ...)
   - files over ~60 lines; more than 35 rules; rules or threads not in the AGENTS.md format
3. Verify claims like "waiting", "todo", "not done", "next": compare with the newer cards, `plans/`, `diary/`, file existence, and `git log` of the related project folder when it is a git repo. No source to compare: mark it "unverifiable", do not guess.
4. Report in three numbered sections: **Fix** (clear, with proposed change), **Your call** (needs the user's decision), **Clean** (one line: what was checked and fine). Nothing found: say so and stop.
5. Ask which numbers to apply ("all", "1 3", "none"). Never change anything before the answer.
6. Apply exactly the approved fixes, then report `saved: <files>`. Do not write the audit itself anywhere. Rule or profile changes: you propose, the user approves, then you write (never `soul.md`). Never delete notes; use `python .brain/brain.py trash <path>`.

Stale topics and recaps: see `brain-recap`.

Local additions: if `skillsLocal/brain-check-memory.md` exists in the brain, read it and follow it too; it wins on conflict.
