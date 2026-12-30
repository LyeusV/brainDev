# brainDev: agent instructions

Development project for **brain**, a simple, token-efficient second brain for AI agents (Claude Code, Codex, Antigravity). Full decisions: `docs/design.md`. Read it before designing or coding.

## Locations
- `C:\LyeusV\code\brainDev`: this project (source, templates, docs, tests).
- `C:\LyeusV\brain`: the user's brain, in daily use and synced. Never develop code in it; runtime arrives via `brain deploy`.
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
- Ask before anything else outward-facing (new GitHub repos, releases, repo visibility, other pushes, server access) or touching global configs.
- Git: no `Co-Authored-By` or other AI attribution lines in commits or PRs (may be enabled later).
- The repo is public (K14, user 2026-12-22): no personal data, machine or host names, secrets; no code copied from other projects without a license that allows it. New versions reach brains only as a GitHub release (`tools/release.py --publish`): publish only when the user says so.
- An update never leaves junk (K24): a brain updated from the last release must equal a new install, file by file. Changing a template or skeleton file, the data format, a setting's name or anything written outside the brain needs its cleanup or migration step, with a test, in the same version. Check: `python tools/updateCheck.py`.
- Known faults, security findings, idea lists and plans live in the brain (`projects/brainDev/`: `candidates.md`, `roadmap.md`), never in this repo. `docs/design.md` keeps decisions only (plus naming, data format, structure); keep it up to date when decisions change. The CHANGELOG and commit messages name a security fix only in general words.

## Testing
- Whole suite: `python tools/test.py` (parallel, 5-6 min on Windows; words choose files); Linux: the same in WSL on a copy in its own disk (1.5 min: the quick look while working); a test that needs a new brain or two synced machines copies them (`tests/ready.py`); both run on GitHub at each push, Windows in parts at once (`.github/workflows/test.yml`), so a release waits about 3 min. Web: `cd web && npm run check && npm test`.
- After a change in sync, merge, undo, the cards or `runtime/agent/`: `python tools/fuzz.py` too (random cases; it prints the seed that repeats one).
- Real agent tests (`claude -p`, `codex exec`, `agy -p`) in test brains `<brainDev parent>\testBrainNight*` or `brain` (K15), never `%TEMP%` (`CLAUDE.md` is not loaded there). Leave no junk: log every trace; removal may wait until 1.0 (K15).
- Before creating a test brain, list it under "Open test traces" in the session log (`projects/brainDev/sessionLog.md` in the brain, not in git; `brain sync` backs it up); remove the line once cleaned.
- Traces to clean: the test folder, `~/.claude/projects/<test folder slug>`, the test path in `~/.claude.json`, `%LOCALAPPDATA%\brain` if it did not exist before.
- Long runs: `tools/snapshot.ps1` at start and end; explain or clean every difference.
- A choice that is the user's: never guess; write it down as a question, skip that part, go on.

## Docs
- `README.md` (English, also installed into brains) and `README.tr.md` (Turkish) are the project's front page; change both together, keep them current and organized as a task, not an afterthought. Anyone (or any agent) must learn from either alone: what brain does and does not do, how it works, the file structure, every command, and links to the docs. Update both in the same commit as any change to behaviour, commands, structure or scope.
- Add a short entry per session to the session log in the brain: `projects/brainDev/sessionLog.md` (brainDev is linked to the brain; the log is not in git).
