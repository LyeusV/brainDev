<script lang="ts">
  // Notes: one plain list, newest first, grouped by when it changed, with folder choices on top (default notes +
  // private, remembered on this device) and search in names and text. The note is a page on the right (PC) or
  // full screen (phone): its file name on top (it never changes); the text is for reading and copying, Edit (e) writes, and it saves by itself. New note: a quick
  // popup (+ or n).
  import { untrack } from "svelte";
  import { api, ApiError } from "../lib/api";
  import { t, errorText, when } from "../lib/i18n";
  import { nav, go, backCloses } from "../lib/nav.svelte";
  import { render, taskLines, flipTask, pageOf, linked } from "../lib/markdown";
  import { show } from "../lib/toast.svelte";
  import { undoable } from "../lib/undo";
  import { remember, recall } from "../lib/settings.svelte";
  import { loadEditor } from "../lib/editorLoad";
  import { keep, kept, forget, allKept, compare, onDrafts, newId } from "../lib/drafts";
  import { onScreen } from "../lib/resend";
  import { SHOWN } from "../lib/load.svelte";
  import QuickNote from "../components/QuickNote.svelte";

  const AUTOSAVE_MS = 1200;
  const DEFAULT_FILTER = ["notes", "private"];
  const PAGE = 60;

  type Entry = { path: string; folder: string; name: string; title: string; preview: string; modified: number; private: boolean };
  type Note = { path: string; title: string; text: string; hash: string; modified: number; private: boolean };

  let tree = $state<{ folders: string[]; notes: Entry[] } | null>(null);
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
  let saving = $state(false);
  let failed = $state(false);
  let quick = $state(false);
  let error = $state("");
  let editNext = false;
  let searchBox: HTMLInputElement | undefined = $state();
  let dirty = $derived(!!note && draft !== note.text);
  let readOnly = $derived(!!nav.status?.readOnly);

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
    return inFilter.filter((n) => !q || matches(n, q)).sort((a, b) => b.modified - a.modified);
  });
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
  let inText = $derived.by(() => {  // full-text hits (in the filter) the list does not show already
    const shown = new Set(list.map((n) => n.path));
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
    clearTimeout(searchTimer);
    if (q.length < 2) { found = []; return; }
    searchTimer = window.setTimeout(async () => {
      try { const r = await api.panel("search", { q, prefix: "1" }); if (query.trim() === q) found = r.results; }
      catch { found = []; }
    }, 250);
  });

  function short(stamp: number): string {  // today: HH:mm, else YYYY-MM-DD
    const full = when(stamp), today = when(Date.now() / 1000).slice(0, 10);
    return full.startsWith(today) ? full.slice(11) : full.slice(0, 10);
  }

  async function loadTree() {
    try { tree = await api.panel("notes"); error = ""; } catch (e) { error = errorText(e); }
  }

  // Leaving a note (another note, Back, another panel) never drops what was typed: the last text goes out at once,
  // after any save already running, with the newest version of that note.
  // It is also kept in this browser (drafts.ts) until the server has it: what cannot be saved now is sent later.
  let inflight: Promise<unknown> = Promise.resolve();
  const hashes: Record<string, string> = {};
  function flush() {
    if (!note || readOnly || conflict || draft === note.text) return;
    const path = note.path, text = draft, opened = note.hash;
    clearTimeout(saveTimer);
    inflight = inflight.then(() => api.act<Note>("notes", "save", { path, text, hash: hashes[path] ?? opened })
      .then((n) => { hashes[path] = n.hash; if (kept("notes:" + path)?.text === text) forget("notes:" + path); })
      .catch(() => show(t("drafts.kept"))));
  }

  // While a note is open its text here and its kept draft are the same.
  let unsent = $state<string[]>([]);  // paths with a kept draft (marked in the list)
  const readUnsent = () => { unsent = allKept("notes:").map((d) => d.name.slice(6)); };
  readUnsent();
  $effect(() => onDrafts(() => untrack(readUnsent)));
  $effect(() => {
    if (!note) return;
    const name = "notes:" + note.path;
    onScreen(name, true);
    return () => onScreen(name, false);
  });
  $effect(() => {
    if (!note || readOnly) return;
    if (draft !== note.text) { if (!keep("notes:" + note.path, { text: draft, hash: note.hash })) failed = true; }
    else if (!conflict) forget("notes:" + note.path);
  });
  // Kept texts whose note is gone (deleted or renamed on another device).
  let treeAt = $derived(tree ? Date.now() : 0);  // a text kept after the list was read may belong to a note newer than the list
  let orphans = $derived(tree ? unsent.filter((path) => !tree!.notes.some((n) => n.path === path) && (kept("notes:" + path)?.at ?? 0) < treeAt) : []);
  async function rescue(path: string) {
    const d = kept("notes:" + path);
    if (!d) return;
    try {
      const n = await api.act<Note>("notes", "create", { folder: path.startsWith("private/") ? "private" : "notes", text: d.text, id: newId() });
      forget("notes:" + path);
      await loadTree();
      go("notes", n.path);
    } catch (e) { show(errorText(e), "error"); }
  }
  function discard(path: string) { if (confirm(t("drafts.discard"))) forget("notes:" + path); }

  async function open(path: string) {
    if (note && note.path !== path) flush();
    if (!path || !path.endsWith(".md")) { note = null; editing = false; return; }
    try {
      const n = await api.panel<Note>("notes", { path });
      await inflight;
      const fresh = hashes[n.path] && hashes[n.path] !== n.hash ? await api.panel<Note>("notes", { path }) : n;
      if (nav.arg !== path) return;  // another note was chosen meanwhile
      hashes[fresh.path] = fresh.hash;
      const d = readOnly ? null : kept("notes:" + fresh.path), what = compare(d, fresh.text, fresh.hash);
      note = fresh; draft = what === "none" ? fresh.text : d!.text; conflict = what === "ask"; failed = false;
      editing = editNext || what !== "none"; editNext = false;
      if (what === "goOn") { show(t("drafts.restored")); schedule(); }
    } catch (e) { show(errorText(e), "error"); note = null; }
  }

  async function select(path: string) {
    if (path === nav.arg) return;
    if (saving) await inflight;  // a save already running: wait, then send what is left
    if (dirty && !conflict) await save();
    go("notes", path);  // what could not be saved stays kept and marked in the list
  }

  // Saves run one at a time; what is typed meanwhile stays in the draft and goes in the next one.
  async function save() {
    if (!note || !dirty || readOnly || conflict || saving) return;
    const sent = draft, path = note.path;
    saving = true;
    let done: () => void = () => {};
    const running = new Promise<void>((r) => (done = r));
    inflight = inflight.then(() => running);
    try {
      const n = await api.act<Note>("notes", "save", { path, text: sent, hash: note.hash });
      hashes[path] = n.hash;
      if (note?.path === path) { note = n; if (draft === sent) draft = n.text; }
      failed = false;
      loadTree();
    } catch (e) {
      if (e instanceof ApiError && e.code === "changedMeanwhile") conflict = true;
      else { failed = true; show(errorText(e), "error"); }
    } finally {
      saving = false;
      done();
    }
    if (dirty && !conflict && !failed) schedule();
  }
  let saveTimer = 0;
  function schedule() { clearTimeout(saveTimer); saveTimer = window.setTimeout(save, AUTOSAVE_MS); }
  $effect(() => { if (dirty && editing && !conflict) { draft; schedule(); } });

  // The note changed elsewhere while its text here is not saved: nothing is written until the user chooses.
  async function useTheirs() {
    if (!note || !confirm(t("drafts.discard"))) return;
    const path = note.path;
    note = null;
    forget("notes:" + path);
    await open(path);
  }
  async function useMine() {  // over the other version (brain undo keeps it)
    if (!note) return;
    const path = note.path, text = draft;
    try {
      const now = await api.panel<Note>("notes", { path });
      hashes[path] = now.hash;
      note = now; draft = text; conflict = false; failed = false;
      await save();
    } catch (e) { show(errorText(e), "error"); }
  }
  async function keepBoth() {  // mine as a note of its own
    if (!note) return;
    const path = note.path, folder = path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";
    try {
      const mine = await api.act<Note>("notes", "create", { folder, text: draft, id: newId() });
      note = null;
      forget("notes:" + path);
      await loadTree();
      show(t("drafts.both", { name: mine.path }), "ok");
      go("notes", mine.path);
    } catch (e) { show(errorText(e), "error"); }
  }
  async function shownAgain() {  // the tab is looked at again: what others wrote meanwhile
    await loadTree();
    if (!note || dirty || saving) return;
    const path = note.path;
    try {
      const now = await api.panel<Note>("notes", { path });
      if (note?.path === path && !dirty && !saving && now.hash !== note.hash) { hashes[path] = now.hash; note = now; draft = now.text; }
    } catch { /* the next look */ }
  }

  async function picture(file: File): Promise<string | null> {
    try { return await api.attach(file, !!note?.private); } catch (e) { show(errorText(e), "error"); return null; }
  }
  function startEdit() { if (note && !readOnly) editing = true; }
  async function stopEdit() { if (dirty) await save(); editing = false; }

  async function trash() {
    if (!note || readOnly) return;
    if (saving) await inflight;
    if (dirty) await save();
    if (dirty && !confirm(t("drafts.discard"))) return;  // its last text is not in the file that goes to the trash
    const path = note.path;
    try {
      const out = await api.act("notes", "trash", { path });
      tree = out; note = null; forget("notes:" + path); go("notes");
      undoable(t("notes.trashed", { name: path }), out.trashed, async () => { await loadTree(); go("notes", path); });
    } catch (e) { show(errorText(e), "error"); }
  }

  // After the key's own event is done: the "n" must not land in the popup's text.
  function startQuick() { if (!readOnly) { filterOpen = false; setTimeout(() => (quick = true), 0); } }
  async function quickClosed(path: string) {
    quick = false;
    if (!path) return;
    await loadTree();
    if (!chosen.includes(top(path))) toggleTop(top(path));  // a note made elsewhere shows in the list
    show(t("notes.quickSaved"), "ok", { label: t("open"), run: () => select(path) });
  }

  // A click on a task box flips that `- [ ]` line and saves; the line comes from the same parser that drew the box.
  let ticking = false;
  async function tickBox(box: HTMLInputElement, article: HTMLElement) {
    if (ticking) return;
    const index = [...article.querySelectorAll("input[type=checkbox]")].indexOf(box);
    const line = taskLines(draft)[index];
    if (line === undefined) return;
    const lines = draft.split("\n");
    const flipped = flipTask(lines[line]);
    if (flipped === lines[line]) return;
    lines[line] = flipped;
    ticking = true;
    draft = lines.join("\n");
    try { await save(); } finally { ticking = false; }
  }

  function previewClick(e: MouseEvent) {
    const box = (e.target as HTMLElement).closest("input[type=checkbox]") as HTMLInputElement | null;
    if (box) { e.preventDefault(); if (!readOnly) tickBox(box, e.currentTarget as HTMLElement); return; }
    const a = (e.target as HTMLElement).closest("a") as HTMLAnchorElement | null;
    if (a && a.dataset.wiki !== undefined) {
      e.preventDefault();
      const hit = linked(tree?.notes ?? [], a.dataset.wiki || "");
      if (hit) select(hit.path); else show(t("notes.missingLink", { name: a.dataset.wiki || "" }));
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
    const first = list[0]?.path ?? inText[0]?.path;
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
      window.removeEventListener("keydown", keys); window.removeEventListener("pointerdown", outside); flush(); };
  });
