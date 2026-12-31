# Changelog

What changed for users, newest first. `tools/release.py` publishes a version's part as the text of its release.

## 0.51.0 (2026-12-31)

Update with `brain update`.

Changed:
- **Phone: the floating menu is the menu now.** One bar floats at the bottom; its menu button opens all screens right above it. The menu button at the top, the menu from the left and the switch in Settings are gone. In an agent's session a swipe to the right still brings the sessions. On a wide screen nothing changed.

## 0.50.0 (2026-12-31)

Update with `brain update`.

New:
- **Capture: a text and its pictures become one card**, and a file may have up to 95 MB (20 MB before). It goes in pieces: a cut connection goes on where it stopped.
- **Videos and sounds in notes** show and play like pictures, up to 20 MB each when added in the editor, which has a button for them now. Captured ones play in their card.
- **Agents: the sessions stand by project**, and each project can be closed. On a wide screen the list is at the right edge and as wide as you pull it; the buttons of both menus keep their place. On a phone the tab opens with the session that was open last.
- **A session you continued in a terminal shows its steps too** (commands, changes, thinking), not only what was said. Claude Code and Antigravity are tried; Codex is written but not tried yet.
- **A new version is told in time**: looked for every few hours, said in each new session and on the page until it is installed.
- Enlarged pictures have a frame and a cross to close them.
- A trial for the phone, off at first (Settings > This device > "Floating menu"): one floating bar with the whole menu.

Changed:
- **A session card moves to the diary as a file of its own** (`diary-<date>-<time>-<agent>-<session>.md`), no longer into the day's note; old entries stay where they are. The Sessions page names the agent there too.
- Corners have the same few sizes everywhere; "to the top" and "to the end" are rounded squares.
- The two notification settings say which one is for this device and which for the whole brain.
- A message from the page starts its sync at once, so the agent waits less before it answers.
- Something that comes again and was added with a day in the past is written on that day too.

Fixed:
- A file still on its way when you opened another session was lost; it waits in the box of its own session now.
- Notes pinned on two computers at the same time: one pin was lost.
- "Try again" while a message waited for the limit came too late.
- The Agents and Graph screens scrolled although there was nothing below.
- `brain sessions` waited forever for a session when the connector was not running; stopping a session from a terminal could fail.
- An item that comes again and was deleted from today's plan was still told in a notification.
- Safer: only an approved device takes a waiting message back; routines hold no characters you cannot see; changed files in private folders are left out wherever they lie.

## 0.49.5 (2026-12-30)

Update with `brain update`.

Fixed:
- **Deleting the whole text in a chat threw you out to the list of sessions** (phone): it happened after the keyboard had corrected the first word by itself.
- `brain feature` ended with an error on a computer that has sync but no Drive backup.
- The reminder to look for secrets missed some commands when the brain lies in a folder of one letter (`C:/a/...`).

## 0.49.4 (2026-12-30)

Update with `brain update`, then once `brain doctor --fix` on each computer with linked projects.

Fixed:
- **Turkish and other letters came out broken in a file that you let Claude write from the phone** (Windows): the text went back to Claude in the wrong encoding, since 0.35.0. A file with such a letter in its name could not be put into the chat either ("There is no such file").
- **Undo in the note editor took away what an agent or another device had written meanwhile**, and saved that. It now goes back only over your own typing.
- **A routine switched off without a connection stayed on**: the order was dropped after two minutes. It now waits until there is a connection; what is meant for the moment only (stop, an answer, "run now") is still dropped, and the page says so. One switched off while it waited for the limit to begin anew no longer goes on.
- Messages to a working agent reach it in the order you wrote them, also when an earlier one was still waiting or carries a file. None is given twice when the connector is ended in between.
- Codex and Antigravity: a talk that could not be read once no longer shows messages of the page a second time.
- A note or task that is changed while you delete it stays. A routine's note that an agent changed while its form was open is kept in the trash when you save.
- Sync: a repeat deleted on one computer and changed on another stays; notices about conflicts are not lost when several programs write at once.
- Safer: routines keep more strictly to what you allowed them, and cannot change files that start programs by themselves (`.brain/`, `.claude/`, `.codex/`, `.agents/`, `.git/`; Codex is only told so). Claude asks before `brain search --private`, also in linked projects.

## 0.49.3 (2026-12-30)

Update with `brain update`.

Fixed:
- **"Save" on a file the agent put into the chat did nothing**, on the phone and on the computer; "Open" on a PDF neither. Both work now, also for files given before.
- The word on "Save" no longer vanishes after a touch.

## 0.49.2 (2026-12-29)

Update with `brain update`.

Fixed:
- **What you said in a terminal before 0.49.1** in a session of the page now comes too, also when the page went on with the session afterwards: it stands at the place where it was said (Claude Code; Codex and Antigravity do not tell when something was said).
- A session that got such messages keeps its place in the list, by when something was last said in it.

## 0.49.1 (2026-12-29)

Update with `brain update`.

Fixed:
- **A session of the page that you went on with in a terminal** stood still on the page, as if nothing had happened there. What was said there now comes by itself, marked "outside the page", in the order it happened: with Claude Code within seconds, with Codex and Antigravity when they pause. A message from the page waits a moment for it. What was written in a terminal before this version comes only when the page did not go on with the session since.
- A session of the terminal opened on the page also shows the messages you wrote while Claude worked.

## 0.49.0 (2026-12-29)

Update with `brain update`.

New:
- **Swipe for the main menu (phone):** a swipe to the right opens it on every screen. In an agent's session the first one brings the sessions, the next one the menu; to the left they close again.
- **A new session begins with one button:** computer, agent, folder, model, effort, permissions and limits are behind it. It starts with your last choices, the permissions too, for each agent its own. That holds for "Skip all permissions" too: it is asked about when you choose it, and stays marked in red.
- **The search in Agents** also looks in what was said in the sessions and shows the place. "New" is a small button beside it.
- More room for the chat: thinner headers; model, effort and folder are only behind the button under the text box. On a wide screen the chat stands in the middle.
- **A message sent while the agent works** reaches it when its present step is done, as in a terminal, in the order you wrote them. Until then the chat says so. Commands like `/compact` and Antigravity still wait until the work is over.
- **`brain sessions`** no longer refuses a session that works on a message from the page: it waits for the end or stops the work, as you say, and opens it in the terminal.
- When an agent does not tell how much of its limit is used, or could not be asked, the page says so.

