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
- Session start: `memory/` is loaded. If not, read `profile.md`, `rules.md`, `lastSession.md`, `threads.md`.
- User corrects you: add a one-line rule to `memory/rules.md` (project-only: `projects/<name>/rules.md`).
- New stable fact about the user: update `memory/profile.md`.
- After meaningful work: add a card to the top of `memory/lastSession.md`, keep the last 5. Update `memory/threads.md`.
- Keep memory files short.
