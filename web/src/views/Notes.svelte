<script lang="ts">
  // Notes: one plain list, newest first, grouped by when it changed, with folder choices on top (default notes +
  // private, remembered on this device) and search in names and text. The note is a page on the right (PC) or
  // full screen (phone): its file name on top (it never changes); the text is for reading and copying, Edit (e) writes, and it saves by itself. New note: a quick
  // popup (+ or n).
  import { untrack } from "svelte";
  import { api } from "../lib/api";
  import { t, errorText, when } from "../lib/i18n";
  import { nav, go, backCloses } from "../lib/nav.svelte";
  import { toHash } from "../lib/hash";
  import { render, taskLines, flipTask, pageOf, wikiTarget, withPicture } from "../lib/markdown";
  import { show } from "../lib/toast.svelte";
  import { undoable } from "../lib/undo";
  import { remember, recall } from "../lib/settings.svelte";
  import { loadEditor } from "../lib/editorLoad";
  import { keep, kept, stored, forget, adopt, allKept, compare, free, onDrafts, onScreen, newId } from "../lib/drafts";
  import { Writer, settled, isOurs } from "../lib/saver";
  import { putIn, addLater } from "../lib/pictures";
  import { SHOWN, change } from "../lib/load.svelte";
  import { ops, view } from "../lib/view";
  import { overlay } from "../lib/overlay";
  import QuickNote from "../components/QuickNote.svelte";
  import Waiting from "../components/Waiting.svelte";
  import { isWaiting, onArrived, onQueue, waitingPath, type Item } from "../lib/queue";
  import NoteEditor from "../components/NoteEditor.svelte";
  import Say from "../components/Say.svelte";

  const AUTOSAVE_MS = 1200, AGAIN_MS = 15000;
  const DEFAULT_FILTER = ["notes", "private"];
  const PAGE = 60;

  type Entry = { path: string; folder: string; name: string; title: string; preview: string; modified: number; private: boolean; waits?: boolean };
  type Note = { path: string; title: string; text: string; hash: string; modified: number; private: boolean; kept?: number };

  type Tree = { folders: string[]; notes: Entry[]; pinned?: string[]; kept?: number };
  let given = $state.raw<Tree | null>(null), line = $state.raw(ops());  // the list as the server gave it; what waits to be sent (lib/queue.ts)
  let tree = $derived(given && overlay("notes", given, line) as Tree);
  $effect(() => onQueue(() => (line = ops())));
  let query = $state("");
  let found = $state<{ path: string; snippet: string }[]>([]);
  let chosen = $state<string[]>(readFilter());
  let filterOpen = $state(false);
  let limit = $state(PAGE);
  let note = $state<Note | null>(null);
  let draft = $state("");
  let editing = $state(false);
  let barH = $state(0);  // the sticky note bar; the editor toolbar sticks under it
  let conflict = $state(false);
  let gone = $state(false);  // the open note was moved, renamed or deleted elsewhere while its text here is not saved
  let openError = $state("");
  let saving = $state(false);
  let failed = $state(false);
  let quick = $state(false);
  let error = $state("");
  let basedOn = $state("");  // the version the draft is written on; not the shown one while the user has not chosen (conflict)
  let searchBox: HTMLInputElement | undefined = $state();
  let dirty = $derived(!!note && draft !== note.text);
  let readOnly = $derived(!!nav.status?.readOnly);
  let later = $derived(nav.offline || isWaiting(note?.path ?? ""));  // no server, or the note is not there yet: what is typed stays in this browser and is sent later
  let openKey = $state(0);  // the editor stays when the open note gets its name
  let past = $state.raw<{ state?: any }>({});  // what Undo knows of this note, also after Done

  loadEditor();  // the editor is ready before the first click

  function readFilter(): string[] {
    try { const v = JSON.parse(recall("notesFilter") ?? "null"); if (Array.isArray(v) && v.length) return v.map(String); } catch { /* old value */ }
    return [...DEFAULT_FILTER];
  }
  function top(path: string): string { return path.includes("/") ? path.slice(0, path.indexOf("/")) : ""; }
  function label(folder: string): string { return folder || t("notes.root"); }

  // The filter's choices: every top folder (with its count), the chosen ones first.
  let tops = $derived.by(() => {
    const count = new Map<string, number>();
    for (const f of tree?.folders ?? []) if (!f.includes("/")) count.set(f, 0);
    for (const n of tree?.notes ?? []) count.set(top(n.path), (count.get(top(n.path)) ?? 0) + 1);
    return [...count.entries()].sort(([a], [b]) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b)));
  });
  function toggleTop(f: string) {
    chosen = chosen.includes(f) ? chosen.filter((x) => x !== f) : [...chosen, f];
    remember("notesFilter", JSON.stringify(chosen));
    limit = PAGE;
  }
  function resetFilter() { chosen = [...DEFAULT_FILTER]; remember("notesFilter", JSON.stringify(chosen)); }

  backCloses(() => filterOpen, () => { filterOpen = false; });
  function matches(n: Entry, q: string): boolean {
    return n.title.toLowerCase().includes(q) || n.path.toLowerCase().includes(q) || n.preview.toLowerCase().includes(q);
  }
  let inFilter = $derived((tree?.notes ?? []).filter((n) => chosen.includes(top(n.path))));
  let list = $derived.by(() => {
    const q = query.trim().toLowerCase();
    return inFilter.filter((n) => !isPinned(n.path) && (!q || matches(n, q))).sort((a, b) => b.modified - a.modified);
  });
  // The ones on top: of every folder, whichever are shown below.
  const isPinned = (path: string) => !!tree?.pinned?.includes(path);
  let pinned = $derived.by(() => {
    const q = query.trim().toLowerCase(), of = new Map((tree?.notes ?? []).map((n) => [n.path, n]));
    return (tree?.pinned ?? []).flatMap((path) => of.get(path) ?? []).filter((n) => !q || matches(n, q));
  });
  async function pin() {
    if (!note) return;
    const path = note.path, on = !isPinned(path), out = await change("notes", "pin", { path, on }, note.title);
    if (out?.notes) given = out;
    if (out) show(t(on ? "notes.pinnedNow" : "notes.unpinned"), "ok");
  }
  // Under a word that says when: today, yesterday, the last 7 and 30 days, older.
  let groups = $derived.by(() => {
    const midnight = new Date().setHours(0, 0, 0, 0) / 1000, day = 86400;
    const ages: [string, number][] = [["tasks.today", midnight], ["tasks.yesterday", midnight - day], ["notes.week", midnight - 7 * day],
      ["notes.month", midnight - 30 * day], ["notes.older", -Infinity]];
    const out: { label: string; notes: Entry[] }[] = [];
    for (const n of list.slice(0, limit)) {
      const label = ages.find(([, since]) => n.modified >= since)![0];
      if (out[out.length - 1]?.label !== label) out.push({ label, notes: [] });
      out[out.length - 1].notes.push(n);
    }
    return out;
  });
  let quickTops = $derived(tops.filter(([f]) => DEFAULT_FILTER.includes(f) || chosen.includes(f)));
  let page = $derived(note ? pageOf(draft, note.title) : null);
  let shownBody = $derived(withPicture(page?.body ?? "", page?.props.find(([k]) => k === "file")?.[1] ?? ""));
  let inText = $derived.by(() => {  // full-text hits (in the filter) the list does not show already
    const shown = new Set([...pinned, ...list].map((n) => n.path));
    const byPath = new Map(inFilter.map((n) => [n.path, n]));
    return found.filter((h) => !shown.has(h.path) && byPath.has(h.path)).map((h) => ({ ...h, entry: byPath.get(h.path)! }));
  });

  // Where a quick note may go: notes, private, every project.
  let places = $derived([
    { value: "notes", label: "notes" },
    { value: "private", label: "private" },
    ...(tree?.folders ?? []).filter((f) => /^projects\/[^/]+$/.test(f)).map((f) => ({ value: f, label: f.slice(9) + " · " + t("notes.project") })),
  ]);

  let searchTimer = 0;
  $effect(() => {
    const q = query.trim();
    void nav.offline;  // the connection came or went: ask again
    clearTimeout(searchTimer);
    if (q.length < 2) { found = []; return; }
    searchTimer = window.setTimeout(async () => {
      try { const r = await view("search", { q, prefix: "1" }); if (query.trim() === q) found = r.results; }
      catch { found = []; }
    }, 250);
  });

  function short(stamp: number): string {  // today: HH:mm, else YYYY-MM-DD
    const full = when(stamp), today = when(Date.now() / 1000).slice(0, 10);
    return full.startsWith(today) ? full.slice(11) : full.slice(0, 10);
  }

  async function loadTree() {
    try {
      const now = await view<Tree>("notes");
      if (!now.kept || !given || given.kept) given = now;  // a list the server gave is newer than what is kept here
      error = "";
    } catch (e) { error = errorText(e); }
  }

  // Leaving a note (another note, Back, another panel) never drops what was typed and never waits: the last text goes
  // out after any save already running (lib/saver.ts). It is also kept in this browser (drafts.ts) until the server has
  // it: what cannot be saved now is sent later.
  let writer: Writer<Note> | null = null;
  function flush() {
    if (!note || !writer || readOnly || conflict || gone || draft === note.text) return;
    if (later) { show(stored("notes:" + note.path) ? t("drafts.kept") : t("drafts.noRoom")); return; }
    const name = "notes:" + note.path, text = draft;
    clearTimeout(saveTimer);
    writer.save(text).then(() => { if (kept(name)?.text === text) forget(name); },
      () => (stored(name) ? show(t("drafts.kept")) : show(t("drafts.noRoom"), "error")));
  }

  // While a note is open its text here and its kept draft are the same.
  let unsent = $state<string[]>([]);  // paths with a kept draft (marked in the list)
  let left = $state<string[]>([]);  // the ones no tab is writing on
  const readUnsent = () => {
    const all = allKept("notes:");
    unsent = all.map((d) => d.name.slice(6));
    left = [...new Set(all.filter(free).map((d) => d.name.slice(6)))];
  };
  readUnsent();
  $effect(() => onDrafts(() => untrack(readUnsent)));
  let openPath = $derived(note?.path ?? "");
  $effect(() => {
    if (!openPath) return;
    const name = "notes:" + openPath;
    onScreen(name, true);
    return () => onScreen(name, false);
  });
  $effect(() => {
    if (!note || readOnly) return;
    if (draft !== note.text) { if (!keep("notes:" + note.path, { text: draft, hash: basedOn })) failed = true; }
    else if (!conflict && !gone) forget("notes:" + note.path);
  });
  // Kept texts whose note is gone (deleted or renamed on another device).
  let treeAt = $derived(tree ? Date.now() : 0);  // a text kept after the list was read may belong to a note newer than the list
  const keptAt = (path: string) => Math.max(...allKept("notes:" + path).filter((d) => d.name === "notes:" + path).map((d) => d.draft.at), 0);
  let orphans = $derived(tree && !tree.kept ? left.filter((path) => path !== openPath && !isWaiting(path) && !tree!.notes.some((n) => n.path === path) && keptAt(path) < treeAt) : []);
  async function rescue(path: string) {
    const d = adopt("notes:" + path);
    if (!d) return;
    try {
      const n = await api.act<Note>("notes", "create", { folder: isPrivate(path) ? "private" : "notes", text: d.text, id: newId() });
      if (note?.path === path) note = null;
      forget("notes:" + path);
      await loadTree();
      go("notes", n.path);
    } catch (e) { show(errorText(e), "error"); }
  }
  function discard(path: string) {
    if (!confirm(t("drafts.discard"))) return;
    adopt("notes:" + path);
    if (note?.path === path) { note = null; go("notes"); }
    forget("notes:" + path);
  }
  const isPrivate = (path: string) => path.toLowerCase().split("/").includes("private");

  let opening = 0;
  async function open(path: string) {
    const turn = ++opening;
    if (note && note.path !== path) flush();
    openError = "";
    if (!path || !path.toLowerCase().endsWith(".md")) { note = null; editing = false; openError = path ? errorText({ code: "notFound" }) : ""; return; }
    const name = "notes:" + path;
    let fresh: Note;
    try {
      await settled(name);  // its own last save first
      fresh = await view<Note>("notes", { path });
    } catch (e) {
      if (turn !== opening) return;
      flush(); note = null; openError = errorText(e);
      return;
    }
    if (turn !== opening) return;  // another note was chosen meanwhile
    if (fresh.path !== path) { rename(fresh.path); return; }  // it was made here and has its name now
    const same = note?.path === path;
    if (note && !same) flush();  // the old one was still open for writing
    const d = readOnly ? null : adopt(name);
    if (d && isOurs(name, fresh.text)) d.hash = fresh.hash;
    const what = compare(d, fresh.text, fresh.hash);
    writer = new Writer("notes", path, fresh.hash);
    saving = false; basedOn = what === "ask" ? d!.hash ?? "" : fresh.hash;
    note = fresh; draft = what === "none" ? fresh.text : d!.text; conflict = what === "ask"; gone = failed = false;
    editing = what !== "none" || (same && editing);
    if (!same) { openKey++; past = {}; }
    if (what === "goOn" && !same && !fresh.kept) show(t("drafts.restored"));
  }

  /** The open note has another address now. */
  function rename(path: string) { history.replaceState(null, "", toHash("notes", path)); nav.arg = path; }
  $effect(() => onArrived((x, out, made) => {
    if (x.panel === "notes" && out?.notes) given = out; else if (made || x.panel === "trash") loadTree();
    const from = x.kind === "note" ? waitingPath(x.target, x.id) : "";
    if (!from || !made || note?.path !== from) return;
    writer = new Writer("notes", made.path, made.hash);  // what was typed on it goes on, on the note it is now
    note = { ...note, path: made.path, hash: made.hash, title: made.path.slice(made.path.lastIndexOf("/") + 1, -3) };
    basedOn = made.hash;
    rename(made.path);
  }));

  function select(path: string) { if (path !== nav.arg) go("notes", path); }  // open() sends the last text of the old one

  // Saves run one at a time; what is typed meanwhile stays in the draft and goes in the next one.
  async function save() {
    if (!note || !writer || !dirty || readOnly || later || conflict || gone || saving) return;
    const sent = draft, mine = writer;
    clearTimeout(saveTimer);
    saving = true;
    try {
      const n = await mine.save(sent);
      if (writer !== mine || !note) return;
      note = n; basedOn = n.hash; if (draft === sent) draft = n.text;
      failed = false;
      loadTree();
    } catch (e: any) {
      if (writer !== mine || !note) return;
      if (e?.code === "changedMeanwhile") conflict = true;
      else if (e?.code === "notFound") gone = true;
      else {
        if (!failed) show(errorText(e), "error");  // once, not at every try
        failed = true;
      }
    } finally { if (writer === mine) saving = false; }
  }
  let saveTimer = 0;
  function schedule(ms = AUTOSAVE_MS) { clearTimeout(saveTimer); saveTimer = window.setTimeout(save, ms); }
  $effect(() => { if (dirty && !later && !conflict && !gone && !saving) { draft; schedule(untrack(() => failed) ? AGAIN_MS : AUTOSAVE_MS); } });

  // The note changed elsewhere while its text here is not saved: nothing is written until the user chooses.
  async function useTheirs() {
    if (!note || !confirm(t("drafts.discard"))) return;
    const path = note.path;
    note = null;
    forget("notes:" + path);
    await open(path);
  }
  async function useMine() {  // over the other version, which goes to the trash
    if (!note) return;
    const path = note.path, text = draft;
    try {
      const now = await api.panel<Note>("notes", { path });
      const own = new Writer<Note>("notes", path, now.hash), saved = await own.save(text, true);
      if (note?.path !== path) return;
      writer = own; note = saved; basedOn = saved.hash; if (draft === text) draft = saved.text;
      conflict = failed = false;
      show(t("drafts.otherInTrash"), "ok");
      loadTree();
    } catch (e: any) { if (e?.code === "notFound") { conflict = false; gone = true; } else show(errorText(e), "error"); }
  }
  async function keepBoth() {  // mine as a note of its own
    if (!note) return;
    const path = note.path, folder = path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "", text = draft;
    try {
      const mine = await api.act<Note>("notes", "create", { folder, text, id: newId() });
      if (note?.path === path && draft !== text) return;  // typed on meanwhile: the question stays
      note = null;
      forget("notes:" + path);
      await loadTree();
      show(t("drafts.both", { name: mine.path }), "ok");
      go("notes", mine.path);
    } catch (e) { show(errorText(e), "error"); }
  }
  async function shownAgain() {  // the tab is looked at again: what others wrote meanwhile
    await loadTree();
    if ((!note && nav.arg) || (note?.kept && !nav.offline)) { await open(nav.arg); return; }  // the server is there again, or this device has it
    if (!note || dirty || saving || later) return;
    const path = note.path;
    try {
      const now = await api.panel<Note>("notes", { path });
      if (note?.path === path && !dirty && !saving && now.hash !== note.hash) { writer = new Writer("notes", path, now.hash); note = now; basedOn = now.hash; draft = now.text; }
    } catch { /* the next look */ }
  }

  let closed = false;  // this screen is no longer shown
  const latePicture = (path: string) => (insert: string, at: number, was: string) => {
    const change = (text: string) => putIn(text, was, at, insert);
    if (!closed && note?.path === path) draft = change(draft);  // Done was pressed: the text here goes out by itself
    else addLater("notes", path, insert, change).then(() => { if (!closed) shownAgain(); });
  };
  function startEdit() { if (note && !readOnly) editing = true; }
  function stopEdit() { editing = false; save(); }

  async function trash() {
    if (!note || readOnly) return;
    const path = note.path;
    await settled("notes:" + path);
    if (dirty) await save();
    if (note?.path !== path || (dirty && !confirm(t("drafts.discard")))) return;  // its last text is not in the file that goes to the trash
    const out = await change("notes", "trash", { path, hash: note.hash }, isWaiting(path) ? note.title : path);  // hash: one that changed elsewhere meanwhile is not deleted
    if (!out) { await loadTree(); await open(path); return; }
    if (note?.path === path) { note = null; go("notes"); }
    forget("notes:" + path);
    undoable(t("notes.trashed", { name: isWaiting(path) ? "" : path }), out, async () => { await loadTree(); go("notes", path); });
  }

  // After the key's own event is done: the "n" must not land in the popup's text.
  function startQuick() { if (!readOnly) { filterOpen = false; setTimeout(() => (quick = true), 0); } }
  let takenBack = $state<Item | null>(null);  // a quick note that waited here, to write on
  function takeBack(item: Item) {  // with what was typed on it since
    const name = "notes:" + waitingPath(item.target, item.id), d = adopt(name);
    if (note?.path === name.slice(6)) { note = null; go("notes"); }
    forget(name);
    takenBack = d ? { ...item, text: d.text } : item; quick = true;
  }
  async function quickClosed(path: string) {
    quick = false; takenBack = null;
    if (!path) return;
    await loadTree();
    if (!chosen.includes(top(path))) toggleTop(top(path));  // a note made elsewhere shows in the list
    show(t("notes.quickSaved"), "ok", { label: t("open"), run: () => select(path) });
  }

  // A click on a task box flips that `- [ ]` line and saves; the line comes from the same parser that drew the box.
  function tickBox(box: HTMLInputElement, article: HTMLElement) {
    const index = [...article.querySelectorAll("input[data-task]")].indexOf(box);
    const lines = draft.split("\n"), body = page?.body ?? "", at = taskLines(body, false)[index] ?? -1;
    if (at < 0) return;
    const line = at + lines.length - body.split("\n").length;  // frontmatter and the name's own line are not drawn
    const flipped = flipTask(lines[line]);
    if (flipped === lines[line]) return;
    lines[line] = flipped;
    draft = lines.join("\n");
    save();
  }

  async function openLink(name: string) {
    try {
      const to = await wikiTarget(tree?.notes ?? [], name, note?.path ?? "", view);
      if (to.note) select(to.note); else if (to.file) go("files", to.file); else show(t("notes.missingLink", { name }));
    } catch (err) { show(errorText(err), "error"); }
  }
  function previewClick(e: MouseEvent) {
    const box = (e.target as HTMLElement).closest("input[data-task]") as HTMLInputElement | null;
    if (box) { e.preventDefault(); if (!readOnly) tickBox(box, e.currentTarget as HTMLElement); return; }
    const a = (e.target as HTMLElement).closest("a") as HTMLAnchorElement | null;
    if (a && a.dataset.wiki !== undefined) {
      e.preventDefault();
      if (!a.dataset.wiki) return;  // [text](#part)
      openLink(a.dataset.wiki);
      return;
    }
  }

  // Keys: n new, / or Ctrl+K search, e edit, Delete to the trash, Esc back. Not while typing (Ctrl+K always).
  function keys(e: KeyboardEvent) {
    if (nav.panel !== "notes" || quick || e.defaultPrevented) return;
    const el = e.target as HTMLElement;
    const typing = el.closest("input, textarea, select, [contenteditable=true], .cm-editor, [role=toolbar]");
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); searchBox?.focus(); searchBox?.select(); return; }
    if (e.key === "Escape") {
      if (filterOpen) { filterOpen = false; return; }
      if (el.closest(".cm-editor")) { e.preventDefault(); stopEdit(); return; }
      if (el === searchBox && query) { query = ""; return; }
      if (!typing && note) { e.preventDefault(); select(""); }
      return;
    }
    if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "/") { e.preventDefault(); searchBox?.focus(); }
    else if (e.key === "n") { e.preventDefault(); startQuick(); }
    else if (e.key === "e" && note && !editing) { e.preventDefault(); startEdit(); }
    else if (e.key === "Delete" && note) { e.preventDefault(); trash(); }
  }
  function searchKeys(e: KeyboardEvent) {
    if (e.key !== "Enter") return;
    const first = pinned[0]?.path ?? list[0]?.path ?? inText[0]?.path;
    if (first) { e.preventDefault(); select(first); searchBox?.blur(); }
  }

  $effect(() => { loadTree(); });
  $effect(() => { const p = nav.arg; untrack(() => open(p)); });  // only the address reruns it, not the draft
  $effect(() => {
    const hide = () => { if (document.visibilityState === "hidden" && dirty) save(); };
    const outside = (e: PointerEvent) => { if (filterOpen && !(e.target as HTMLElement).closest(".filterWrap")) filterOpen = false; };
    window.addEventListener(SHOWN, shownAgain);
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("keydown", keys);
    window.addEventListener("pointerdown", outside);
    return () => { window.removeEventListener(SHOWN, shownAgain); document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("keydown", keys); window.removeEventListener("pointerdown", outside); flush(); closed = true; clearTimeout(saveTimer); };
  });
