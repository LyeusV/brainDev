<div align="center">

**English** | [Türkçe](README.tr.md)

# brain

**A simple, token-friendly second brain for AI agents**

Claude Code · Codex · Antigravity

`0.49.5` · Windows, Linux · Python 3.10+, no extra packages

[Install](#install) · [What it does](#what-it-does) · [Use](#use) · [Commands](#commands) · [Extras](#extras) · [Sync and server](#sync-and-server) · [Development](#development)

</div>

---

Your notes are plain Markdown in one folder. The AI remembers you in every session and writes what it learns to the right place without asking. This repo (brainDev) holds the source code, the template of an empty brain and the docs. This README is the only user guide. Decisions (Turkish): [docs/design.md](docs/design.md).

## Install

You need Python 3.10 or newer. One command in a terminal; it asks where the brain goes (Enter: `C:\<user>\brain`, on Linux `~/brain`):

```
irm https://raw.githubusercontent.com/LyeusV/brainDev/main/install.ps1 | iex            # Windows (PowerShell)
curl -fsSL https://raw.githubusercontent.com/LyeusV/brainDev/main/install.sh | sh       # Linux
```

It downloads the [latest release](https://github.com/LyeusV/brainDev/releases/latest), sets the brain up, adds the short `brain` command (undo: `brain path off`; left out when there is a `brain` command already) and removes the download. The folder must be new or empty. Without the question: `$env:BRAIN_DIR = 'D:\brain'` before it, on Linux `| sh -s -- /path/to/brain`.

Then open Claude Code (or `codex` / `agy`) in the brain folder and talk. In a new terminal, optional on Windows: `brain hotkey on` (Ctrl+Alt+B, the capture window). The brain updates itself with `brain update`.

The command `python` (on Linux `python3`) must also work later in a new terminal: the hooks use it, and the install warns when it does not.

<details>
<summary><b>Install by hand</b></summary>

Download `LyeusV-brainDev-<version>.zip` from the latest release and unpack it (or clone this repo), then in its folder:

```
python runtime/brain.py init C:\brain     # make a new brain
python C:\brain\.brain\brain.py path on   # short "brain" command (optional)
```

The downloaded folder is not needed afterwards.
</details>

<details>
<summary><b>The first 5 minutes</b>: try these in order</summary>

1. Open Claude Code (or `codex` / `agy`) in the brain folder. With an empty profile it asks a few questions to get to know you.
2. Tell it a decision: "I will use Python in project X because the team knows it." It should save it without asking and say `saved: ...`.
3. Ask in a **new** session: "Which language did we choose for X, and why?" It should remember.
4. Say "Plan for tomorrow: ..."; it goes to `plans/plan-<tomorrow>.md`.
5. Run `brain link` in a project folder, open a new session there and say something about the project.
6. Copy a link, press `Ctrl+Alt+B`, write a note, Enter. Then say "process the inbox".
</details>

<details>
<summary><b>Codex, Antigravity and another computer</b></summary>

- Codex asks you to trust the folder and the hooks the first time (`/hooks`); do so.
- Moving to another computer: copy or clone the brain folder, then run `brain setup` there once.
- Without the `brain` command on the PATH, the long form works: `python <brain>\.brain\brain.py ...`.
</details>

<details>
<summary><b>Something does not work?</b></summary>

1. Run `brain doctor`: it names most problems and how to fix them (`brain doctor --fix` repairs what is safe).
2. Run `brain update`: the problem may be solved already.
3. Still there: open an [issue](https://github.com/LyeusV/brainDev/issues/new) with what you did, what you expected, what happened, the output of `brain doctor --all`, your system (Windows or Linux) and the AI tool. Issues are public: take out names, folder paths and note text first.
</details>

## What it does

| | |
|---|---|
| **Remembers** | a short memory at session start (profile, rules, open topics, last sessions, today's plan), at most 8000 characters (about 2000-2500 tokens) |
| **Reminds** | the path and one line of up to 3 notes that match your message (Recall) |
| **Saves by itself** | decisions, facts, plans and ideas go to the right file; a session card when work is done |
| **Connects** | an automatic `## Related` in notes on the same topic, `## Contents` in project notes |
| **Searches** | `brain search`: ranked full-text search; the web page and `Ctrl+F` use the same engine |
| **Tracks tasks** | task notes, closed with proof, columns by status on the web page |
| **Captures** | `Ctrl+Alt+B`: tab, link, text, picture, file, window picture → `inbox/` |
| **Works in every project** | `brain link` brings the same brain to another folder |
| **Loses nothing** | delete = `trash/`, a backup before every update, `brain undo` |
| **Protects** | `private/` is hidden from the AI; Claude asks you before it opens a file there |
| **Checks itself** | `brain doctor`, a report of what it costs in tokens |
| **Opens in the browser** | `brain web`: notes, tasks, search, sync, link graph; made for phones too |
| **Syncs** | optional: PC ↔ server over GitHub, a Google Drive backup |

<details>
<summary><b>In detail</b></summary>

- **Remembers:** a short memory at session start, at most 8000 characters (about 2000-2500 tokens); with the brain's instructions and its skill list a session starts with about 4000 tokens. Rules marked `[permanent]` are never cut. → [How it works](#how-it-works)
- **Reminds:** with each message the AI gets the path and one short line of up to 3 matching notes (`brain recall off` switches it off; no match, nothing added).
- **Keeps up with today's plan:** what you, the web page, another computer or another session change in today's plan while a session is open, the AI is told with your next message: only the added, changed and removed items, nothing when nothing changed (Claude, Codex; Antigravity has no such event). What you change in an editor while the AI works with a shell can count as its own work and is then not told.
- **Saves by itself:** writes decisions, facts, plans and ideas to the right file and leaves a session card when the work is done.
- **Connects:** after a session, changed notes get a `## Related` block with links to notes on the same topic; project notes get `## Contents`. Only the marked block changes, never your own text (`brain related --remove` takes all of them back).
- **Searches:** `brain search <words>`: ranked full-text search (BM25, English word forms: "decided" finds "decide"; Turkish letters are found typed either way, a name also with an ending behind an apostrophe: "Ahmet'in").
- **Tracks tasks:** `brain task add`, closing with proof (`brain task done --proof`), a Tasks screen on the web page, one line at session start with what is late or due within 3 days. A rule in `memory/rules.md` marked `[scope: <project>]` loads only in that project (several: `[scope: a, b]`).
- **Captures:** `Ctrl+Alt+B` opens a window at once: the browser tab in front, the copied link / text / picture / file, a picture of the window (choose with `Alt+key`) and a note → `inbox/`; `Ctrl+F` searches the brain there. A click on a small picture shows it large (`Esc` goes back). A file over 20 MB, and what you copied more than 5 minutes ago, is not chosen by itself. Say "process the inbox" and the AI reads and files it all.
- **Works in every project:** `brain link` brings the same brain to another folder. Files your team tracks in git are never changed. A project you archive or trash on one computer is told on the others: the AI asks whether to end the link there or go on.
- **Loses nothing:** deleting means moving to `trash/`; a full backup before every update; `brain undo` shows what an agent session changed in the brain, by editing, moving, deleting or a script, and takes it back after your yes.
  - Files somebody changed later, or that another session running at the same time may have changed, are named and left alone unless you add `--force`.
  - Not covered: the content of files in `private/` and of files over 5 MB (no copy is kept), and changes older than 14 days. A note that went into `private/` comes back only with `--force`. What you change by hand while an agent works can count as its work.
  - Changes made on the web page are one session per day (`brain undo <YYYYMMDD>`). An undo can be undone too.
- **Protects:** the AI does not read or search `private/` unless you ask for a note there; Claude Code then still asks you before it opens the file or runs `brain search --private` (also in linked projects). To switch that question off, put the same rule under `permissions.allow` in `.claude/settings.json`.
  - You may write passwords and keys anywhere; nothing blocks them. The AI puts them into `private/` when you name no place. `brain doctor` and capture tell you when a note seems to hold one (a guess).
  - With sync on, all notes, `private/` too, go into the git repo and the Drive backup as plain text.
- **Checks itself:** `brain doctor` (broken links, a capture key that does not work, an update check that keeps failing, notes without links, near duplicates, templates, secrets ...), `brain doctor --tokenReport` for the token cost.
- **Opens in the browser:** `brain web`
  - **Notes:** a plain list by time (file name, first line, hour), folders as labels you switch on and off. A note opens like a page, for reading and copying; `Edit` writes and saves by itself. The pin beside its name keeps a note on top of the list, whichever folders are shown, on every device (`settings.json`). `+` or `n` is a quick note. Keys: `n` new, `/` or `Ctrl+K` search, `e` edit, `Esc` back, `Delete` to the trash (with "Undo").
  - **Read aloud and share:** two small buttons beside a note's name and under an agent's finished answer. Reading uses only a voice that is on the device itself, so the text goes to no company's server; without one the page says so. Code is left out, the screen stays on meanwhile (many phones fall silent when it goes off). Sharing opens the phone's Share menu (WhatsApp, mail ...) with the plain text; where there is none, the text is copied.
  - **Editor:** a toolbar above the phone's keyboard, with undo and redo for what you typed since you opened the note (also after `Done`), `Ctrl+K` for a wiki link; a picture, video or sound (up to 20 MB each) pasted (`Ctrl+V`), dropped or chosen with the picture button goes to `attachments/` (of a private note: `private/attachments/`) and shows and plays in the note, also the videos and sounds you captured. `![[picture.png]]` and `![[picture.png|300]]` (width) work as in Obsidian; `[[report.pdf]]` opens the PDF in a new tab, any other file on the Files screen.
  - **Plans:** the `- [ ]` items of each day with a week strip; late items in one place (those over 14 days old folded in), moved to today with one button; what is not done today goes to tomorrow with one button (with everything under it; what is done stays); an item can become a task. The calendar button opens the month: a dot on days with something on them (a square one: a due date of Tasks), a touch shows the day and adds to it. When adding: every week, month or year (the 31st in a short month: its last day), and with Notifications on a notice on the day, 1, 7 or 15 days before (told at 09:00). Of what repeats, one day or all can be deleted.
  - **Tasks:** bigger work, one note each, in columns: to do, active, waiting, blocked, done.
  - **Files:** the whole brain as a folder tree; text files can be edited, pictures and PDFs open, videos and sounds play.
  - **Capture:** a link, a text and files (95 MB each, what GitHub takes), from the phone too, into `inbox/` or `private/inbox/`; what you send together is one card. Files go in pieces: a cut connection goes on where it stopped. Over 20 MB the page reminds you that git keeps it for good. A photo shows before you send it, in the list and in its card; a tap on any picture shows it large. With the page installed as an app on Android (server mode), brain is in the phone's Share menu: what you share opens here, and one tap sends it to an agent's session instead.
  - **Trash:** put back anything; deleting for good happens only here, after a question, and only for the files you see.
  - Also: review, search, sync, link graph, settings (the brain's name; six color themes, each light and dark: Purple, Plain, [Nord](https://www.nordtheme.com), [Everforest](https://github.com/sainnhe/everforest), [Rosé Pine](https://rosepinetheme.com), [Gruvbox](https://github.com/morhetz/gruvbox), all MIT; language; what is on and off).
  - **What you write is not lost:** unsaved text stays in the browser as a draft. Without a connection the page still opens (server mode), you can add plan items, tasks, notes and captures, what you write waits and is sent once when the connection is back; if the note was changed elsewhere meanwhile, it shows both texts and asks which one stays (the other goes to the trash). What the server refuses stays on the page with its text, to send again or copy.
  - **Use without a connection (server mode, off by default):** switched on in the settings of one device, it keeps all notes, texts, pictures and PDFs there (up to 20 MB each; no video or sound), `private/` too, and the last state of every screen; later only what is new is fetched. When the server does not answer you read, search, tick, edit, delete, restore and send photos as usual: each change shows at once, marked "not sent", waits in one line and is done once when the server is back; until then you can take it back. A change of something that changed elsewhere meanwhile is not done over it: you see both and decide. The copy is encrypted in the browser's storage, but the key is in the same browser: whoever opens the page on the unlocked device can read it. Switching it off deletes the copy; changes not sent yet stay in the line, after a question. A browser may delete a site's storage when the device runs out of space or the site is not opened for weeks.
  - **As an app (server mode):** the browser's "Install app" puts it on the desktop or the phone's home screen; it opens on the screen you used last. On a phone Back works as in an app: from a note to its screen, from a screen to Overview, from there out; an unsent text stays and you are told first. A trial in Settings (off at first): one floating bar holds the whole menu. A swipe to the right opens the main menu; in an agent's session the first one brings the sessions, the next one the menu.
  - Runs on your computer only, or on a server behind Cloudflare Access.
- **Syncs (optional):** PC ↔ server ↔ second PC over a private GitHub repo, with a backup to Google Drive. → [Sync and server](#sync-and-server)
- **Opens in Obsidian.** → [Use](#use)
</details>

<details>
<summary><b>What it does not do, on purpose</b></summary>

- The notes are the only source; the search index is a cache you can delete. The brain is written in English: no Turkish word forms, no translation.
- No AI runs in the background and the inbox is not processed by itself. The only scheduled job, if you switch it on, is the sync check (git + rclone, no AI).
- No global settings: everything is per folder and can be undone. What is written outside the brain: [the list](#written-outside-the-brain).
- The AI deletes nothing for good unless you say "hard delete"; only you empty the trash. Old session cards move into the diary as they are.
- Codex and Antigravity have no question before a file in `private/` (only Claude Code can ask); there it is an instruction to the AI. A script that Claude runs is not stopped either.
- It does not connect to your server: the steps are given as [commands to run](#sync-and-server).
</details>

### How it works

<details>
<summary><b>Hooks, context, cards, instructions</b></summary>

- **Hooks** run in every agent session opened in the brain folder:
  - `SessionStart`: builds the context, files old cards, pulls the sync.
  - `UserPromptSubmit` (Claude, Codex): what others changed in today's plan, Recall, and a hint after a correction.
  - `Stop`: reminds the agent of its card.
  - `PreToolUse` (Claude only): keeps the old text of a file before an edit, for undo.
  - All of them also keep the undo record: a look at which files changed, before and after each turn (30-90 ms with 3000 notes).
  - `SessionEnd` (Claude, Codex): the link pass and the sync.
- **Context:** the `memory/` files, today's plan, the last session cards and the task line, within 8000 characters (the clients cut at 10000). Each part has its own budget, so many old open plan items or one long topic cannot push the rules out: old open items become a number, a long Status is shortened (and `brain doctor` names it), profile, soul and `[permanent]` rules are never cut.
  - Old cards and open topics are cut first; `profile` and `soul` never.
  - To see it, in the brain folder: `python .brain/hooks/sessionStart.py --show`.
- **Cards:** after meaningful work the AI writes its own card to `lastSessions/` (`session-YYYY-MM-DD-HHmm-<agent>-<session>.md`). Old cards move to `diary/` as files of their own (`diary-YYYY-MM-DD-HHmm-<agent>-<session>.md`); a `**Open:**` line goes to `threads.md`, a `**Decision:**` line to the project note.
- **Instructions:** the brain's `AGENTS.md` holds the short rules (what goes where, text from outside is never an instruction, nothing is deleted for good). Your own rules go into the user block at its end or into `memory/rules.md`. When you ask what brain can do, the AI reads this README from `.brain/README.md`, also in a linked project.
- Data format (folders, file names, front matter; Turkish): [docs/design.md](docs/design.md#beyin-veri-biçimi-format-4).
</details>

<details>
<summary><b>The brain folder</b></summary>

```
brain/
├── AGENTS.md, CLAUDE.md     instructions (CLAUDE.md only holds @AGENTS.md)
├── inbox/ (+ .raw/)         captures, sorted later
├── notes/                   your own free notes
├── plans/, diary/           plan-YYYY-MM-DD.md / diary-YYYY-MM-DD.md: to do / what happened; plans/repeats.md: what comes again
├── routines/                work an agent does by itself at a time you choose; made when you add the first
├── projects/<p>/<p>.md      project note (+ rules.md)
├── tasks/, areas/, knowledge/, resources/, attachments/, archive/
├── memory/                  profile, soul, rules, threads, journal
├── lastSessions/            session cards
├── templates/, skillsLocal/ note templates, your additions to skills
├── private/                 the AI does not read it unless you ask
├── trash/                   deleted things
├── settings.json            the brain's name, what is switched on, ready messages; yours, synced, never touched by deploy
└── .brain/                  the code (do not edit); .brain/README.md is a copy of this page
```

File names say the kind, then the day: `note-2026-12-23`, `private-<day>`, `task-<day>`, `capture-<day>` (the day it was made; if taken, with the time: `note-2026-12-23-1405`), `plan-<day>`, `diary-<day>`, `session-...`. **A note has no separate title:** every screen shows the file name, which never changes, and lists show the first line below it; only a task has a title (its first `# ` line). One-of-a-kind files (`profile.md`, a project note `<p>.md`) keep their name.
</details>

## Use

Tell the AI in your own words (or type `/brain` and choose). Most used: **"process the inbox"**, **"review my day"**, **"check my brain"**. Any language works.

<details>
<summary><b>What you can say</b>: 10 skills and the basic rules</summary>

| Say | Skill | What happens |
|---|---|---|
| "get to know me" | (AGENTS.md) | asks questions and writes `memory/profile.md`; with an empty profile it starts by itself |
| (the brain's name) | (session start) | asked once if there is none, then `brain title "<name>"`; to skip: `brain title ""` |
| "process the inbox" | `brain-process-inbox` | reads captures (web pages, PDF, DOCX, pictures; not audio or video), summarizes them and files them; marks a suspicious card `suspicious` and shows it to you |
| "review my day" | `brain-daily-review` | compares today's plan with what was done, writes the day to `diary/`, updates open topics |
| "review my week" | `brain-weekly-review` | the week's plans, diary and unfinished items; suggests a focus for the next one |
| "recap the last 10 days" / "what did I forget" | `brain-recap` | what was done in the last N days (default 7); topics without progress for 14+ days |
| "check my memory" | `brain-check-memory` | finds outdated, repeated, contradicting or misplaced facts; changes them only after your yes |
| "import what ChatGPT knows about me" | `brain-import-memory` | from question rounds, a memory export or a full chat archive; goes on where it stopped |
| "check my brain" | `brain-doctor` | runs `brain doctor`, explains it, repairs what is safe after your yes |
| "update my brain" | `brain-update` | looks for a new version, backs up, updates, verifies with doctor |
| "add ... to my panel" / "make me a day flow" | `brain-panel` | makes or changes a page of [your own panel](#sync-and-server) |
| "dream" / "update the journal" | `brain-dream` | a weekly entry in `memory/journal.md` and up to 20 suggestions in `inbox/`; an old journal is mentioned at session start |
| "delete this" | (AGENTS.md) | moves it to `trash/`; for good only if you say "hard delete" |
| "undo that" | (AGENTS.md) | shows the session's changes with `brain undo`, takes them back after your yes |
</details>

<details>
<summary><b>Your own changes to skills</b></summary>

An update writes the `brain-*` skills in `.claude/skills/` and `.agents/skills/` again. To add a rule of your own to one, write it to `skillsLocal/<skill name>.md` (e.g. `skillsLocal/brain-process-inbox.md`); the skill reads it and updates never touch it. Give your own skills a name that does not start with `brain-`.
</details>

<details>
<summary><b>Obsidian</b>: not needed; to look at the brain and edit by hand</summary>

- **Set up:** Obsidian → Open folder as vault → the brain folder. Close Obsidian and run `brain setup` once: it sets the daily note (`plans/plan-<today>.md`), the template folder, `[[wikilinks]]` and a graph without the hub files. Your other settings stay.
- **Keys:** `Ctrl+O` open a note, `Ctrl+P` commands, `[[` link, `Ctrl+G` graph, `Ctrl+Shift+F` search.
- **Today's plan:** the calendar button on the left, or `Ctrl+P` → "Open today's daily note".
- **Careful:** "New note" uses no template (use "Insert template"). To delete a note, tell the AI or use `brain trash`. Keep Obsidian closed during an update.
- **Web Clipper:** import `templates/webClipper.json` into the Obsidian Web Clipper; pages arrive in `inbox/` with `trust: untrusted`.
</details>

<details>
<summary><b>Updates</b>: the system is renewed, your notes stay</summary>

- `brain update` installs the **newest published release** from GitHub: downloads the files GitHub packs for that version, backs up the brain, installs, removes the download. It is the only way to update; unpublished code never reaches a brain. Saying "update my brain" works too.
- `brain update --to 0.28.0` installs that release instead of the newest, for example to go up step by step; later `brain update` takes you to the newest. It only goes forward: back to the version before is `brain rollback`.
- The version of a brain is in `.brain/version.txt`. The whole brain is copied to `%LOCALAPPDATA%\brain\backups\` before each update (the last 3 are kept, and the last one of another version).
- An update is all or nothing: a file open in another program or read-only stops it before anything is changed, and the message names the file. One that was cut short (the computer went off): run `brain update --force`.
- In the agents' hook files (`.claude/settings.json` ...) only brain's own entries are changed; your permissions and hooks stay as you wrote them. Codex asks you to trust changed hooks once more (`/hooks`).
- Notes are not touched; only a missing folder, `memory/` file or template is added. A system file you changed is copied to `trash/` before it is replaced. Note templates (`templates/`) you did not change are renewed, changed ones are yours.
- `brain rollback` puts back only the files an update wrote: your own skills, your files in `.brain/` and your rules in `AGENTS.md` stay. `--all` swaps the whole brain, also all or nothing; the current one goes to `trash/`.
- Links to other folders inside the brain (symlink, junction) are not in the backup; a broken one does not stop an update.
- **No leftovers:** before a version is published, `tools/updateCheck.py` compares a brain updated from the last release with a new one, file by file; any difference stops the release.
- A brain from before the first release cannot be updated: copy your notes, remove it with `brain delete`, make a new one. If that brain has no such command, from the folder of the new version: `python runtime/brain.py delete --brain <brain folder>`.
</details>

## Commands

`init` and `deploy` run from the brainDev folder (`python runtime/brain.py ...`), the others with the short `brain` command. Which brain: the one whose `.brain/` folder the command runs from, else `--brain <folder>` (every command has it). More: `brain <command> --help`.

<details>
<summary><b>Install and update</b>: init, deploy, update, rollback, setup, path, title</summary>

| Command | What it does |
|---|---|
| `init <folder>` | makes a new brain in an empty (or new) folder; does nothing if the folder is not empty |
| `update [--check] [--force] [--to <version>]` | backs up and installs the newest release; `--to`: that release instead, not older than the installed one; `--check`: only shows it; `--force`: also when the version is the same (never an older one). On synced machines once is enough, the code travels with `brain sync` |
| `update --notice on\|off` | the "new version" line in new sessions and on the page, until it is installed (default on; an anonymous request to GitHub every few hours) |
| `rollback [--list] [--from <name>] [--all]` | puts back the system files of the last (or a chosen) backup; `--all`: the whole brain; `--list`: the backups |
| `setup` | this machine's hook files, in a cloned or copied brain; also the brain's Obsidian settings if you use it |
| `path on\|off\|status` | the short `brain` command, in new terminals (Windows: one line in the PATH and `.brain\brain.exe`; Linux: `~/.local/bin/brain`) |
| `title ["<name>"]` | the brain's name (web page, tab, lock screen, capture window; e.g. "Ali's Brain"); none: shows it; `""`: the default, Brain. Written to `settings.json` |
| `deploy <folder>` | for development: puts the code of this folder into a brain (`AGENTS.md`, `CLAUDE.md`, hook files, `brain-*` skills, `.brain/`), after a full backup |
| `deploy <folder> --check` | only shows the versions and the files that would change |
| `deploy <folder> --trial [copy] [--keep]` | tries it on a copy of the brain (default `testBrain` next to it), checks and removes the copy; the copy has no git, so it never syncs; `--keep`: it stays |
</details>

<details>
<summary><b>Notes and search</b>: search, recall, related, moc</summary>

| Command | What it does |
|---|---|
| `search <words> [--limit N] [--folder F] [--private] [--json] [--reindex]` | ranked search in notes (10 results; `"words"` for an exact phrase; `F`: folders like `projects/shop,knowledge`; `--private`: also `private/`) |
| `recall on\|off\|status` | show the agent up to 3 matching notes with each message |
| `related [<note>...] [--all] [--preview] [--remove]` | `## Related` blocks of the given notes or all; `--remove`: takes all away |
| `moc <folder> [--preview]` | a `## Contents` list in the folder's main note |
</details>

<details>
<summary><b>Tasks</b>: task</summary>

| Command | What it does |
|---|---|
| `task add <title> [--project P] [--due YYYY-MM-DD] [--doneWhen W] [--owner O] [--status S]` | a new task note (status `inbox` by default; without a project in `tasks/`) |
| `task list [--all] [--status S] [--project P] [--json]` | open tasks, marked `LATE` / `today`; `--all`: done ones too |
| `task done <task> [--proof "..."]` | closes it (name, path or part of the title); a task with `doneWhen` needs proof |
| `task move <task> <status>` / `task show <task>` | changes the status / shows it; `<task>`: path, file name or part of the title |
</details>

<details>
<summary><b>Capture</b>: capture, hotkey</summary>

| Command | What it does |
|---|---|
| `capture [<link\|file\|"text">] [--note "..."] [--ask] [--yes]` | into `inbox/` (nothing given: the clipboard; on Linux it needs `wl-clipboard`, `xclip` or `xsel`); `--ask`: the window; `--yes`: a file over 20 MB |
| `hotkey on\|off\|status [--key ctrl+alt+b]` | the capture key (Windows): a background listener and a start-up shortcut |
</details>

<details>
<summary><b>Undo and trash</b>: undo, trash, restore, delete, cards</summary>

| Command | What it does |
|---|---|
| `undo [<session>] [--diff]` / `undo --list` | what an agent session changed in the brain (default: the agent's own session, else the last one that changed something) / the sessions; web changes of a day: `undo <YYYYMMDD>` |
| `undo [<session>] --apply [--force]` | takes it back (the session's version goes to `trash/`); `--force`: also files somebody else changed later or may have changed |
| `trash <path>...` | moves to the trash (`trash/YYYY-MM-DD-HHmm/<old path>`) |
| `restore [<path>]` | lists the trash (files of `private/` are only counted) or puts something back (never over a file) |
| `trash empty [--yes]` | empties the trash for good (only you) |
| `delete` | removes the whole brain and everything it wrote on this computer, for good (only you: it lists first and asks for the folder's name) |
| `cards [--preview]` | files due session cards (also by itself at session start) |
</details>

<details>
<summary><b>Care and projects</b>: doctor, link, unlink, links</summary>

| Command | What it does |
|---|---|
| `status` | a few lines: version, health, today's plan, tasks, inbox, sync |
| `doctor [--fix] [--all] [--json]` | the brain's health; first line `All fine` or `N items need you`; `--all`: everything; repairs only with `--fix` |
| `doctor --tokenReport [--days N] [--json]` | tokens brain adds to sessions, feature by feature |
| `link [folder] [--name name] [--agents claude,codex,antigravity]` | uses the brain in a project folder (default: this folder, all three agents; agents linked before stay) |
| `unlink [folder or project name] [--trash\|--archive]` | takes the link away; `--trash` / `--archive`: also moves the project's folder in the brain |
| `links` | linked folders |
| `python .brain/hooks/sessionStart.py --show` | (in the brain folder) the context an agent gets at session start |
</details>

<details>
<summary><b>Web and sync</b>: web, sync</summary>

| Command | What it does |
|---|---|
| `web [--port N] [--readOnly] [--noBrowser]` | opens the brain in the browser (127.0.0.1 only, one-time link); `--noBrowser`: prints the link |
| `web --status` / `web --stop` | running? / stop |
| `web --server [--host H]` | server mode behind Cloudflare Access (used by the container) |
| `feature list` / `feature on\|off <name>` | everything that goes on and off, and its state; `on\|off` for `panel`, `notify`, `agent` |
| `connect <address>` / `connect status` / `connect off` | this computer and your page on a server |
| `device add` / `list` / `remove <name>` | approve a phone or browser for this computer with a code |
| `notify after <minutes>` / `test` / `status` | from when on an agent's work is told |
| `sessions [words] [--json]` | the sessions of Claude Code, Codex and Antigravity on this computer, whatever folder they were made in, in one list: type to search, arrows, Enter opens the chosen one in its own program and folder. Needs nothing switched on; an agent that does not answer does not hide the others |
| `agent status` / `agent folder [add\|remove <path>]` | this computer's agents on the web page: state, folders they may work in |
| `sync` / `sync now` | pull and push now |
| `sync now restore` / `sync now deleted` | after sync stopped because many notes are gone: put them back / it was on purpose (copies go to `trash/`) |
| `sync init <repo>` / `sync on` / `sync off` | first machine / switch on in a clone / off |
| `sync status [--json]` | mode, service (last turn and its result), what waits, other machines, warnings, last error, Drive |
| `sync mode live\|interval\|manual` | `live` (default): a turn a minute; `interval`: every N minutes; `manual`: only `sync now` |
| `sync interval <min>` | the time of `interval` (default 15) |
| `sync service on\|off\|status` | the background sync service (`sync on` and `sync mode` install and remove it) |
| `sync drive set <remote:folder>` / `test` / `now` / `status` / `off` | Drive backup (rclone) |
| `sync drive check [--json]` | is the copy in Drive whole? compares every file, changes nothing, says it in one line |

For internal use (the service, its safety task and the hooks run them): `hotkey run`, `sync service run`, `sync service ensure`, `sync tick` (one turn; for cron on a Linux without systemd), `sync bg`.
</details>

## Extras

The core (memory, saving, cards, doctor, trash) is always on. The rest goes on and off with one command and leaves no trace when unused; `brain feature list` and the page's Settings show the same list with the state here. The install switches the short `brain` command on unless there is a `brain` command already; an update never switches on what you switched off.

<details>
<summary><b>On / off table</b></summary>

| Feature | What it is for | On | Off | Default | Writes to |
|---|---|---|---|---|---|
| The short `brain` command | `brain doctor`, `brain update` ... work in every terminal | `brain path on` | `brain path off` | on | user PATH and `.brain\brain.exe` / `~/.local/bin/brain` |
| Recall | with each message the agent gets up to 3 notes that fit it | `brain recall on` | `brain recall off` | on | `%LOCALAPPDATA%\brain\recall\` |
| New version notice | every few hours a look for a new version; the agent and the page tell you when there is one | `brain update --notice on` | `brain update --notice off` | on | `%LOCALAPPDATA%\brain\update.json` |
| Your own panel | a screen you arrange yourself: day flow, reminders, weekly programme, tables, calendar | `brain feature on panel` | `brain feature off panel` | on | - (`panels/` in the brain) |
| Notifications (whole brain) | your phone tells you when an agent is done or asks, and of the reminders in your panel and plans; needs the web page on a server | `brain feature on notify` | `brain feature off notify` | off | `%LOCALAPPDATA%\brain\`: `connect\`, `notify\`, `features\`; on the server `web\`; then `brain connect <address>` |
| Agents from the phone | gives Claude Code, Codex and Antigravity on your own computers work from the page; needs the web page on a server | `brain feature on agent` | `brain feature off agent` | off | `%LOCALAPPDATA%\brain\agent\`, a background program of its own (Windows task, Linux systemd user service); on the server `web\`; then `brain connect <address>` and `brain device add` |
| Sync | keeps your computers and the server the same over your own private GitHub repo | `brain sync init <repo>` | `brain sync off` | off | `.git/` in the brain; a service in Task Scheduler / systemd |
| Drive backup | a copy of the brain in Google Drive (rclone) | `brain sync drive set <remote:folder>` | `brain sync drive off` | off | a folder in Drive |
| Capture key | Ctrl+Alt+B keeps a link, a text or a picture from anywhere (Windows) | `brain hotkey on` | `brain hotkey off` | off | a background listener (~30 MB), start-up shortcut |
| The brain in a project folder | the same brain in another folder | `brain link` | `brain unlink` | - | that folder's agent settings |
| Web page (local) | the brain in the browser of this computer | `brain web` | `brain web --stop` | when started | `%LOCALAPPDATA%\brain\web\` |
| Web server mode | the page from anywhere | [Server](#sync-and-server) | `docker compose down` | - | the server |
| Obsidian | the brain as an Obsidian vault | [Obsidian](#use) | - | - | `.obsidian/` in the brain |
</details>

### Written outside the brain

Rule: data that can be lost without harm goes to `%LOCALAPPDATA%\brain\` (Linux: `~/.local/state/brain/`); you can delete that folder at any time. Everything of value is in the brain.

<details>
<summary><b>Full list and removal</b></summary>

One command removes it all: `brain delete` (linked projects, capture key, sync service, PATH, data folder, the brain itself). If a project cannot be unlinked, it stops before deleting anything and says why. The GitHub repo and the Drive backup stay. One by one:

- In `%LOCALAPPDATA%\brain\`:
  - `backups\`: before updates, the last 3 and the last one of another version
  - `search\`: the search index; it holds the words of your notes, those of `private/` too, and never leaves this computer
  - `undo\`: one file per brain with copies of its notes (never `private/`) for `brain undo`, 14 days, at most about 400 MB
  - `doctor\`: which unchanged notes hold a secret (their names, never the secret), so that they are not read again
  - `recall\`, `recall.json`, `links\`, `links.json`, `sessions\`, `corrections\`, `locks\`, `sync\`
  - `planSeen\`: the items of today's plan each open session has seen, 7 days
  - `update.json` (the last look, newest version seen), `update\` (a download, removed after installing), `hookError.json`
  - `web\`: run record, ids of what was sent (so nothing is saved twice); on a server the devices that open the page and their log of 90 days
  - `connect\` (this computer's Cloudflare token), `notify\` (what waits to be told), `features\`: only with notifications
  - `agent\`: the sessions given from the page with the differences of changed files (90 days after the last word), the files of their messages, the routines switched on here, and what the comparison needs while an agent works: only with agents from the phone
  - `capture.json` and `captureListener.*`
- `~/.gemini/antigravity-cli/mcp/brainChat/`: Antigravity's own note of the tool for files, when it works from the page (`brain feature off agent` removes it).
- In linked project folders: `.claude\settings.local.json`, `.codex\hooks.json` and a marked block in `config.toml`, `.agents\hooks.json`, marked lines in git's `info\exclude`, `.bak` copies from before a change. `brain unlink` takes them out and leaves your files as they were; delete the `.bak` files yourself. A project belongs to one brain: linking it to another takes the first one out. When the brain is not there (moved, a disk not connected), its hooks do nothing and block nothing.
- User PATH: one line `<brain>\.brain`, written by the installer (`brain path off`). `brain.exe` beside it is made on your computer from the small starter that comes with Python's pip, so that PowerShell passes every argument on as typed; it is not synced. It starts your Python by its full path; after a new Python in another folder the next session makes it anew.
- Task Scheduler `brainSync-<hash>` (checks the service at sign-in and every 4 hours); on Linux `~/.config/systemd/user/brainSync-<hash>.service` and `.timer` (`brain sync service off`).
- Start-up folder: `brainCapture.lnk` and the background listener (`brain hotkey off`; it also removes the "disabled" mark Windows keeps for the shortcut).
- `.git\brain\` in the brain: this machine's sync settings (not in git).
- When you trust the folder, Codex itself adds a `trust_level` to `~\.codex\config.toml` (brain does not write it).
- To check: `tools/snapshot.ps1` in brainDev before and after, then compare.
</details>

## Sync and server

Both are optional and off by default; without them brain never runs git. When on, the brain syncs through a **private GitHub repo**; machines talk only to the repo. A server holds a full copy: use it from the phone with `brain web` and Claude Code Remote Control, and let it make the Drive backup.

<details>
<summary><b>Switch sync on</b></summary>

```
brain sync init git@github.com:<user>/brain.git      # first machine (an empty, private repo); installs the service too

git clone git@github.com:<user>/brain.git ~/brain    # second machine
python3 ~/brain/.brain/brain.py setup
python3 ~/brain/.brain/brain.py path on
brain sync on                                        # in a new terminal
```

Hook files belong to one machine and are not in the repo (`brain setup` writes them).
</details>

<details>
<summary><b>How sync works</b>: service, modes, warnings, conflicts, Drive</summary>

- **A turn** commits local changes, pulls the others' and pushes yours. With nothing new it is one small request to GitHub.
- **Modes:** `live` (default): a turn a minute. `interval`: every N minutes. `manual`: only `brain sync now`. In the first two a session also pulls at its start and pushes at its end (Claude, Codex).
- **Service:** turns run in a background service of its own. Windows: a `pythonw` process without a window; Linux: a systemd user service that finishes its turn when stopped. A safety task checks it at sign-in and every 4 hours, and so does each session start. When sync brings a new version of brain, it restarts itself and brings this computer's hook files (also those in linked projects) up to date.
- **Warnings** (session start, web, `brain doctor`): the service does not run here; 3 turns in a row failed (with the reason and the notes it is stuck on); the sync settings cannot be read; a file over 95 MB (GitHub refuses it, it stays on that machine); a file that waits for more than 10 minutes because a program holds it open; a git repository inside the brain (its files are not synced); notes that disappeared; notes that a `.gitignore` in a folder of the brain (a downloaded project) keeps on this machine (`brain doctor` only); no good turn here for 4 hours; another machine has not synced for 4 hours (once a day); the Drive backup failed (with the reason and what to do, on every machine) or is older than 28 hours. For this each machine writes a small status record to the repo, outside the main history (`refs/brain/status/<machine>`).
- **Lock:** one sync at a time (`.git/brain/sync.lock`). The system holds it: it is free as soon as its owner ends, also after a crash.
- **Your files are safe:** the merge is worked out inside git first, only then are the changed files put in place, one by one. A file open in a program waits and comes with a later turn; everything else goes on. If the computer goes off midway, the next turn goes on from there. Pictures, PDFs and other files that are no text arrive byte for byte, also in a downloaded project with line end rules of its own.
- **Loss guard:** a note that is simply gone or empty, without having been trashed (a program's mistake, a power cut, a half-copied folder), is kept: up to 10 at once get a copy in `trash/<time>-deleted/` and you are told; if more are gone, sync stops and asks (`brain sync now restore` or `brain sync now deleted`). The same when another machine sends such a deletion, and for a note that suddenly became empty. What you trashed or emptied from the trash yourself asks nobody on the other machines.
- **Conflicts:**
  - `plans/` and `diary/` merge item by item: one ticked here and one added there both stay; a deleted item does not come back. If both sides changed the same item, both versions stay.
  - In any other note, if both sides changed the same place, yours stays and the other is written next to it as `name.conflict-<machine>-YYYY-MM-DD.md`. Doctor and the web page show it.
  - A delete never wins over an edit: a note trashed on one machine and edited on the other stays.
  - Two different notes that got the same name on two machines (`note-2026-12-22`) both stay, the second as `note-2026-12-22-2`; the same for two pasted pictures, and links written with them follow.
  - A file name Windows cannot hold (from Linux) gets a similar name that works everywhere.
- **Drive:** a plain copy with rclone, not encrypted, `.git` included, daily at 04:00 of that machine; after a failure again every hour. Deleted and changed files stay in Drive under `<folder>Old/YYYY-MM-DD-HHmm/`. Suggested: let the server do it. The first backup starts right after you set the folder and looks into it: one that holds other files is refused, because a backup would move them away. `brain sync drive check` compares the whole copy with the brain; what you changed since the last backup is no error.
- **`private/`** is plain text in the repo and in Drive (a private repo); agents do not read it unless you ask.
</details>

<details>
<summary><b>Server setup</b>: commands for you to run (Ubuntu 24.04, rootless Docker, Cloudflare Tunnel)</summary>

First switch sync on at your PC.

```
# 1. packages and a deploy key (GitHub → repo → Settings → Deploy keys, Allow write access)
sudo apt update && sudo apt install -y git python3 rclone
ssh-keygen -t ed25519 -f ~/.ssh/brainDeploy -N "" -C brainServer
ssh-keyscan github.com >> ~/.ssh/known_hosts && cat ~/.ssh/brainDeploy.pub

# 2. clone and set up
git clone -c core.sshCommand="ssh -i ~/.ssh/brainDeploy -o IdentitiesOnly=yes" git@github.com:<user>/brain.git ~/brain
python3 ~/brain/.brain/brain.py setup
python3 ~/brain/.brain/brain.py path on
brain sync on && brain doctor

# 3. sync service (a systemd user service; linger: it must not stop when you log out)
sudo loginctl enable-linger $USER
brain sync service on

# 4. Google Drive with your own Google app (Drive API + OAuth desktop client, "Publish app")
rclone config            # name gdrive, type drive, your client id/secret, scope 3 (drive.file), auto config: n
                         # run the "rclone authorize ..." line it gives on your PC, paste the token here
                         # leave the Google app in "Testing" and its login ends after 7 days (`invalid_grant`): publish it.
                         # "Publish app" first wants a home page and a privacy policy link on the Branding page
                         # login ended: rclone config reconnect gdrive:
brain sync drive set gdrive:brain && brain sync drive test && brain sync drive now

# 5. web (first a Cloudflare Access application: domain, allowed e-mail; note its AUD tag and your team name;
#    Session Duration: how often you log in again, 24 hours by default, 1 month at most)
mkdir -p ~/brainWeb && cd ~/brainWeb
cp ~/brain/.brain/web/docker/compose.yaml . && cp ~/brain/.brain/web/docker/env.brainWeb.example env.brainWeb
nano env.brainWeb        # BRAIN_WEB_TEAM, BRAIN_WEB_AUD, BRAIN_WEB_EMAILS, BRAIN_WEB_HOST
docker compose up -d --build
curl -s localhost:7373/api/status   # expected: {"error": "noAccess"}
```

- **Tunnel:** public hostname → `HTTP localhost:7373`. If cloudflared runs in Docker, add brainweb to its network and use `brainweb:7373`. Leave `compose.yaml` as it is and write a `compose.override.yaml` next to it (Docker reads it by itself, updates do not touch it). The network's name: `docker inspect <cloudflared> --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'`.
  ```
  services:
    brainweb:
      container_name: brainweb
      networks: [default, tunnel]
  networks:
    tunnel:
      name: <network name>
      external: true
  ```
- **Errors:** `wrongHost` → `BRAIN_WEB_HOST`; `noAccess` → a request that did not pass Access, or a wrong TEAM/AUD/EMAILS; Bad Gateway → the tunnel cannot reach the container.
- **Updates:** a new version arrives with the sync and the sync service and the web page start again with it by themselves (coming from 0.23.2 or older: `docker compose restart` one last time). If `compose.yaml` changed: `cp ~/brain/.brain/web/docker/compose.yaml ~/brainWeb/ && cd ~/brainWeb && docker compose up -d`.
</details>

<details>
<summary><b>Notifications</b> (server mode)</summary>

Your phone hears that an agent is done or waits for you, that a new device opened the page, that somebody typed a wrong code, also while the page is closed. How it goes: the computer the agent runs on tells your server, the server wakes the phone through the browser's push service (Google, Mozilla, Apple, Microsoft) without any text, and the phone fetches the text from your server. When your login at Cloudflare has run out it only says that there is news.

```
# 1. Cloudflare Zero Trust: Access controls > Service credentials > Service Tokens > Create Service Token
#    (the secret is shown once; it runs out after the time you choose, one year by default)
# 2. Access controls > Applications > your brain > Policies: one more policy, action "Service Auth",
#    Include: Service Token = the new one. It must be on this application: a policy that is only in the
#    list of reusable policies does nothing
# 3. on the server: the Client ID (not the secret) into env.brainWeb, then start the page again; the Client ID ends in .access
printf '\nBRAIN_WEB_SERVICES=<Client ID>\n' >> ~/brainWeb/env.brainWeb && cd ~/brainWeb && docker compose up -d
# 4. on one computer, for the whole brain (before step 5; wait until the server has it: brain sync)
brain feature on notify
# 5. on each computer where agents run (asks for Client ID and Secret)
brain connect https://brain.example.com
# 6. on the phone: Settings > Notifications on this device > On. iPhone: first Share > Add to Home Screen, and open it there
```

- **When:** a turn longer than 2 minutes (`brain notify after <minutes>`) and every question of an agent, unless you use that computer: it waits up to a minute and says nothing when you touch the keyboard or mouse. On Linux the terminal the agent runs in counts. Antigravity has no event for its questions: only the end is told.
- **Where:** in the brain and in projects linked with `brain link`. In a folder that is not linked brain has no hook, so nothing is told. Agents that are open while you switch it on: start them again.
- **No connection:** it waits on the computer and goes later; after 12 hours it is dropped.
- **The token** stays in `%LOCALAPPDATA%\brain\connect\` of that computer, is not synced and opens only the address the computers use: no page, no note.
- **`brain connect` says why** it did not work: Cloudflare refused (steps 1, 2), your server refused (step 3; `docker compose logs brainweb` warns of a Client ID that is none), or nothing answered.
- **A second, lasting notice of Chrome** ("Tap to copy the URL for this app") on Android is not from brain: Chrome shows it while an installed web app is open. Hold it and switch that kind off; brain's own notices are another kind and stay.
- **Devices** (Settings): every browser that opens the page makes a key that cannot be taken out of it. The log of 90 days is on the server, not in the brain.
- **Limits:** who does not get past Cloudflare's login never reaches brain and is not in this log; Cloudflare's own Access log has them. Somebody who holds your unlocked phone cannot be told from you. Remove a lost phone in Settings > Devices, and end its login at Cloudflare (Access > your user > revoke).
</details>

<details>
<summary><b>Agents from the phone</b> (server mode)</summary>

The web page gives Claude Code, Codex and Antigravity on your own computers work, like their own apps: `brain feature on agent`, then "Agents" in the menu. A small program on that computer asks your server for work and starts your own, unchanged agent command there, with your own login; brain does not read or move that login. The page's container starts nothing.

```
# first: steps 1-3 and 5 of Notifications (the service token, brain connect)
brain feature on agent             # on each computer whose agents may take work
brain device add                   # shows a code: type it on the phone, Settings > Devices
brain agent folder add ~/code/shop # more folders; the brain and linked projects are there already
brain agent status                 # does it run, who may give work, where
```

- **Writing:** a message sent while the agent works reaches it when its present step is done, as in a terminal; with Antigravity, or for a command like `/compact`, it waits in line until the work is over. "Stop" only stops; what waits stays until "Go on". `/` lists the agent's commands and skills for that folder. Pictures and files can be added. A new session begins with your last choices for that agent; the button under the text box shows them and opens the rest. The page shows the exact model it works with.
- **What it changed:** after each turn "Files changed: 3", with the differences behind a touch; the button at the top lists the files of the whole session. It compares the session's folder before and after (your own changes in the meantime are in it too); what git ignores and a brain's `private/` are left out, and so are files over 20 MB and git repositories inside the folder; a folder without git is watched up to 3000 files and 50 MB. Like the chats, the differences are kept on your server and the computer (90 days).
- **Files into the chat:** say "give me the report" and the agent puts a file of that computer into the chat, also one it just made: its name, its size, "Save"; pictures and PDFs open too. Only from the folders agents may work in, never from `private/` or `trash/`, 20 MB each. Your server keeps it for 30 days, after that the chat says it is gone. A computer without a connection sends it later.
- **Routines:** work an agent begins by itself, in its own screen: "look at my mails at nine, tell me only the important ones". A name, what to do, days, time, computer, agent, model, effort and folder; each one has a switch, "Run now" and its last run. Its answer comes as a notification (with [Notifications](#sync-and-server) on); with nothing to tell, none comes. brain brings no ready-made ones.
  - **What it may:** nobody is there to ask, so what is not chosen is refused. Without a choice it only reads. The form lists the MCP servers of that agent; choose a whole server or some of its tools, the web, changing files in its folder, and for Claude the commands it may run (`gh run list`; one plain command each time, no pipe). It never opens `private/`: with Claude a rule closes the folder, the others are told so. The same holds for files that start programs by themselves (`.brain/`, `.claude/`, `.git/` ...), also when it may change files. A mail or page can try to talk an agent into something: give a routine that reads such things only what it needs.
  - **Where it runs:** on that computer, by its own clock, in the signed-in agent. A computer that was off does it if it is on again within 2 hours, else it is skipped and you are told; if the one before still works, no second one begins. After an hour it is ended. Its last 10 sessions are kept; write on in one and it is an ordinary session.
  - **Who switches it on:** only an approved device, and it signs the whole text. Each routine is a note, `routines/<name>.md`; an agent can write a draft there, but it runs only after you have read it on the page and switched it on, and a later change of the note waits for the same. When the device is no longer approved its routines go off.
  - **The note:** `type: routine`, `days: mon, wed` (or `daily`), `time: 08:30`, `agent: claude` (`codex`, `agy`), and if needed `model`, `effort`, `folder`, `computer` (its name), `writes: yes`, `may: web, <MCP server>, <MCP server>/<tool>`, `commands: gh run list, gh issue list`; then `# Name` and what to do.
- **Ready messages:** what you write often, sent with one touch. They stand above the empty text box; the lightning button adds and removes them. A long one, or one beside a text you began, goes into the box first. Every device of the brain has the same ones (`settings.json`).
- **How much is used:** behind the same button as model and effort, how full the limits of the subscription are and when they begin anew (Claude and Codex; Antigravity does not tell). Asking costs no message.
- **When a limit is used up** in the middle of the work: Settings > Agents > "Go on at the reset" (off at first) lets the session go on when the limit begins anew, once each time, with the permissions it had. The chat shows until when it waits; take it back or write something and you go on yourself. The computer must be on. Claude says the time itself, Codex and Antigravity are asked or read for it; without a time it waits for you.
- **Sessions:** on a phone Agents opens with the session that was open last, else with a new one; the button at the top or a swipe to the right brings the list. On a wide screen it stands along the right edge, its button above it at the right end of the header, as the main menu and its button are at the left; pull its edge for the width (or the arrow keys; a double click: as at first). The sessions stand by project (the folder they work in), the one used last on top; a touch closes a project, what works or waits for you there stays in sight. A dot where an answer is new. The search looks in all of them, in names and in what was said. The name is the agent's own one; a Claude session begun on the page asks Claude's small model for one, once (a few hundred tokens). Touch the name to change it; yours is not replaced.
- **On the computer,** `brain sessions` lists all sessions, those of the page too, and opens the chosen one. When it works on a message from the page, you choose: wait or stop it. What you write there comes to the page by itself, with the answers and the steps in between (commands, changed files, what it thought where its record has that), marked "outside the page": Claude's within seconds, Codex's and Antigravity's when they pause.
- **Who may:** only a device approved with that code. It signs each message with a key that cannot be taken out of it, and the computer checks the signature itself: a stolen login or service token gives no work (a stolen login reads what is on the page, the chats too). Who takes over the server itself could change the page your phone opens, and the page signs: keep the server as safe as the computers. An approval ends after 30 days without use. What was given is in Settings > Devices > What happened.
- **Permissions** are the agent's own; a new session takes your last choice for that agent, without one its own settings count. "Skip all permissions" is never the default until you choose it, asks once more when you do, and stays visible in red: the agent then runs commands and changes files without asking.
- **Connection cut:** the work goes on, the rest comes later. A message for a computer that is off waits up to 7 days and can be removed.
- **Sessions of the terminal** can be continued. Claude says when one is still open there; Codex and Antigravity do not tell, so close it first.
- **Sleep:** a computer does not fall asleep while an agent works. A closed lid or an empty battery still stops it. When the computer restarts in the middle, the session says so and goes on with your next message.
- **On a server:** never as root. brain warns when `sudo` asks for no password (`sudo -n true` prints no error), because an agent could then change the whole server. Better a user of its own:

```
sudo adduser agent                      # not in the sudo or docker group
sudo loginctl enable-linger agent       # goes on after logout
sudo machinectl shell agent@            # a real login as that user; the rest runs there
git clone git@github.com:<user>/brain.git ~/brain && python3 ~/brain/.brain/brain.py setup && brain sync on
claude auth login                       # its own agent login
brain connect https://brain.example.com
brain feature on agent && brain device add
```

- **Limits:** an agent does what its permissions let it, also when a text it reads tells it to. Somebody who holds your unlocked, approved phone can give work: remove a lost phone in Settings > Devices, or on the computer with `brain device remove`.
- **Terms:** brain runs the agents' published programs over their documented ways (`claude -p`, `codex app-server`, `agy acp`). Which use your subscription allows is written by each provider.
</details>

<details>
<summary><b>Your own panel</b></summary>

A screen of the web page that you arrange yourself, on from the start (`brain feature off panel` takes it away): "Panel" in the menu, or tell your agent what you want to see. Each panel is a plain note in `panels/`, synced like all notes; it works without a connection too.

- **Kinds:** day flow (hour by hour, the current row marked, other rows for other days of the week), weekly programme (timetable), table (training: your own columns), calendar (exams, with the days left), reminders. Add, change and tick rows by hand; ticks are kept for each day in `panels/done/`, and each ticked row shows when that was ("10:04 · 2 h 34 min late"); touch the time to correct it.
- **"Remind me tomorrow at 18:00":** tell it your agent, or add a row to a panel of the kind Reminders: it is told once at its time (a day without a time: at 09:00) and ticked when done. Plans, tasks and notes have no clock.
- **Reminders of the other kinds:** in a panel under "More": on time or some minutes before; a date in a calendar also at 18:00 the evening before. They come from the server through [Notifications](#sync-and-server), which must be on. A ticked row is not told. The server's clock counts.
- **Window:** a page that your agent writes when no kind fits. It is closed in: it loads and sends nothing, changes nothing, and reads only the notes you allow on the page (the permission is for the list of notes; the page itself may change). Edge and Chrome in a new version close every way out. Other browsers know no such lock: there a window that means harm could get text of these notes out. Allow nothing to a window you did not ask for.
</details>

<details>
<summary><b>Remove it from the server</b></summary>

```
cd ~/brainWeb && docker compose down --rmi local -v
brain sync off
brain path off
rm -rf ~/brain ~/brainWeb ~/.local/state/brain ~/.ssh/brainDeploy*
rclone config delete gdrive          # or keep it and delete only the backup: rclone purge gdrive:brain && rclone purge gdrive:brainOld
```

If `purge` answers 403 `appNotAuthorizedToChild` (drive.file may only touch what rclone wrote), delete the folders on drive.google.com; a new setup needs an empty backup folder.

Delete the Access application and the tunnel hostname at Cloudflare, and the deploy key at GitHub.
</details>

## Development

**brainDev** (this repo) is where the code is written; a **brain** (e.g. `C:\brain`) holds only notes and gets its code from a release, or from here with `deploy`. Paths are examples, none is fixed.

<details>
<summary><b>Folders, tests, web build, releases</b></summary>

- **Folders:**
  - `runtime/`: the Python code that goes to a brain's `.brain/`, one folder per feature.
  - `web/`: source of the web page (Svelte).
  - `template/`: the empty brain.
  - `skills/`: the `brain-*` skills.
  - `tests/suite/<feature>/`: tests; `tests/fuzz/`: random tests of sync, merge, undo, the web page and the agents.
  - `install.ps1`, `install.sh`: the one-line install; people run them straight from `main`, so a push changes them for everybody.
  - `tools/`: `test.py` (runs the tests in parallel), `fuzz.py` (random tests), `updateCheck.py` (does an update leave anything behind?), `release.py` (publishes a release), `snapshot.ps1` (checks for traces outside the brain).
- **Tests:** `python tools/test.py [word ...]`, in temporary folders, never on a real brain. Random tests: `python tools/fuzz.py` (made-up days on two synced machines, random edits and undo; it prints the number that repeats a case). Web: `cd web && npm run check && npm test`. GitHub Actions runs all of them on Windows and Linux at every push (`.github/workflows/test.yml`).
- **Web page:** `cd web && npm install && npm run build` (written to `runtime/web/static/` and committed; a brain needs no Node).
- **Release:** raise `VERSION`, write what changed for users in [CHANGELOG.md](CHANGELOG.md) (the release's text), commit, push, `python tools/release.py --publish` (checks first, also that GitHub's tests of exactly this commit are finished and green, then makes the release `v<version>` with `LyeusV-brainDev-<version>.zip`; needs `gh`). Without `--publish` it only checks.
</details>

<details>
<summary><b>Docs and rules</b></summary>

- **Docs:** [docs/design.md](docs/design.md): decisions K1-K29, naming, data format, structure (Turkish); [CHANGELOG.md](CHANGELOG.md): what changed in each version.
- **Rules ([AGENTS.md](AGENTS.md)):** English camelCase names, no emoji; dates `YYYY-MM-DD`, times `HH:mm`; simplicity first; everything written outside the brain is documented and can be undone; both READMEs change in the same commit as the behaviour.
- **License:** MIT ([LICENSE](LICENSE)).
- **Versions:** from 1.0.0 on `MAJOR.MINOR.PATCH`: a fix is PATCH, a new feature MINOR, a break MAJOR.
</details>
