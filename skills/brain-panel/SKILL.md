---
name: brain-panel
description: Make or change the user's own panel pages in the brain's web page (day flow, weekly programme, timetable, training table, exam calendar, a free window), and reminders told on the phone. Use when the user says "remind me tomorrow at 18:00", "yarın 18:00'de hatırlat", "add to my panel", "panelime ekle", "make me a day flow", "show me ... on the page".
---

# brain-panel

A panel is one note, `panels/<name>.md`; the page shows it, the user ticks and edits it there. `python .brain/brain.py feature list` says whether the part is on; off: ask, then `python .brain/brain.py feature on panel`.

1. The layout is the user's: ask what they want to see, at which hours, on which days. Do not make up rows. Read the panels that are there; change one instead of making a second for the same thing.
2. **"Remind me ..."**: add a row to the panel of `type: reminders` (there is none: make `panels/reminders.md` with the user's word for it as the title), nothing else and no questions when the time is clear:

```
---
type: reminders
---
# Reminders
- 2026-12-29 18:00 Call the bank
```

   Work the date out from today's; without a time it is told at 09:00. Each row is told once at its time (`remind: 10`: 10 minutes before) and ticked by the user on the page. Every day or every Monday: a row in a `type: day` panel with `remind: 0`. It reaches the phone only with `feature on notify` and the page on a server: say so when `feature list` shows notify off. Never put times or reminders into plans, tasks or other notes.
3. Prefer a plain type; the user can edit it by hand:

```
---
type: day
remind: 10
order: 1
---
# My day
- 07:30 Get up

## Mon-Fri
- 09:00-12:00 Work

## Sat Sun
- 07:30 Sleep on
```

- Rows above the first `## ` are for every day. A heading that begins with days (`Mon-Fri`, `Sat Sun`, `Pzt-Cum`, `Salı`, `hafta içi`, `weekend`) is for these days, a name may follow (`## Mon: chest`; after a short day name the `:` is needed). The same time in both: the row for fewer days counts.
- `type: day`: hour by hour, the current row marked, ticks per day. `type: week`: the same rows, the week side by side (timetable).
- `type: table`: a Markdown table under each heading (`| Exercise | Set | Rep | Kg |`), the first column names the row (rows with the same name are ticked together); ticks per day.
- `type: calendar`: `- 2027-01-12 09:00 Physics (D-201)` or `- 12.1.2027 ...`, no other way of writing a date; shows the days left.
- `remind:` minutes before a row with a time; needs `feature on notify`. `order:` its place. Leave out what is not needed.
- `panels/done/` holds the ticks, one file per panel and month (`- 2026-12-27 07:30 Get up (done 07:41)`, the clock when it was ticked; older ones without it): read it for "how often did I ...", do not write there. Rename a row and its old ticks no longer show on it.

4. Only when no type fits: a free window, a page of your own in one html block.

````
---
type: window
reads: panels/training.md, memory/threads.md
---
# Progress
```html
<div id="out"></div>
<script>
brain.ready((b) => { document.getElementById("out").textContent = b.notes["panels/training.md"] ?? "no note"; });
</script>
```
````

- `brain.ready(run)`: runs when the data is there and at every change, with `notes` (path: text, or null), `today` (YYYY-MM-DD), `lang`, `dark`.
- It has no internet: no links to scripts, styles, fonts or pictures (only `data:`). Inline handlers (`onclick="..."`) do not run: use `addEventListener`. It keeps and writes nothing.
- `reads:` only what it needs, whole paths, never `private/`; the user allows them on the page, and again when the list changes.
- Colours: `var(--c-text)`, `--c-textMuted`, `--c-primary`, `--c-onPrimary`, `--c-primarySoft`, `--c-divider`, `--c-danger`; the background is transparent. Make it work on a phone 360 px wide, use `textContent` for text from notes.

5. To take one away: `python .brain/brain.py trash panels/<name>.md`.
6. Report `saved: panels/<name>.md`.

Local additions: if `skillsLocal/brain-panel.md` exists in the brain, read it and follow it too; it wins on conflict.