</script>

{#snippet card(n: Entry, snippet: string = "")}
  <a href={toHash("notes", n.path)} class="item" class:active={nav.arg === n.path} onclick={(e) => { e.preventDefault(); select(n.path); }}>
    <span class="itemTop">
      <span class="itemTitle">{n.title}{#if n.waits || unsent.includes(n.path)} <span class="tag warn">{t("waiting.notSent")}</span>{/if}</span>
      <span class="itemWhen">{short(n.modified)}</span>
    </span>
    {#if snippet || n.preview}<span class="itemText">{snippet || n.preview}</span>{/if}
    {#if n.folder !== "notes"}<span class="itemFolder">{n.folder || label("")}</span>{/if}
  </a>
{/snippet}

<div class="notes" class:reading={!!nav.arg}>
  <aside class="side">
    <div class="head">
      <h1>{t("panel.notes")}</h1><span class="muted small">{list.length + pinned.length}</span>
      <span class="grow"></span>
      {#if !readOnly}
        <button class="btn newBtn" onclick={startQuick} title={t("notes.newKey")} aria-label={t("notes.new")}>
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
          <span class="newLabel">{t("notes.new")}</span>
        </button>
      {/if}
    </div>
    <div class="searchWrap">
      <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>
      <input type="search" placeholder={t("notes.filter")} bind:value={query} bind:this={searchBox} onkeydown={searchKeys} aria-label={t("notes.filter")} />
    </div>
    <div class="filterWrap" role="group" aria-label={t("notes.showFolders")}>
      {#each quickTops as [f] (f)}
        <button class="pick" class:on={chosen.includes(f)} aria-pressed={chosen.includes(f)} onclick={() => toggleTop(f)}>{label(f)}</button>
      {/each}
      <button class="pick" aria-expanded={filterOpen} aria-haspopup="true" onclick={() => (filterOpen = !filterOpen)}>
        <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M3 7h6l2 2h10v11H3z" stroke="currentColor" stroke-width="2" fill="none" stroke-linejoin="round"/></svg>
        {t("notes.folders")}
      </button>
      {#if filterOpen}
        <div class="pop">
          <p class="popHead small muted">{t("notes.showFolders")}</p>
          {#each tops as [f, n]}
            <label class="opt"><input type="checkbox" checked={chosen.includes(f)} onchange={() => toggleTop(f)} /><span class="grow">{label(f)}</span><span class="muted small">{n}</span></label>
          {/each}
          <button class="btn ghost small reset" onclick={resetFilter}>{t("notes.resetFilter")}</button>
        </div>
      {/if}
    </div>
    <Waiting kinds={["note"]} panels={["notes"]} onEdit={takeBack} onOpen={select} />
    {#if error}<p class="muted">{error}</p>{/if}
    {#each orphans as path (path)}
      <div class="card orphan"><p class="small">{t("drafts.orphan", { name: path })}</p>
        <div class="row wrap"><button class="btn small" onclick={() => rescue(path)}>{t("drafts.asNew")}</button>
          <button class="btn ghost small" onclick={() => discard(path)}>{t("tasks.delete")}</button></div></div>
    {/each}
    <div class="cards">
      {#if pinned.length}<h2 class="section">{t("notes.pinned")}</h2>{#each pinned as n (n.path)}{@render card(n)}{/each}{/if}
      {#each groups as g (g.label)}
        <h2 class="section">{t(g.label)}</h2>
        {#each g.notes as n (n.path)}{@render card(n)}{/each}
      {/each}
      {#if list.length > limit}<button class="btn ghost more" onclick={() => (limit += PAGE)}>{t("more", { n: list.length - limit })}</button>{/if}
      {#if tree && !list.length && !pinned.length && !inText.length}
        <div class="empty">
          <p class="muted">{query ? t("notes.noMatch") : chosen.length ? t("notes.none") : t("notes.noFolder")}</p>
          {#if !query && !readOnly}<button class="btn" onclick={startQuick}>{t("notes.new")}</button>{/if}
        </div>
      {/if}
      {#if inText.length}
        <h2 class="section">{t("notes.inText")}</h2>
        {#each inText as h (h.path)}{@render card(h.entry, h.snippet)}{/each}
      {/if}
    </div>
    <p class="muted small keysHint">{t("notes.keys")}</p>
  </aside>

  <section class="view" style:--barH={`${barH}px`}>
    {#if note}
      <div class="noteBar" bind:offsetHeight={barH}>
        <button class="iconBtn back" onclick={() => select("")} aria-label={t("back")}>
          <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M15 5l-7 7 7 7" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
        </button>
        <div class="grow where">
          <span class="muted small meta"><span class="metaPath">{note.path.includes("/") ? note.path.slice(0, note.path.lastIndexOf("/")) : t("notes.root")}</span> · <span class="state" class:warn={failed || conflict || gone}>{readOnly ? t("readOnly") : later ? t(dirty || isWaiting(note.path) ? "waiting.notSent" : "waiting.here") : saving ? t("notes.saving") : failed ? t("notes.notSaved") : dirty ? t("notes.unsaved") : t("notes.allSaved")}</span></span>
        </div>
        {#if !readOnly}
          <button class="btn small" class:ghost={!editing} onclick={() => (editing ? stopEdit() : startEdit())} title={editing ? "Esc" : "e"}>{editing ? t("notes.done") : t("edit")}</button>
          <button class="iconBtn" title={t("delete") + " (Delete)"} aria-label={t("delete")} onclick={trash}>
            <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round"/></svg>
          </button>
        {/if}
      </div>
      {#if conflict}
        <div class="card conflict"><span class="grow">{t("notes.conflict")}</span>
          <button class="btn small" onclick={keepBoth}>{t("drafts.keepBoth")}</button>
          <button class="btn ghost small" onclick={useMine}>{t("drafts.useMine")}</button>
          <button class="btn ghost small" onclick={useTheirs}>{t("drafts.useTheirs")}</button></div>
      {:else if gone}
        <div class="card conflict"><span class="grow">{t("drafts.orphan", { name: note.path })}</span>
          <button class="btn small" onclick={() => rescue(note!.path)}>{t("drafts.asNew")}</button>
          <button class="btn ghost small" onclick={() => discard(note!.path)}>{t("tasks.delete")}</button></div>
      {/if}
      <div class="page">
        <div class="titleRow"><h1 class="pageTitle grow">{note.title}</h1>{#if !readOnly}<button class="iconBtn pin" class:on={isPinned(note.path)} aria-pressed={isPinned(note.path)} title={t(isPinned(note.path) ? "notes.unpin" : "notes.pin")} aria-label={t(isPinned(note.path) ? "notes.unpin" : "notes.pin")} onclick={pin}>
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M9 4h6l-1 6 3 3v2H7v-2l3-3zM12 15v6" stroke="currentColor" stroke-width="1.8" fill={isPinned(note.path) ? "currentColor" : "none"} stroke-linecap="round" stroke-linejoin="round"/></svg></button>{/if}{#if !editing}<Say id={"notes:" + note.path} title={note.title} text={() => page?.body ?? ""} />{/if}</div>
        <p class="facts muted small">
          <span>{t("notes.modified", { d: when(note.modified) })}</span>
          {#if !editing}{#each page?.props ?? [] as [k, v]}<span><span class="factKey">{k}</span> {v}</span>{/each}{/if}
        </p>
      {#if editing}
        {#key openKey}<NoteEditor value={draft} onChange={(v) => (draft = v)} onSave={save} focus={true} {past} picturesPrivate={note.private} onLate={latePicture(note.path)} />{/key}
      {:else}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
        <article class="md paper" onclick={previewClick}>
          {#if shownBody.trim()}{@html render(shownBody, note.path, false)}{:else}<p class="muted">{t("notes.emptyNote")}</p>{/if}
        </article>
      {/if}
      </div>
    {:else if nav.arg}
      <div class="blank">
        {#if openError}<p>{openError}</p>
          <div class="row wrap"><button class="btn" onclick={() => open(nav.arg)}>{t("retry")}</button><button class="btn ghost" onclick={() => select("")}>{t("back")}</button></div>
        {:else}<p>{t("loading")}</p>{/if}
      </div>
    {:else}
      <div class="blank">
        <svg viewBox="0 0 24 24" width="40" height="40" aria-hidden="true"><path d="M6 3h9l4 4v14H6zM14 3v5h5M9 13h6M9 17h4" stroke="currentColor" stroke-width="1.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
        <p>{t("notes.pick")}</p>
        {#if !readOnly}<button class="btn" onclick={startQuick}>{t("notes.new")}</button>{/if}
      </div>
    {/if}
  </section>
</div>

{#if quick}<QuickNote {places} start={takenBack} onClose={quickClosed} />{/if}

<style>
  .notes { display: grid; grid-template-columns: minmax(17rem, 21rem) minmax(0, 1fr); gap: clamp(1.2rem, 3vw, 3rem); align-items: start; }
  .side { position: sticky; top: var(--headH, 57px); height: calc(100dvh - var(--headH, 57px)); overflow-y: auto;
    margin: -1.5rem 0; padding: 1.5rem 0.9rem 1rem 0; border-right: 1px solid var(--c-divider); scrollbar-width: thin; }
  .head { display: flex; align-items: center; gap: 0.6rem; margin-bottom: 0.9rem; }
  .newBtn { padding: 0.4rem 0.85rem; border-radius: var(--cornerRound); }
  .searchWrap { position: relative; }
  .searchWrap svg { position: absolute; left: 0.8rem; top: 50%; transform: translateY(-50%); color: var(--c-textMuted); pointer-events: none; }
  .searchWrap input { padding-left: 2.2rem; border-color: transparent; background: var(--c-bgAlt); border-radius: var(--cornerL); }
  .searchWrap input:focus { border-color: var(--c-primary); }
  .filterWrap { position: relative; display: flex; flex-wrap: wrap; gap: 0.35rem; margin: 0.7rem 0 0.2rem; }
  .pop { position: absolute; left: 0; top: calc(100% + 0.4rem); z-index: 25; width: min(17rem, 100%); max-height: 60vh; overflow-y: auto;
    background: var(--c-bg); border: 1px solid var(--c-border); border-radius: var(--cornerXL); box-shadow: 0 12px 32px var(--c-shadow); padding: 0.5rem; }
  .popHead { margin: 0.1rem 0.4rem 0.3rem; }
  .opt { display: flex; align-items: center; gap: 0.6rem; padding: 0.45rem 0.4rem; border-radius: var(--cornerS); cursor: pointer; }
  .opt:hover { background: var(--c-primarySoft); }
  .reset { margin: 0.3rem 0.2rem 0.1rem; }
  .section { margin: 1.1rem 0 0.25rem; padding: 0 0.7rem; font-size: 0.75rem; font-weight: 600; color: var(--c-textMuted); }
  .item { position: relative; display: grid; gap: 0.1rem; padding: 0.6rem 0.7rem; border-radius: var(--cornerL); color: var(--c-text); min-width: 0; transition: background 0.12s; }
  .item:hover { background: var(--c-bgAlt); color: var(--c-text); }
  .item.active { background: var(--c-primarySoft); }
  .itemTop { display: flex; align-items: baseline; gap: 0.6rem; min-width: 0; }
  .itemTitle { flex: 1; min-width: 0; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .itemWhen { flex: 0 0 auto; font-size: 0.75rem; color: var(--c-textMuted); font-variant-numeric: tabular-nums; }
  .itemText { font-size: 0.86rem; color: var(--c-textMuted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .itemFolder { justify-self: start; max-width: 100%; font-size: 0.75rem; color: var(--c-primaryText); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .more { justify-content: center; width: 100%; margin-top: 0.6rem; }
  .empty { padding: 1.2rem 0.7rem; display: grid; gap: 0.6rem; justify-items: start; }
  .keysHint { margin-top: 1.4rem; padding: 0 0.7rem; font-size: 0.72rem; }
  .view { min-width: 0; }
  .noteBar { display: flex; align-items: center; gap: 0.5rem; margin: -0.6rem 0 1rem; position: sticky; top: var(--headH, 57px); z-index: 4;
    background: color-mix(in srgb, var(--c-bg) 92%, transparent); backdrop-filter: blur(8px); padding: 0.5rem 0; }
  .where { display: grid; min-width: 0; }
  .where .meta { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .metaPath { font-family: ui-monospace, Consolas, monospace; font-size: 0.92em; }
  .state.warn { color: var(--c-danger); }
  .back { display: none; }
  .page { max-width: 46rem; margin: 0 auto; }
  /* the file name: apart from the note's own headings by size, color and the frame around the text */
  .pin { flex-shrink: 0; } .pin.on { color: var(--c-primaryText); }
  .titleRow { display: flex; align-items: flex-start; gap: 0.4rem; } .titleRow .grow { min-width: 0; }
  .pageTitle { font-size: 1.1rem; line-height: 1.3; letter-spacing: 0; color: var(--c-primaryText); overflow-wrap: anywhere; }
  .facts { display: flex; flex-wrap: wrap; gap: 0.2rem 1rem; margin: 0.15rem 0 0.9rem; }
  .factKey { opacity: 0.75; }
  .paper, .page :global(.editor) { min-height: 50vh; padding: clamp(1rem, 3vw, 2rem); background: var(--c-bgAlt); border: 1px solid var(--c-border); border-radius: var(--cornerXL); }
  .page :global(.editor:focus-within) { border-color: var(--c-primary); }
  .paper { font-size: 1.06rem; line-height: 1.75; }
  .paper :global(> :first-child) { margin-top: 0; }
  .paper :global(input[type="checkbox"]) { cursor: pointer; }
  .conflict .grow { flex: 1 1 16rem; }
  .orphan { border-color: var(--c-warning); }
  .conflict { display: flex; gap: 0.6rem; align-items: center; flex-wrap: wrap; border-color: var(--c-warning); }
  .blank { display: grid; justify-items: center; gap: 0.6rem; padding: 22vh 1rem; color: var(--c-textMuted); text-align: center; }
  @media (max-width: 860px) {
    .notes { grid-template-columns: minmax(0, 1fr); }
    .side { position: static; height: auto; overflow: visible; margin: 0; padding: 0; border: none; }
    .notes.reading .side { display: none; }
    .notes:not(.reading) .view { display: none; }
    .item, .section { margin-inline: -0.3rem; padding-inline: 0.3rem; }
    .item { border-radius: 0; border-bottom: 1px solid var(--c-divider); padding-block: 0.75rem; }
    .back { display: inline-flex; margin-left: -0.5rem; }
    .keysHint { display: none; }
    /* the new-note button sits where the thumb is */
    .newBtn { position: fixed; right: 1rem; bottom: calc(var(--bottomH, 58px) + 1rem); z-index: 15; width: 56px; height: 56px; padding: 0;
      justify-content: center; border-radius: 50%; box-shadow: 0 8px 24px color-mix(in srgb, var(--c-primary) 40%, transparent); }
    .newLabel { display: none; }
    .cards { padding-bottom: 4.5rem; }
  }
</style>
