# brainDev: agent instructions

Development project for **brain**, a simple, token-efficient second brain for AI agents (Claude Code, Codex, Antigravity). Full decisions: `docs/design.md`. Read it before designing or coding.

## Locations
- `C:\LyeusV\code\brainDev`: this project (source, templates, docs, tests).
- `C:\LyeusV\brain`: the user's brain. Until 1.0 it may be used freely for tests (K15); the user rebuilds it from scratch later. Never develop code in it; runtime arrives via `brain deploy`.
- `C:\LyeusV\trialBrain`: reference trial; may be used freely for behaviour tests (K15). Its only external write is `%LOCALAPPDATA%\beyin-v3`. Ask before `beyin.py yakala kur`, `kapi`, `bridge`, `launcher` (they write global configs). Removal: `docs/logs/trialBrainInstallLog.md`.
- `%LOCALAPPDATA%\brain\`: only data that can be lost without harm (index, cache, logs, machine paths). Anything worth keeping goes in the brain (K6).

## Rules
- Reply in the language the user writes in (usually Turkish; the user's English is limited, so explain simply).
- All names in **English camelCase**. No special characters, never emoji. Tool-mandated names (`AGENTS.md`, `CLAUDE.md`, `.claude/` ...) are the only exceptions.
- Dates `YYYY-MM-DD`, times 24h `HH:mm`. No other date format anywhere.
- Token efficiency is a core requirement: keep generated instructions and injected context short.
- Simplicity first: MVP, add features only for real needs. Prefer Python standard library.
- Portable (K12): nothing tied to this one computer; every path is a parameter or comes from the environment, with an overridable default. Moving to another PC should take one command. Other operating systems only when worth the cost.
- No residue: anything written outside the brain/brainDev folders must be documented and reversible. Use `tools/snapshot.ps1` to verify.
- Commit and push brainDev (origin main) on your own, regularly: after each finished, tested piece of work (user, 2026-12-17).
- Ask before anything else outward-facing (new GitHub repos, other pushes, server access) or touching global configs.
- Git: no `Co-Authored-By` or other AI attribution lines in commits or PRs (may be enabled later).
- Private project, never published (K14): code may be copied verbatim from other projects; no license files, copyright lines or attributions in the repo.
- Keep `docs/design.md` (decisions, roadmap, open questions) up to date when decisions change.

## Testing
- Real agent tests (`claude -p`, `codex exec`, `agy -p`) in test brains `<brainDev parent>\testBrainNight*`, `trialBrain` or `brain` (K15), never `%TEMP%` (`CLAUDE.md` is not loaded there). Leave no junk: log every trace; removal may wait until 1.0 (K15).
- Before creating a test brain, list it under "Open test traces" in `docs/sessionLog.md` and commit; remove the line once cleaned.
- Traces to clean: the test folder, `~/.claude/projects/<test folder slug>`, the test path in `~/.claude.json`, `%LOCALAPPDATA%\brain` if it did not exist before.
- Long runs: `tools/snapshot.ps1` at start and end; explain or clean every difference.
- A choice that is the user's: never guess; write it down as a question, skip that part, go on.

## Docs
- `README.md` is the project's front page; keep it current and organized as a task, not an afterthought. Anyone (or any agent) must learn from it alone: what brain does and does not do, how it works, the file structure, every command, and links to the docs. Update it in the same commit as any change to behaviour, commands, structure or scope.
- Add a short entry to `docs/sessionLog.md` per session.
