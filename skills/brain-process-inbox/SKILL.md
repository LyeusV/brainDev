---
name: brain-process-inbox
description: Sort the notes in the brain's inbox/ into projects, areas, resources or daily notes and fix their names. Use when the user asks to process, sort or clean the inbox.
---

# brain-process-inbox

For each file in `inbox/` (skip `.gitkeep`):
1. Read it and pick a target (see AGENTS.md Layout):
   - task or plan for a day → add to `daily/YYYY-MM-DD.md`, delete the inbox file
   - belongs to a project → `projects/<name>/` (new project: ask first)
   - ongoing area → `areas/<area>/`; reference or learning → `resources/<topic>/`
   - nothing useful anymore → propose deleting
2. Name: English camelCase, short, no dates unless it is a daily note.
3. Clear cases: just do it. Unclear (two good targets, new project, delete): collect and ask once at the end.
4. Move instead of copy. Keep the content as is (Turkish sources stay Turkish).
5. Report a short table: file → new place, then `saved: ...`.