Fixed:
- Typing a text of several lines moved the chat above it up, and made it jump while the agent worked. A step of the agent is one line until you open it.
- The main menu opens over the list of sessions, not under it.
- "To the end" slides down and leaves the keyboard open; it is a small see-through arrow now.
- Windows: terminals no longer open and close by themselves when a feature is switched on or off and projects are linked.

## 0.48.0 (2026-12-29)

Update with `brain update`.

New:
- **When a limit is used up:** Settings > Agents > "Go on at the reset". A session whose limit ran out in the middle of the work goes on when the limit begins anew, with the permissions it had. Off at first. Claude Code, Codex and Antigravity.

## 0.47.0 (2026-12-29)

Update with `brain update`.

New:
- **Routines:** a screen of its own for work an agent does by itself at a time you choose: "look at my mails at nine, tell me only the important ones". Days, time, computer, agent, model; a switch, "Run now", the last run. The answer comes as a notification; with nothing to tell, none.
- A routine asks nobody, so it may use only what you choose for it: MCP servers or single tools, the web, changing files, some commands. Without a choice it only reads.
- Agents can write a draft (`routines/<name>.md`); it runs only after you have read it and switched it on. Needs [Agents from the phone](https://github.com/LyeusV/brainDev#sync-and-server).

## 0.46.0 (2026-12-29)

Update with `brain update`.

New:
- **Calendar in Plans:** the calendar button beside the week opens the month, with a dot on the days that have something and the due dates of Tasks. A touch shows a day and adds to it.
- **What comes again:** when adding, choose every week, month or year. It stands in its day's plan when the day comes; one day or all can be deleted. Kept in one note, `plans/repeats.md`, where agents can write too.
- **Notices for plan items:** with Notifications on, choose on the day, 1, 7 or 15 days before. Off unless you choose one.

## 0.45.0 (2026-12-29)

Update with `brain update`.

New:
- **Files into the chat:** tell an agent on the page "give me the report" and the file is in the chat, to save; pictures and PDFs open too. Also a file it just made. Only from the folders agents may work in, never from `private/` or `trash/`, at most 20 MB each; your server keeps it for 30 days.

Fixed:
- A turn whose first changed file was empty or no text had no end on the page, and no notification.

## 0.44.0 (2026-12-29)

Update with `brain update`.

New:
- **Undo and redo in notes:** two buttons at the left of the editor's toolbar, for phones too. They go back through what you typed since you opened the note, also after "Done".
- **Pinned notes:** the pin beside a note's name keeps it on top of the list, whichever folders are shown, on every device of the brain.

## 0.43.0 (2026-12-29)

Update with `brain update`.

New:
- **Read aloud:** a button beside a note's name and under an agent's finished answer. Only a voice of the device itself reads, the text goes to nobody else; the screen stays on meanwhile.
- **Share:** the same two places hand their text to another app over the phone's Share menu; without one, it is copied.

## 0.42.1 (2026-12-29)

Update with `brain update`.

Fixed:
- Changed files: a git repository inside the folder is left out with its settings, so are files over 20 MB, and the private folder and the trash of a brain below the folder.
- A question of the agent is never hidden behind the list of changed files.
- A double touch on a ready message sends it once.
- The Share menu says which files were not taken (empty, larger than 20 MB, more than 20) and that the text came from there. A second share keeps the files of the first. A file that does not reach the session is in Capture again.

## 0.42.0 (2026-12-28)

Update with `brain update`.

New:
- **Ready messages:** what you write to agents often, sent with one touch. They stand above the empty text box; the lightning button beside it adds and removes them. A long one, or one beside a text you began, goes into the box first. All devices of the brain have the same ones.

Fixed:
- On a phone, typing a message no longer leads out of the session (since 0.37.0).
- "Stop" works after "Send now" too.
- A panel row whose words you correct keeps its tick and the time of it. A reminder moved to another time is open again.
- On low screens the button for sending is never under the bottom menu: computer, agent, folder and model are behind their button there.
- A new name of a session shows at once.

## 0.41.0 (2026-12-28)

Update with `brain update`.

New:
- **What an agent changed:** after each turn the session says "Files changed: 3"; a touch shows each file with its differences, deleted lines red and new ones green. The button at the top lists the files of the whole session. It sees what changed in the session's folder while the agent worked, by a command too, and also what you changed there meanwhile. What git ignores, and the private folder and the trash of a brain, are left out. A folder without git is watched when it is small (3000 files, 50 MB). Your project's git is only read.
- **How much of the subscription is used:** beside model and effort, for Claude and Codex: session and week in percent, and when they begin anew. Antigravity does not tell.

## 0.40.0 (2026-12-28)

Update with `brain update`.

New:
- **The phone's Share menu (Android, installed as an app):** share a picture, a link, a text or a file with brain. It opens in Capture: keep it in `inbox/`, or hand it to an agent's session, a new one too. Nothing is sent before you press the button. If brain is installed already, Android shows it in the menu a while after the update; installing it again is quicker.

Fixed:
- A "send now" message on its way to an agent in the moment you press Stop waits like the others; it no longer begins by itself.
- "Go on" frees only the messages you saw waiting.
- "Try again" after a turn that also had a "send now" message works.
- A file that came with a message is checked again each time it is used.
- A new reminder written in the place of one that was just told is told too.
- `brain sessions` shows no control characters from the titles of others.

## 0.39.0 (2026-12-28)

Update with `brain update`.

New, for your own panel:
- **Reminders:** a panel of its own kind. Tell your agent "remind me tomorrow at 18:00", or add a row: your phone hears of it once at that time, and you tick it when it is done.
- **Each ticked row shows when it was ticked** ("10:04 · 2 h 34 min late"). Touch the time to correct it. Ticks from before stay as they are.
- The panel says what is missing when nothing can reach your phone yet.

Fixed:
- A reminder whose words or time you change right after it was told is not told a second time.
- `brain connect` says who refused: Cloudflare, or your own server. A secret typed in the place of the Client ID is seen, on the server too.
- The README's steps for notifications say more clearly where the policy belongs and what comes first; it also explains Chrome's own lasting notice on Android.

## 0.38.0 (2026-12-28)

Update with `brain update`.

New:
- **`brain sessions`:** the sessions of Claude Code, Codex and Antigravity on this computer in one list, whatever folder they were made in. Type to search; Enter opens the chosen one in its own program and folder.
- **Sessions have short names** on the page: the agent's own one, or for a Claude session begun on the page one that Claude's small model gives once. Touch the name to change it; yours stays.
- **The exact model** ("Opus 5.6") and effort of a session, also of one begun in the terminal; the choice says which model the agent's own setting stands for.

## 0.37.0 (2026-12-28)

Update with `brain update`.

New:
- **Six color themes** (Settings), each light and dark: Purple (as before), Plain, Nord, Everforest, Rosé Pine, Gruvbox.
- **On a phone the agents open with the list of your sessions:** start and last time, grouped by day, busy ones on top, a dot where there is a new answer, search. Swipe right in a session to see the list; Back goes from a session to the list. A text you did not send stays and you are told before you leave it.
- On a wide screen the menu and the session list can be closed.
- The header makes way while you read down, and a button takes you back to the top.
- **Everything that can be on or off in one list,** with what it is for: in Settings, `brain feature list` and the README. Parts that are off stay in the menu, pale; the page says what they do and turns them on.
- Your own **Panel** is on from the start. A brain that never chose keeps it as it was.

Fixed:
- Wide tables in notes and answers can be moved sideways; words and dates in them are not broken.
- Selected text can be read in every theme.

## 0.36.0 (2026-12-28)

Update with `brain update`.

New, for the agents on the web page:
- **Send now:** a message can reach the agent while it works, without stopping it (Claude Code, Codex): Ctrl+Enter, or "Send now" on a waiting message. Stop only stops: what waits in line stays there until "Go on".
- **`/` lists the commands and skills** the chosen agent knows in that folder, narrowed as you type.
- The text box is as wide as the screen, its buttons lie below it, and model, effort and permissions are behind one button. On a phone the menu at the bottom makes way while the keyboard is open.
- Pictures of a message are shown small, before and after it is sent; a touch enlarges them.
- Steps of the agent that follow each other take one line; a touch opens them.
- "designed by LyeusV" is in the header now. Theme and language are chosen in Settings only.

Fixed:
- The chat no longer jumps to the end while you read or scroll; it goes along only when you are at the end. Each session is found again where you left it.

## 0.35.2 (2026-12-28)

Fixed:
- Agents: a message with a picture, or a long one, no longer waits for ever when the session's start hooks say a lot (Claude Code).
- Agents: when an agent shows no sign for a minute, the session says so and offers to try again; a failed message can be tried again too.
- Agents: "The computer does not answer" appeared although nobody had asked it: opening the list of the terminal's sessions asks now, and "Try again" is beside it. After a lost connection the computer's news go at once, not up to a minute later.

## 0.35.1 (2026-12-28)

Update with `brain update`. New here? One command installs brain, see [Install](https://github.com/LyeusV/brainDev#install).

Fixed:
- Agents: a message that was taken back while the connection was gone is taken back for good, not done later. An agent that ends while it asks leaves no open question behind. A computer whose clock jumps for a moment keeps its approved devices. On Linux nothing waits for ever when the connector is gone.
- Without a connection: a note saved while new pictures were being fetched stays in the device's copy; a long note sent later is in the copy whole; "Do it anyway" for a deleted plan item works also when the browser had little room.
- Sync: what you saved while a program held the note open is no longer lost when another computer changes only the upper and lower case of its name at that moment. A link in the place of a note that waits does not stop sync any more; emptying the trash during a sync is never taken for lost notes.
- An update that was cut short is still known as cut short when the next try is stopped by an open file, so no backup is made of the half state.

## 0.35.0 (2026-12-28)

Update with `brain update`. New here? One command installs brain, see [Install](https://github.com/LyeusV/brainDev#install).

New, on a server, off by default (`brain feature on agent` on each computer whose agents may take work):
- **Agents from the phone:** the web page gives Claude Code, Codex and Antigravity on your own computers work. Sessions on the left, the chat in the middle; below it the computer, agent, folder, model, effort, permissions, photos and files. Answers come as they are written; you answer the agent's questions there, stop it, or go on with a session of the terminal.
- **Safe by a code:** a computer takes work only from a device that was approved with a code shown on that computer (`brain device add`), in folders you allow (`brain agent folder add <path>`), never as root. The agent's own permission modes can be chosen; skipping all permissions is never the default, stays visible and is logged.
- **Nothing lost:** the work goes on when the connection is cut, and everything comes later, once. A message for a computer that is off waits, and can be taken back.

Fixed:
- Panel: a row that goes past midnight (`23:30-07:30 Sleep`) is marked as current in the night too; `24:00` is understood; a deleted row can be put back; a row sheet asks before typed words are lost.

## 0.34.0 (2026-12-28)

Update with `brain update`. New here? One command installs brain, see [Install](https://github.com/LyeusV/brainDev#install).

New, off by default (`brain feature on panel`):
- **Your own panel:** a screen of the web page that you arrange yourself, by hand or by telling your agent. Day flow with the current row marked, weekly programme, tables such as training, a calendar with the days left. Rows can differ by the day of the week and be ticked; it all works without a connection. Each panel is a plain note in `panels/`.
- **Reminders** for rows with a time, on the devices where notifications are on.
- **Windows:** a page your agent writes for you when no kind fits. It cannot load or send content, changes nothing and reads only the notes you allow.

## 0.33.0 (2026-12-27)

Update with `brain update`. New here? One command installs brain, see [Install](https://github.com/LyeusV/brainDev#install).

New, on a server, off by default (`brain feature on notify`; `brain feature list` shows the parts that can be switched on):
- **Notifications on the phone,** also while the page is closed: when Claude Code, Codex or Antigravity is done or waits for you, in the brain and in linked projects. A short turn, or one you sit in front of, is not told (`brain notify after <minutes>`, 2 by default). The text can be hidden on the lock screen; it comes from your own server, the browser's push service sees none of it.
- **Your computer connects to your page:** `brain connect <address>`. It calls out itself through Cloudflare, nothing calls in; its token opens no note.
- **Devices** (Settings): which devices open the page, from where, and a log of 90 days: new devices, wrong codes, approvals. `brain device add` shows a code that approves a phone for this computer, once.

## 0.32.0 (2026-12-27)

Update with `brain update`. New here? One command installs brain, see [Install](https://github.com/LyeusV/brainDev#install).

New, on a server, for devices where "use without a connection" is on (Settings, off by default; it was "read without a connection"):
- **Everything is there without a connection:** all notes, files and pictures, no longer only the newest 200 notes, and every screen in its last state with its date. Later only what is new is fetched.
- **Everything can be changed without a connection:** tick, edit, move, delete, restore, new notes with photos, files. Each change shows at once, is marked "not sent", and is done when the server answers again. Until then you can take it back.
- **Nothing is written over:** what changed elsewhere meanwhile is not overwritten and not deleted. The change waits with both versions to see, and you decide.

Changed:
- A change whose answer got lost is never done twice, also when it is sent again weeks later.

## 0.31.0 (2026-12-27)

Update with `brain update`. New here? One command installs brain, see [Install](https://github.com/LyeusV/brainDev#install).

New:
- **Pictures, large:** in the capture window a click on the small picture shows it over the whole screen, `Esc` goes back. On the web page a tap on any picture of a note does the same.
- **Photos sent from the phone show:** before you send them, in the lists of the Capture screen (up to 1 MB) and in their card. Older cards show their picture too.

Changed:
- Web on a phone: Back works as in an app, from a note to its screen, from a screen to Overview, from there out. Going from screen to screen no longer piles up steps. On a wide screen nothing changes.
- The installed app's system bars are dark like the page, not purple. If yours stay purple, remove the app and install it again.
- Capture window: what you copied more than 5 minutes ago is offered but not chosen, so an old screenshot does not slip into a card.

Fixed:
- Capture window: when the text was longer than the field, the last letter and the cursor were often cut off at the edge until the next key, which felt like a slow window.

## 0.30.0 (2026-12-27)

Update with `brain update`. New here? One command installs brain, see [Install](https://github.com/LyeusV/brainDev#install).

New (web on a server):
- **Read without a connection:** Settings, "Read without a connection on this device". Off by default. On, this device keeps the plans of the last 14 days and the coming ones, the open tasks and the newest 200 notes, encrypted, and shows them to read when the server does not answer, with the time of the last update. New items and notes are written as before and sent later. Whoever opens the page on the unlocked device can read what is kept; one button deletes it.
- **As an app:** "Install app" in the browser now finds brain's icon and name behind Cloudflare Access too, and the page opens on the screen you used last.

Changed:
- Web: a page scrolls only when its content is longer than the screen; "designed by LyeusV" stands at the end of the content.
- Web: when the tunnel answers but the server does not, that counts as no connection.

Fixed (all of these were in older versions too, so please update):
- Update: what you, an agent or sync wrote into AGENTS.md or a settings file while `brain update` made its backup could be overwritten. It is kept now.
- Sync: a note saved in the very moment sync put a newer one in its place could lose that save. Both texts are merged now.
- Sync: when two computers had both updated brain, a skill of your own whose name begins with `brain-`, or a file of your own in `.brain/`, could disappear. They stay now.
- The one-line install runs nothing that lies in the folder it is started in.

## 0.29.0 (2026-12-27)

Update with `brain update`. New here? One command installs brain, see [Install](https://github.com/LyeusV/brainDev#install).

New:
- **Install with one command:** `irm https://raw.githubusercontent.com/LyeusV/brainDev/main/install.ps1 | iex` on Windows, `curl -fsSL https://raw.githubusercontent.com/LyeusV/brainDev/main/install.sh | sh` on Linux. It asks where the brain goes, sets it up and leaves no download behind.
- **`brain update --to <version>`** installs a chosen release instead of the newest one, for example to go up step by step. It only goes forward; back is `brain rollback`.
- **The AI keeps up with today's plan:** what you, the web page, another computer or another session change in today's plan while a session is open, the AI is told with your next message: only what was added, changed or removed, and never its own work (Claude, Codex).
- **"What can you do?" in a linked project** is answered from brain's README there too.

Changed:
- `brain-dream` writes its suggestions to `inbox/dream-<day>.md`, named like every other note. Older ones keep their name.

Fixed:
- Sync: a failed `brain sync init` said only "and the repository exists."; now it says why, for example `Permission denied (publickey)`. The same goes for every other git error of sync.

## 0.28.1 (2026-12-24)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.28.1.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed:
- Sync: pictures, PDFs and other files that are no text could arrive broken on the other computer when they lie in a downloaded project whose `.gitattributes` says that all files are text. They now arrive byte for byte, and the first turn after the update sends the whole file again where an older version had broken it.
- Sync: when GitHub refused the very first push of `brain sync init` (a password in a note, too much data), taking that file out did not help, every later push was refused too. Now it does.
- Capture: when one link was captured several times at the same moment, the card could miss the line of one of them.

## 0.28.0 (2026-12-24)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.28.0.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Everybody should take this version: it closes a security gap on Windows and mends two faults of sync.

New:
- **Why the Drive backup failed** is told on every computer, at session start, on the web page and in `brain doctor`, with what to do. An ended Google login reads: `Google login expired, run rclone config reconnect gdrive: there`. The README says how to keep that login from ending after 7 days.
- **`brain sync drive check`** compares the copy in Drive with the brain and says in one line whether it is whole. It changes nothing.
- **Tasks due soon:** the line at session start also names open tasks due within 3 days, not only today's and late ones.
- **One thread for one piece of work:** the AI looks for an open thread of the same work and updates it, in place of opening a second one.

Fixed:
- Security (Windows): brain is stricter about which programs it starts from a project folder. `brain.exe` is made anew for this by the update.
- Sync: when the line dropped right after a push had arrived, a line you deleted next, or a note you put in the trash, came back, sometimes with a conflict copy.
- Sync: some lock files that git leaves behind when the computer goes off stopped sync until they were deleted by hand. They are cleared after 10 minutes.
- Web: two small checks more in the local web server.

## 0.27.0 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.27.0.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

New:
- **Links to files open on the web page.** `[[report.pdf]]` and `[[photo.png]]` open in a new tab (`[[report.pdf#page=3]]` at that page, `![[report.pdf]]` works too), any other file (`[[costs.csv]]`) on the Files screen. A link to a file that is gone says so.
- **A project put away on one computer is told on the others.** After `brain unlink <name> --archive` (or `--trash`) on one PC, sync takes the project's folder away on the other PC too, but its linked folder went on writing there and the project was born again. Now the AI there says that the project was put away and asks: end the link, or go on with it? `brain doctor` and `brain links` show it too.
- **Plans and Tasks take new items without a connection from the start:** the line to add one is there at once, also when the page was opened offline. What you add waits on the device and is sent once.

Fixed:
- `brain undo`: a file over 5 MB that changed places with a folder of its own name went to the trash and nothing came back; it stays now.
- `brain link` after the brain was moved: the project keeps the name you gave it with `--name`.
- Plans: "Make it a task" and back again took the tick off a finished item.
- A message about a private file with an apostrophe and a space in its name (`parents' notes.md`) showed the end of the name.
- Web: when the first load failed and the next one worked, the error went on covering the list.

## 0.26.13 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.13.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

The first release since 0.23.3. This part sums up everything since then; the parts below have the details.

After the update:
- Codex asks you once to trust brain's hooks again (`/hooks`).
- Agent sessions from before the update cannot be taken back with `brain undo`.
- Linked projects: run `brain doctor --fix` once; Claude then asks before it opens a file in `private/` there too.
- With sync on, the other computers and the server get the new version by themselves; run `brain doctor --fix` there once and restart the server's web page.

Changed:
- **Passwords:** nothing blocks them any more; you decide what goes into a note, also Zoom links with a password. The AI puts one into `private/` when you name no place. `brain doctor` and capture still tell you when a note seems to hold one.
- **`private/`:** the AI reads a note there only when you ask for it, and Claude Code then asks you before it opens the file.
- **Removed:** `brain extract`, `brain extras`, `brain capture --extract`. When you say "process the inbox", the AI reads web pages, PDF, DOCX and pictures itself. YouTube subtitles and speech are not read for now.

New:
- **Sync** no longer lets git change your files: the merge is worked out first, then the changed files are put in place one by one. A file that is open in a program waits. When many notes are gone or empty at once, sync stops and asks.
- **`brain undo`** sees everything an agent did in the brain, also with shell commands and scripts, in Claude, Codex and Antigravity. What you or others changed meanwhile stays. The undo can be undone.
- **`brain update`** and `brain rollback` are all or nothing.
- **Web page:** a draft in each tab; what you write without a connection waits and is sent once; when a note was changed in two places it shows both texts and asks; plan items older than 14 days stay in view.
- **Search** finds names with a Turkish ending ("Ahmet'in"), words typed with either i or ı, and exact phrases in quotes.
- Many cases where a note, a plan line or a card could get lost, doubled or mixed up are fixed.

New in this version, beside the first two changes above:
- Web page: "Make it a task" sent again after a lost answer took another plan item with the same words out of the plan.
- `brain undo`: a file that gave way to a folder of the same name.
- A session card with a code block that is never closed: its `**Open:**` and `**Decision:**` lines are filed again.
- Names of files in `private/` were still shown by an error that an older version had written down, and by git's message about a name with an apostrophe.
- For developers: `python tools/fuzz.py`, random tests of sync, merge and undo.

## 0.26.12 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.12.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (private/):
- Names of files in `private/` no longer reach an agent through git's error messages (a locked file, a push GitHub refused), `brain undo` of what the web page made there, the list of `brain restore`, or the Sync page when `private/` is hidden.

Fixed (small things):
- A session card about "ışık" goes under the open topic "Işık" instead of opening a second one. A card that names its project with the whole path (`[[projects/shop/shop]]`) files its decision there.
- Task notes: a new `## Notes` or `## Done` goes above brain's own block; a `## Done` in a code block is no heading.
- A plan item moved to a day whose file has no line end at its end, and sent again after a lost answer, was refused.
- A long phrase in quotes with many i and ı is found as it was typed.
- Doctor: a note listed with its whole path in `knowledge/index.md` is listed; a template is no task.

## 0.26.11 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.11.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (nothing gets lost):
- Notes that another machine sends empty (a power cut there, an older brain) stop sync or get a copy in the trash, like notes that are gone. Old trash files that leave the trash no longer excuse a loss.
- A Linux file name with a backslash stopped sync on Windows for good; it gets another name now.
- A plan item moved to another day and sent again after a lost answer no longer changes a line of the same words under `## Notes`.
- A deleted plan item that is put back no longer takes the sub-item that stands at its old place.
- One link captured twice at the same moment, each with a long copied text: both texts are kept.

Fixed (private/):
- `brain undo` compares with everything that is in `private/`: also text that you put there long ago, and files that are no `.md`.
- `brain sync status --json` names no file in `private/`.

Fixed (web):
- Files with Windows line ends (Notepad, PowerShell): a plan got a second `## Plan`, diary sessions were missing, links in code came into the graph.
- Review reads quoted values (`status: "active"`). Capture no longer lists quick notes that wait (Notes does). Memory says which file is not loaded at session start.

Fixed (small things):
- 0.26.10 could wait for ever for a lock after one refused try.
- `"ışık yolu"` in quotes finds "Işık yolu". `brain restore <folder>/` works. A captured file that is gone is named, not saved as a text.
- A new section of a note goes above brain's own block. Cards that `brain cards` or doctor archive are no session's work for `brain undo`.

## 0.26.10 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.10.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (nothing gets lost):
- `brain undo` and sync: notes a session had made, that you took back after a sync, were taken for lost (from 11 on sync stopped). Versions an undo replaces now lie in `trash/<time>-replaced/`, files it takes away in `trash/<time>-undo/`.
- An old copy in the trash no longer switches the loss brake off for the note itself. More than 10 notes emptied at once (a power cut) stop sync, like notes that are gone.
- A note deleted here and edited on the other machine: its edit went into a like note of another project (two `rules.md` from one template).
- Names from Linux that Windows cannot hold: a file was dropped when its new name was a folder's; a file and a folder whose names differ only in letter case no longer wait for ever. Sync also counts the files of every merge before it writes.

Fixed (private/):
- `brain undo` does not show or bring back text that went into a private note that was there before, or whose old note was left with a line saying where it went.
- Messages of sync name no file in `private/`.

Fixed (web):
- A plan item moved to a day that has one with the same words: sending it again after a lost answer changed the other one.
- Review lists only projects as untouched, not their tasks. A field with only spaces is an empty one.

Fixed (search, links, doctor):
- `"kirmizi kalem"` finds "kırmızı kalem"; words with a capital İ are counted and matched as others.
- Links in a code block inside a list or a quote are examples: no ghost in the graph, no "broken link".
- After the brain was moved, doctor says `brain setup`, not `brain link`. It reads `.MD` notes and `status: "active"` too.

Fixed (small things):
- Secret check: "token'ımız ...", "API anahtarım ...", "the API key is ...".
- `brain link` once more without `--name` keeps the project's name. `brain init <a file>` says what is wrong. One file that cannot be copied no longer drops the picture captured with it.
- `**Open:**` in a card's code block opens no topic; "İstanbul" and "istanbul" are one topic.

## 0.26.9 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.9.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (nothing gets lost):
- The brake against lost notes: the raw text of a long capture counted as moved when only its card was; notes and pictures right in the brain's top folder (where Obsidian puts new ones) had no brake; emptying the trash, or an old version that `brain undo` had put there, switched it off for the living note.
- `brain undo` does not show or bring back a note whose text an agent wrote into `private/` under another name (only `--force`).

Fixed (agents):
- In Codex's sandbox `brain task add` said "another program of brain is writing" for ever. `brain undo` there now says why it cannot work.
- `python .brain/hooks/sessionStart.py --show` no longer waits for input that never comes (Antigravity).
- `brain link --agents <one more>` keeps the agents linked before. A `config.toml` with a byte order mark gets no second table.
- Recall no longer points at the note of a project with a space in its name that the session already has.

Fixed (secret check): found now: "the password for the home router is ...", "user / password: a / b", a key on the line under its heading, `#define API_KEY`, `char pass[] = `, Turkish endings ("API anahtarım"). Left alone now: a note that names the private note (`Password: private-2026-12-23.md`), names in code (`hashedPassword2`).

Fixed (capture): a long copied text beside a link goes to `inbox/.raw/` too; a file that cannot be taken no longer drops the others.

Fixed (web):
- Notes shows a quick note that waits to be sent, and lists it as soon as it is.
- When the login has ended the page says so and offers Reload, as without a connection.
- A plan item ticked by an agent while your change waited stays ticked; a task whose project changed is found again after a lost answer.

## 0.26.8 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.8.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (nothing gets lost):
- The brake against lost notes compares differently: a gone note counts as moved only when its name or most of the lines that no other note had are in a new one. One new task of a project still stood for all gone tasks of that project, and a task that got a new title and a project in one save was reported as lost.
- `brain undo` brings a deleted note back although a private note of the same length or name was made later (0.26.7). A note that went into `private/` itself comes back only with `--force`, and its text is not shown.
- `brain undo` for Antigravity also takes back what `brain task` and `brain capture` did in its later answers.

Fixed (web):
- Plans: a save whose answer got lost on the way no longer doubles the item or the task when Save is pressed again; what you typed in between counts.
- Without a connection a plan item or task you delete or move to today comes back into view instead of only seeming gone.
- Two quick adds with the same text show both at once.

Fixed (secret check): `!secret name` in ESPHome and Home Assistant files, dates such as `token_expires_at`, lists of field names and "PIN: 12345 pieces" are left alone; "PUK kodu 12345678" is found.

Fixed: `brain search --json` says which hits hold text from outside; doctor names the right command when a copied brain still has the hooks of the old one, and no longer lists the notes of `node_modules/`.

## 0.26.7 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.7.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (nothing gets lost):
- A note deleted without the trash gets its copy and its warning also when a new note was made in the same sync turn. One new task made even 30 gone ones look "merged", so the brake did not stop.
- A new note no longer takes the name of one that was deleted a moment ago: sync took it for an edit, and the old text was gone.
- A captured picture or file never gets a name that is already in the brain: a second `image.jpg` filed into the same project took the first one's place.
- A project folder with Git LFS rules in the brain no longer stops sync on the other machine; its files arrive whole, not as pointers. `brain doctor` names notes that stay on one machine because of a `.gitignore` in such a folder.

Fixed (private things stay private):
- `brain undo` never brings back or shows a note that was moved into `private/` later.
- Names of files in `private/` are not in sync's warnings any more.
- Secret check finds more: a password on the line below its heading, `#define WIFI_PASSWORD "..."`, `WiFi.begin("...", "...")`, `os.environ["..."] = "..."`, `PIN = 4821`, PUK, BitLocker recovery keys, 2FA keys and the keys of seven more services. It leaves chip pins (`GPIO_NUM_21`, `PA15/JTDI`) and `postgres:postgres@localhost` alone.
- `brain search` marks text that came from outside, as the hints before a message do, and everything in `inbox/` counts as such.

Fixed (from 0.26.6): an older plan item is saved once when the connection drops; a conflict copy that was kept while its note was deleted is a task again; PINs such as `4821#` are found.

Fixed: Esc right after Enter in the capture window no longer hides that saving failed; `usedIn` with several notes is read; undo says so when a note it moved was moved on by somebody else.

## 0.26.6 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.6.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (sync):
- A note deleted or renamed on one machine stays so when the other machine only refreshed the `## Related` or `## Contents` list brain writes into it; it used to come back.
- Conflict copies are no notes of their own: no `## Related` list names them and a task's copy is not counted as a second task. A list that names a deleted note is refreshed after the next session, not after a week.
- Plans and the diary: a line added behind a line the other machine changed stays behind it; a second code block under an item keeps its ``` lines.

Fixed (search): "Ahmet'in" and "Ahmet's" find the note about Ahmet, with either apostrophe. The comment in the task template no longer makes every task "related" to every other and is not searched (the index is built again once).

Fixed (plans): items not done for more than 14 days no longer disappear: the Plans page keeps them folded under "Older, not done", and session start and `brain status` give their number.

Fixed:
- Two pictures pasted one after the other on a slow connection stay in order.
- Secret check: notes on electronics (`SPI pins: SPI1_SCK`, a "Pin" column) are no longer taken for a PIN; a PIN is 4 to 12 digits.

## 0.26.5 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.5.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (projects):
- `brain unlink <name> --archive` works from the brain's own folder too (0.26.4 refused it there), and the `## Contents` list of the archived project names its new place.

Fixed (sync):
- Plans: a detail added under a bullet on the phone stays under that bullet when the PC changes the same task; a plan with several `# ` headings is no longer mixed up.
- The Sync page says what is wrong in four more cases (a repository inside the brain, a file that is open, notes deleted without the trash) instead of "Drive backup is old".
- Drive backup: no console window on Windows, and the number of files moved to the Old folder is right.

Fixed (undo): `brain undo` of a session that has ended works without `--force`: the links brain writes after a session are no conflict.

Fixed (web page):
- After a pasted picture the cursor stands behind it, so the caption does too; what you type while it is sent stays whole.
- On a slow connection a tick or delete right after adding an item stays shown.
- `[[note\|label]]` in a table opens the note; `[[ ... ]]` in a code block under a list item or in a quote is shown as written.

Fixed:
- Secret check: making the `private/` folder and writing into it in one PowerShell command is allowed; `Tee-Object` into other notes is seen.
- `**Open:** yok` in a session card opens no topic.
- Capture window: Esc right after Enter waits until the capture is saved.

## 0.26.4 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.4.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (sync):
- Both machines make the plan of the same day, one without its `# ` title: one `## Plan` with the items of both (0.26.3 made two).
- A session card that the server files while you add a section to the diary stays under `## Sessions`.
- When a picture or note gets a new name because two machines chose the same one, `![](image.png)` and `[text](../inbox/note.md)` follow it too, not only `[[...]]`.
- Session start says why sync stopped (many notes gone at once, a merge of yours that is not finished) instead of "offline?".

Fixed (projects):
- `brain unlink <name> --archive` (or `--trash`), what the instructions tell the AI, now also takes the link away; before, it only moved the folder. `brain unlink <name>` works too, also when the project's folder is gone.

Fixed (plans and diary):
- A code fence left open in the notes of one plan item no longer swallows the items under it.
- A card that quotes brain's own `## Related` block, or a diary with an open code fence, is filed once.

Fixed:
- Secret check: PowerShell may write into `private/` with its parameters in any order (`Out-File -Encoding utf8 private/...`); `[IO.File]::WriteAllText` into other notes is seen.
- The inbox count takes captured `.md` files and their card as one, also with a long reason and with several files.
- `brain doctor` no longer asks to list conflict copies in `knowledge/index.md`.

## 0.26.3 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.3.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (loss of notes):
- Sync: a note that another program saves and closes in the moment sync tries to replace it is looked at again and merged.
- Updating from 0.24 or older while a note was open: the texts of this machine that the old sync had half replaced come back and are merged.
- `brain trash empty` deletes only the files it counted; a note that comes into the trash while it asks "type yes" stays.

Fixed (sync):
- Plans and diary: two headings with the same name (`### Morning` under Work and under Home) are no longer mixed up when both machines change the day. A session card's own headings go under the card in the diary.
- Two machines capture a different file with the same name: the card of the renamed one names its own file.
- Files that your own global git ignore list names (`*.zip`, `build/`) are synced too; before, they stayed on one machine without a word.

Fixed:
- Secret check: `password: private/...`, `password: [[private-...]]` and `Şifreleme: AES-256-GCM` are no secrets; `New-Item -Path private/... -Value` is allowed.
- `brain unlink <name> --archive` with a note open in another program moves nothing and says so; before, it left half a copy in both places.
- `brain link` says when another folder is linked under the same name (both then share `projects/<name>/`).
- `brain doctor` says when the brain's `settings.json` is broken, and goes on with the other repairs after one that fails.
- Web page: a plan that another program holds says so instead of looking empty; the Trash list opens too.
- A task moved to the project it is in already stays where it is; a heading inside a code fence no longer ends a section.
- Recall shows the whole path of a note, however long; the inbox count no longer counts a captured `.md` file twice.

## 0.26.2 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.2.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (loss of notes):
- Web page: two brains opened in one browser no longer share drafts and unsent texts.
- Web page: when the browser has no room or refuses to store, it says so instead of "kept on this device", and asks before the page is closed. Text typed into a file that is gone meanwhile becomes a note.
- Session cards: a card with an open code fence, or one that quotes brain's own marks, was put into the diary again at every session start and never left `lastSessions/`. Each card is filed once; one that another program holds no longer stops the others.
- The links pass leaves a `## Related` block that is an example in a code fence alone, and no longer adds a line per pass when a note's name has `[` or `]`.
- A task's hidden comment (`<!-- ... -->`) stays when its notes are edited; `brain task add` keeps the title with any `templates/task.md`; a capture of the same link never writes over what another program wrote meanwhile.

Fixed (session start):
- A sentence or `[permanent]` line right under a file's title, a plan made of headings and a line like `#urgent call` are shown; before, they were taken for the template's help.
- A note that another program holds leaves out only itself, with a warning; before, the whole context was empty.
- `[scope: my shop]` works with spaces and with several projects (`[scope: a, b]`). One very long rule no longer pushes out plan, threads and cards.
- `**Open:**` in a card opens a topic again that was closed before it; an empty `**Decision:**` or `**Open:**` takes the list under it, never the next field.

Fixed (tasks and plans):
- `brain task done Buy milk` closes that task (before: the first word only), an empty name is an error, `ışık` finds "Işık", an open task comes before a closed one with the same title.
- Web page: a click on a checkbox ticks that task also in notes with quotes, code and tabs; a restored plan item goes back under its own item or to the end of the plan, never into another section.

Fixed:
- The Overview and `brain status` are fast in a big brain: unchanged notes are not checked for secrets again, and the check no longer holds up the page.
- Capture window: a window opened right after a save is not closed by the old one, and text typed before Ctrl+F comes back.
- `brain related --remove --preview` writes nothing; `brain moc Projects/Shop` finds `projects/shop`.
- A file that is in use or not UTF-8 gives one line instead of a traceback; `brain trash a b c` goes on after one it cannot move.

## 0.26.1 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.1.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

Fixed (loss of notes):
- Sync: what you wrote into a note while it waited for its turn (open in a program) is merged when the other machine goes on writing it; before, the newer text could replace it.
- Sync: text and links never land inside or get lost with brain's `## Related` and `## Contents` blocks when both machines changed a note.
- A new task or note never replaces one that sync brought with the same name at that moment.

Fixed (sync):
- Two notes, tasks or pictures that got the same name on two machines both stay, and links written with them follow the new name.
- Emptying the trash on one machine no longer stops the sync of the others with a question; notes moved and edited in one go are not taken for lost ones, and big moves are compared in under a second.
- Fewer needless conflict copies: a point made into a checkbox, a task moved on both machines.
- When sync brings a new version of brain to another computer, its hook files are brought up to date by themselves.

Fixed (undo):
- What sync and the links pass write is never counted as the agent's work, and what the agent does meanwhile is never counted as theirs.
- A file that changes while `brain undo --apply` runs is skipped and named, never written over.

Fixed (secret check): passwords in bold, code marks, tables and more sentences are found; test counts, sizes and the like are no longer blocked; more ways to write a file from the shell are seen, also after `cd`.

Fixed:
- `brain unlink` works after the brain was moved, and `brain doctor` names such projects.
- `brain rollback` writes the agents' hooks the way that version did; before, its doctor reported false problems.
- The `.bak` of a project's settings stays the file from before brain.
- `brain related` with a note that does not exist is an error and changes nothing.
- `brain search --folder` takes folders inside folders (`projects/shop`) in any case, and says when there is none.
- A done task that is opened again loses its done date.
- An own `brain-*` skill no longer makes every update write a new backup.
- Web page: an emoji cut in two, a file name Windows cannot hold and a name that is not UTF-8 no longer end in a server error.
- A captured `rules.md` or `profile.md` never hides the memory note of that name.

## 0.26.0 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.26.0.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

After the update: Codex asks you once to trust brain's hooks again (`/hooks`). Agent sessions from before the update can no longer be taken back with `brain undo`.

New:
- `brain undo` sees everything an agent did in the brain, also what it moved, deleted or wrote with shell commands and scripts, in Claude, Codex and Antigravity. What you or another program changed in the meantime stays. It works without git.
- An update or a rollback is all or nothing: a file that is open in a program stops it before anything changes, with the file's name; one that was cut short can simply be run again.
- `brain init` ends with the next steps.
- Web page: a draft in each tab, `Try again` when the server does not answer, and a question with both texts when a note was changed in two places.

Fixed (loss of text on the web page): an add the server refuses waits on the page with its text; a pasted picture arrives also when you leave the note; emptying the trash deletes exactly the files you were shown; moving open plan items takes whole trees and only from `## Plan`.

Fixed:
- A project linked to a brain that is gone (moved, disk not connected) no longer blocks the agent's edits.
- In the agents' hook files only brain's own entries change; your permissions, hooks and formatting stay, and `brain unlink` gives the files back as they were.
- A project belongs to one brain: linking it to another takes the first one out.
- `brain` in PowerShell passes every argument on as typed (`&`, `%`, `|`); needs `brain path on` once, brains that have it get it with the update.
- `brain doctor` and `brain status` name an update that was cut short, a damaged file list and empty notes instead of ending in an error.
- Capture window: Enter pressed before the tab's link was read waits for it.
- `brain delete` never takes a drive, your home folder or a folder above it.
- Web page: health is worked out apart, so the overview is there at once.

## 0.25.0 (2026-12-23)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.25.0.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

New:
- Loss guard: a note that disappears without having been trashed is kept in `trash/<time>-deleted/`; when more than 10 are gone at once, sync stops and asks (`brain sync now restore` or `brain sync now deleted`).
- Warnings for a file that waits because a program holds it open, for one that cannot be read and for a git repository inside the brain.

Fixed (loss of notes): sync no longer lets git change your files. The merge is worked out first, then the changed files are put in place one by one. Before, a file open in a program or a turn cut midway could delete new notes on every machine.

Fixed:
- A big file on a slow connection arrives now (the limit was 20 seconds), a dead connection is still noticed quickly, and a file over 95 MB no longer fills the disk.
- Two different notes with the same name from two machines both stay, instead of one becoming a conflict copy.
- Your own git settings (signing, hooks, line ends) no longer stop or change the sync.
- File names from Linux that Windows cannot hold get a similar name instead of stopping the PC.
- When both machines update brain, the newer version wins without conflict copies.
- `## Related` blocks no longer cause conflict copies.
- The first Drive backup refuses a folder that holds other files.
- Locks are held by the system: no waiting after a crash, and a slow program never loses its lock.
- Session start: rules marked `[permanent]` are never cut; many old open plan items or one long topic no longer push the rules out.
- Search finds a note by its own name (`howBackupsRotate`), and a damaged search index repairs itself.
- Old session cards: text above a card's heading is kept when the card moves to the diary.
- The links pass takes seconds instead of minutes on 3000 notes, and a note that is not UTF-8 no longer stops it.
- The secret check finds far more (webhooks, login links, cookies, "my password is ...") and blocks fewer harmless texts; it also covers `brain capture` and `brain task add` typed by Claude.
- Capture: many captures at once lose nothing, a broken link in one note no longer stops link captures, titles are fetched only from public addresses, and a captured `CLAUDE.md` or `AGENTS.md` gets another name.

## 0.24.1 (2026-12-22)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.24.1.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

- Fixed (loss of notes): a session card, a decision or a plan item could be written inside the `## Related` block at the end of a note and was wiped by the next links pass. New text now always lands above the block, and text that is already inside one is moved out instead of wiped.

## 0.24.0 (2026-12-22)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.24.0.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

- Removed: `brain extract`, `brain extras` and `brain capture --extract`. When you say "process the inbox", the AI reads web pages, PDF, DOCX and pictures itself. YouTube subtitles and speech in audio and video are not read for now. Texts extracted before stay where they are.

## 0.23.3 (2026-12-22)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.23.3.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install).

New:
- Pictures in notes on the web page: `![[picture.png]]` is shown, and a picture you paste (`Ctrl+V`) or drop into a note is saved and linked.
- `brain status`: version, health, today's plan, tasks, inbox and sync in a few lines.
- Plans: one button moves what is not done today to tomorrow.
- brainDev now has a license: MIT.
- Search finds words with the Turkish dotless i typed either way.
- On a server the web page starts again by itself when a new version arrives. Coming from 0.23.2 or older, run `docker compose restart` one last time.

Fixed:
- `brain undo` of a Codex or Antigravity session no longer touches your `private/` notes, and `--diff` shows the changes.
- Captures and files sent from the web page can be taken back with `brain undo`.
- The `## Related` list no longer gets into a task's own text on the web page.
- `brain extract --all --force` takes finished cards again; `brain trash empty` works with very long paths; `brain capture` reads the clipboard on Linux.
- Sync warnings at session start are never cut off.

## 0.23.2 (2026-12-22)

Update with `brain update`. New here? Download `LyeusV-brainDev-0.23.2.zip` below, unpack it and follow [Install](https://github.com/LyeusV/brainDev#install). Coming from a trial version older than 0.23.1: make a new brain.

- Installing now warns when the `python` command does not work on your computer. Before, brain installed without a word and then remembered nothing, because its hooks could not run. `brain setup` and `brain doctor` check the same, and also notice the Microsoft Store placeholder on Windows.
- With a Python older than 3.10 brain says so, instead of failing with a long error.
- The file to download is named `LyeusV-brainDev-<version>.zip`.
- The README explains what to do when something does not work and how to report it.

## 0.23.1 (2026-12-22)

First public release: a demo to try before 1.0.
