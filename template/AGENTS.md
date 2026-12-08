# brain

The user's second brain (PARA). Reply in the user's language.

## Layout
- `inbox/`: quick capture, sort later
- `daily/YYYY-MM-DD.md`: day notes and plans
- `projects/<name>/`: active work with an end (`README.md`, optional `rules.md`)
- `areas/`: ongoing (school, career, health ...)
- `resources/`: reference, learning, snippets
- `archive/`: done or inactive
- `memory/`: what you know about the user
- `templates/`: note templates

## Rules
- Names: English camelCase, no special characters, no emoji.
- Dates `YYYY-MM-DD`, times `HH:mm`.
- Never read or quote notes with `private: true` frontmatter.
- Write notes and memory in English by default. Keep Turkish sources (CV, job posts ...) in Turkish; never translate them.
- No secrets (passwords, keys, tokens) in notes.

## Memory
Save on your own; never ask whether to save, just do it and pick the file yourself. Then tell the user in one short line (e.g. `saved: daily/2026-12-07.md`).
- Save only what matters later: decisions, preferences, facts, corrections, open work. Skip small talk, one-off requests and passing thoughts; never turn a passing idea into a rule.
- Session start: `memory/` is loaded. If not, read `profile.md`, `rules.md`, `lastSession.md`, `threads.md`.
- Fact about the user (who, goals, tools, preferences): `memory/profile.md`.
- Correction or "do it this way": one line in `memory/rules.md` (project-only: `projects/<name>/rules.md`).
- Unfinished topic: `memory/threads.md`; remove when done.
- Plan, todo or event of a day: `daily/YYYY-MM-DD.md` of that day (use `templates/daily.md`). Loose idea: `inbox/`. Project info: `projects/<name>/README.md`. Reference: `resources/`.
- After meaningful work: card on top of `memory/lastSession.md`, keep the last 5.
- If a missing fact about the user matters for the task, ask one short question and save the answer. "get to know me" / "beni tanı": interview briefly.
- Update instead of duplicating. Keep memory files short.