</script>

{#snippet card(n: Entry, snippet: string = "")}
  <a href={"#notes/" + n.path} class="item" class:active={nav.arg === n.path} onclick={(e) => { e.preventDefault(); select(n.path); }}>
    <span class="itemTop">
      <span class="itemTitle">{n.title}{#if unsent.includes(n.path)} <span class="tag warn">{t("notes.notSaved")}</span>{/if}</span>
      <span class="itemWhen">{short(n.modified)}</span>
    </span>
    {#if snippet || n.preview}<span class="itemText">{snippet || n.preview}</span>{/if}
    {#if n.folder !== "notes"}<span class="itemFolder">{n.folder || label("")}</span>{/if}
  </a>
{/snippet}

<div class="notes" class:reading={!!nav.arg}>
  <aside class="side">
    <div class="head">
      <h1>{t("panel.notes")}</h1><span class="muted small">{list.length}</span>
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
    {#if error}<p class="muted">{error}</p>{/if}
    {#each orphans as path (path)}
      <div class="card orphan"><p class="small">{t("drafts.orphan", { name: path })}</p>
        <div class="row wrap"><button class="btn small" onclick={() => rescue(path)}>{t("drafts.asNew")}</button>
          <button class="btn ghost small" onclick={() => discard(path)}>{t("delete")}</button></div></div>
    {/each}
    <div class="cards">
      {#each groups as g (g.label)}
        <h2 class="section">{t(g.label)}</h2>
        {#each g.notes as n (n.path)}{@render card(n)}{/each}
      {/each}
      {#if list.length > limit}<button class="btn ghost more" onclick={() => (limit += PAGE)}>{t("more", { n: list.length - limit })}</button>{/if}
      {#if tree && !list.length && !inText.length}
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
          <span class="muted small meta"><span class="metaPath">{note.path.includes("/") ? note.path.slice(0, note.path.lastIndexOf("/")) : t("notes.root")}</span> · <span class="state" class:warn={failed || conflict}>{saving ? t("notes.saving") : failed ? t("notes.notSaved") : dirty ? t("notes.unsaved") : t("notes.allSaved")}</span></span>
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
      {/if}
      <div class="page">
        <h1 class="pageTitle">{note.title}</h1>
        <p class="facts muted small">
          <span>{t("notes.modified", { d: when(note.modified) })}</span>
          {#if !editing}{#each page?.props ?? [] as [k, v]}<span><span class="factKey">{k}</span> {v}</span>{/each}{/if}
        </p>
      {#if editing}
        {#await loadEditor()}<p class="muted">{t("loading")}</p>{:then Editor}<Editor value={draft} onChange={(v: string) => (draft = v)} onSave={save} focus={true} onPicture={picture} />{/await}
      {:else}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
        <article class="md paper" onclick={previewClick}>
          {#if page?.body.trim()}{@html render(page.body, note.path)}{:else}<p class="muted">{t("notes.emptyNote")}</p>{/if}
        </article>
      {/if}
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

{#if quick}<QuickNote {places} onClose={quickClosed} />{/if}

<style>
  .notes { display: grid; grid-template-columns: minmax(17rem, 21rem) minmax(0, 1fr); gap: clamp(1.2rem, 3vw, 3rem); align-items: start; }
  .side { position: sticky; top: var(--headH, 57px); height: calc(100vh - var(--headH, 57px)); height: calc(100dvh - var(--headH, 57px)); overflow-y: auto;
    margin: -1.5rem 0 -3rem; padding: 1.5rem 0.9rem 1rem 0; border-right: 1px solid var(--c-divider); scrollbar-width: thin; }
  .head { display: flex; align-items: center; gap: 0.6rem; margin-bottom: 0.9rem; }
  .newBtn { padding: 0.4rem 0.85rem; border-radius: 999px; }
  .searchWrap { position: relative; }
  .searchWrap svg { position: absolute; left: 0.8rem; top: 50%; transform: translateY(-50%); color: var(--c-textMuted); pointer-events: none; }
  .searchWrap input { padding-left: 2.2rem; border-color: transparent; background: var(--c-bgAlt); border-radius: 12px; }
  .searchWrap input:focus { border-color: var(--c-primary); }
  .filterWrap { position: relative; display: flex; flex-wrap: wrap; gap: 0.35rem; margin: 0.7rem 0 0.2rem; }
  .pop { position: absolute; left: 0; top: calc(100% + 0.4rem); z-index: 25; width: min(17rem, 100%); max-height: 60vh; overflow-y: auto;
    background: var(--c-bg); border: 1px solid var(--c-border); border-radius: 14px; box-shadow: 0 12px 32px var(--c-shadow); padding: 0.5rem; }
  .popHead { margin: 0.1rem 0.4rem 0.3rem; }
  .opt { display: flex; align-items: center; gap: 0.6rem; padding: 0.45rem 0.4rem; border-radius: 8px; cursor: pointer; }
  .opt:hover { background: var(--c-primarySoft); }
  .reset { margin: 0.3rem 0.2rem 0.1rem; }
  .section { margin: 1.1rem 0 0.25rem; padding: 0 0.7rem; font-size: 0.75rem; font-weight: 600; color: var(--c-textMuted); }
  .item { position: relative; display: grid; gap: 0.1rem; padding: 0.6rem 0.7rem; border-radius: 12px; color: var(--c-text); min-width: 0; transition: background 0.12s; }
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
  .pageTitle { font-size: 1.1rem; line-height: 1.3; letter-spacing: 0; color: var(--c-primaryText); overflow-wrap: anywhere; }
  .facts { display: flex; flex-wrap: wrap; gap: 0.2rem 1rem; margin: 0.15rem 0 0.9rem; }
  .factKey { opacity: 0.75; }
  .paper, .page :global(.editor) { min-height: 50vh; padding: clamp(1rem, 3vw, 2rem); background: var(--c-bgAlt); border: 1px solid var(--c-border); border-radius: 14px; }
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
    .newBtn { position: fixed; right: 1rem; bottom: calc(5.2rem + env(safe-area-inset-bottom)); z-index: 15; width: 56px; height: 56px; padding: 0;
      justify-content: center; border-radius: 50%; box-shadow: 0 8px 24px color-mix(in srgb, var(--c-primary) 40%, transparent); }
    .newLabel { display: none; }
    .cards { padding-bottom: 4.5rem; }
  }
</style>
