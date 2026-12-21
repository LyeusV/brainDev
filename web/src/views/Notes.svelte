<script lang="ts">
  // Notes: one list of cards (newest first) with a folder filter (default notes + private, remembered on this
  // device), search in names, titles and text, the note on the right (PC) or full screen (phone). New note: a
  // quick popup (+ or n). Opening a note shows it; a click on the text writes, and it saves by itself.
  import { untrack } from "svelte";
  import { api, ApiError } from "../lib/api";
  import { t, errorText, when } from "../lib/i18n";
  import { nav, go } from "../lib/nav.svelte";
  import { render, taskLines, flipTask } from "../lib/markdown";
  import { show } from "../lib/toast.svelte";
  import { remember, recall } from "../lib/settings.svelte";
  import { loadEditor } from "../lib/editorLoad";
  import QuickNote from "../components/QuickNote.svelte";

  const AUTOSAVE_MS = 1200;
  const DEFAULT_FILTER = ["notes", "private"];
  const PAGE = 60;

  type Entry = { path: string; folder: string; name: string; title: string; preview: string; modified: number; private: boolean };
  type Note = { path: string; text: string; hash: string; modified: number; private: boolean };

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

  const ID_NAME = /^(note|private|task)-[a-z0-9]{8}$/;  // core/names.py: a name, not a title
  function untitled(n: Entry): boolean { return !n.title || (n.title === n.name && ID_NAME.test(n.name)); }
  function titleOf(n: Entry): string { return untitled(n) ? t("notes.untitled") : n.title; }
  function matches(n: Entry, q: string): boolean {
    return n.title.toLowerCase().includes(q) || n.path.toLowerCase().includes(q) || n.preview.toLowerCase().includes(q);
  }
  let inFilter = $derived((tree?.notes ?? []).filter((n) => chosen.includes(top(n.path))));
  let list = $derived.by(() => {
    const q = query.trim().toLowerCase();
    return inFilter.filter((n) => !q || matches(n, q)).sort((a, b) => b.modified - a.modified);
  });
  let inText = $derived.by(() => {  // full-text hits (in the filter) the list does not show already
    const shown = new Set(list.map((n) => n.path));
    const byPath = new Map(inFilter.map((n) => [n.path, n]));
    return found.filter((h) => !shown.has(h.path) && byPath.has(h.path)).map((h) => ({ ...h, entry: byPath.get(h.path)! }));
  });

  // Where a quick note may go: notes, private, every project.
  let places = $derived([
    { value: "notes", label: "notes" },
    { value: "private", label: t("notes.private") },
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
  let inflight: Promise<unknown> = Promise.resolve();
  const hashes: Record<string, string> = {};
  function flush() {
    if (!note || readOnly || conflict || draft === note.text) return;
    const path = note.path, text = draft;
    clearTimeout(saveTimer);
    inflight = inflight.then(() => api.act<Note>("notes", "save", { path, text, hash: hashes[path] ?? note?.hash })
      .then((n) => { hashes[path] = n.hash; })
      .catch((e) => show(errorText(e), "error")));
  }

  async function open(path: string) {
    if (note && note.path !== path) flush();
    if (!path || !path.endsWith(".md")) { note = null; editing = false; return; }
    try {
      const n = await api.panel<Note>("notes", { path });
      await inflight;
      const fresh = hashes[n.path] && hashes[n.path] !== n.hash ? await api.panel<Note>("notes", { path }) : n;
      hashes[fresh.path] = fresh.hash;
      note = fresh; draft = fresh.text; conflict = false; failed = false; editing = editNext; editNext = false; startAt = -1;
    } catch (e) { show(errorText(e), "error"); note = null; }
  }

  async function select(path: string) {
    if (path === nav.arg) return;
    if (saving) await inflight;  // a save already running: wait, then send what is left
    if (dirty && !conflict) await save();
    if (dirty && !confirm(t("notes.leaveUnsaved"))) return;
    go("notes", path);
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

  async function reload() {
    if (!note) return;
    if (dirty) { try { await navigator.clipboard.writeText(draft); show(t("notes.copiedMine"), "ok"); } catch { /* no clipboard */ } }
    const path = note.path;
    note = null;
    await open(path);
  }

  function startEdit() { if (note && !readOnly) editing = true; }
  async function stopEdit() { if (dirty) await save(); editing = false; }

  async function trash() {
    if (!note || readOnly) return;
    if (saving) await inflight;
    if (dirty) await save();
    const path = note.path;
    try {
      const out = await api.act("notes", "trash", { path });
      tree = out; note = null; go("notes");
      show(t("notes.trashed", { name: path }), "info", { label: t("undo"), run: async () => {
        try { await api.act("trash", "restore", { id: out.trashed }); await loadTree(); go("notes", path); }
        catch (err) { show(errorText(err), "error"); }
      } });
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
      const target = (a.dataset.wiki || "").toLowerCase().replace(/\.md$/, "");
      const hit = tree?.notes.find((n) => n.name.toLowerCase() === target || n.path.toLowerCase().replace(/\.md$/, "").endsWith(target));
      if (hit) select(hit.path); else show(t("notes.missingLink", { name: a.dataset.wiki || "" }));
      return;
    }
    if (a || window.getSelection()?.toString()) return;
    startAt = clickOffset(e);
    startEdit();
  }

  // Where a click in the preview lands in the Markdown: the clicked text (a few letters around the point) found in
  // the draft, else -1 (the editor then starts at the end).
  let startAt = $state(-1);
  function clickOffset(e: MouseEvent): number {
    const d = document as any;
    const pos = d.caretPositionFromPoint?.(e.clientX, e.clientY);
    const range = pos ? null : d.caretRangeFromPoint?.(e.clientX, e.clientY);
    const node: Node | null = pos?.offsetNode ?? range?.startContainer ?? null;
    const at: number = pos?.offset ?? range?.startOffset ?? 0;
    const text = node?.nodeType === Node.TEXT_NODE ? node.textContent ?? "" : "";
    if (!text.trim()) return -1;
    for (const len of [text.length, 48, 24, 12, 6]) {  // longest first: the whole text piece is the surest match
      const from = Math.max(0, Math.min(at, text.length - len)), piece = text.slice(from, from + len);
      if (piece.length < 3) continue;
      const first = draft.indexOf(piece);
      if (first >= 0 && draft.indexOf(piece, first + 1) < 0) return first + (at - from);
    }
    return -1;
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
    const warn = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); };
    const hide = () => { if (document.visibilityState === "hidden" && dirty) save(); };
    const outside = (e: PointerEvent) => { if (filterOpen && !(e.target as HTMLElement).closest(".filterWrap")) filterOpen = false; };
    window.addEventListener("beforeunload", warn);
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("keydown", keys);
    window.addEventListener("pointerdown", outside);
    return () => { window.removeEventListener("beforeunload", warn); document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("keydown", keys); window.removeEventListener("pointerdown", outside); flush(); };
  });
</script>

{#snippet card(n: Entry, snippet: string = "")}
  <a href={"#notes/" + n.path} class="card noteCard" class:active={nav.arg === n.path} onclick={(e) => { e.preventDefault(); select(n.path); }}>
    <span class="cardTitle" class:untitled={untitled(n)}>{titleOf(n)}</span>
    {#if snippet || n.preview}<span class="cardText">{snippet || n.preview}</span>{/if}
    <span class="cardMeta">
      <span>{short(n.modified)}</span>
      {#if n.folder !== "notes"}<span class="chip" class:priv={n.private}>{n.private ? t("notes.private") : n.folder}</span>{/if}
    </span>
  </a>
{/snippet}

<div class="notes" class:reading={!!nav.arg}>
  <aside class="side">
    <div class="head">
      <h1>{t("panel.notes")}</h1>
      <span class="grow"></span>
      {#if !readOnly}
        <button class="btn newBtn" onclick={startQuick} title={t("notes.newKey")} aria-label={t("notes.new")}>
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
          <span class="newLabel">{t("notes.new")}</span>
        </button>
      {/if}
    </div>
    <div class="tools">
      <div class="searchWrap">
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>
        <input type="search" placeholder={t("notes.filter")} bind:value={query} bind:this={searchBox} onkeydown={searchKeys} aria-label={t("notes.filter")} />
      </div>
      <div class="filterWrap">
        <button class="btn ghost filterBtn" aria-expanded={filterOpen} aria-haspopup="true" onclick={() => (filterOpen = !filterOpen)}>
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
          <span>{chosen.length}</span>
          <span class="sr">{t("notes.folders")}</span>
        </button>
        {#if filterOpen}
          <div class="pop" role="group" aria-label={t("notes.folders")}>
            <p class="popHead small muted">{t("notes.showFolders")}</p>
            {#each tops as [f, n]}
              <label class="opt"><input type="checkbox" checked={chosen.includes(f)} onchange={() => toggleTop(f)} /><span class="grow">{label(f)}</span><span class="muted small">{n}</span></label>
            {/each}
            <button class="btn ghost small reset" onclick={resetFilter}>{t("notes.resetFilter")}</button>
          </div>
        {/if}
      </div>
    </div>
    <p class="muted small count">
      {t("notes.count", { n: list.length })} · {chosen.map(label).join(", ") || t("notes.noFolder")}
    </p>
    {#if error}<p class="muted">{error}</p>{/if}
    <div class="cards">
      {#each list.slice(0, limit) as n (n.path)}{@render card(n)}{/each}
      {#if list.length > limit}<button class="btn ghost more" onclick={() => (limit += PAGE)}>{t("more", { n: list.length - limit })}</button>{/if}
      {#if tree && !list.length && !inText.length}
        <div class="empty">
          <p class="muted">{query ? t("notes.noMatch") : t("notes.none")}</p>
          {#if !query && !readOnly}<button class="btn" onclick={startQuick}>{t("notes.new")}</button>{/if}
        </div>
      {/if}
      {#if inText.length}
        <p class="muted small section">{t("notes.inText")}</p>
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
          <span class="path">{note.path}</span>
          <span class="muted small meta"><span class="state" class:warn={failed || conflict}>{saving ? t("notes.saving") : failed ? t("notes.notSaved") : dirty ? t("notes.unsaved") : t("notes.allSaved")}</span> · {when(note.modified)}</span>
        </div>
        {#if !readOnly}
          <button class="btn small" class:ghost={!editing} onclick={() => (editing ? stopEdit() : startEdit())} title={editing ? "Esc" : "e"}>{editing ? t("notes.done") : t("edit")}</button>
          <button class="iconBtn" title={t("delete") + " (Delete)"} aria-label={t("delete")} onclick={trash}>
            <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round"/></svg>
          </button>
        {/if}
      </div>
      {#if conflict}
        <div class="card conflict"><span class="grow">{t("notes.conflict")}</span><button class="btn small" onclick={reload}>{t("notes.reload")}</button></div>
      {/if}
      {#if editing}
        {#await loadEditor()}<p class="muted">{t("loading")}</p>{:then Editor}<Editor value={draft} onChange={(v: string) => (draft = v)} onSave={save} focus={true} {startAt} />{/await}
      {:else}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
        <article class="md paper" class:writable={!readOnly} onclick={previewClick} title={readOnly ? "" : t("notes.clickToEdit")}>
          {#if draft.trim()}{@html render(draft)}{:else}<p class="muted">{t("notes.emptyNote")}</p>{/if}
        </article>
      {/if}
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
  .notes { display: grid; grid-template-columns: minmax(16rem, 22rem) minmax(0, 1fr); gap: clamp(1rem, 2.5vw, 2rem); align-items: start; }
  .side { position: sticky; top: calc(var(--headH, 57px) + 1rem); max-height: calc(100vh - var(--headH, 57px) - 2rem); max-height: calc(100dvh - var(--headH, 57px) - 2rem); overflow-y: auto;
    padding: 0 0.4rem 1rem 0; scrollbar-width: thin; }
  .head { display: flex; align-items: center; gap: 0.6rem; margin-bottom: 0.8rem; }
  .newBtn { padding: 0.45rem 0.8rem; }
  .tools { display: flex; gap: 0.5rem; align-items: stretch; }
  .searchWrap { position: relative; flex: 1; min-width: 0; }
  .searchWrap svg { position: absolute; left: 0.7rem; top: 50%; transform: translateY(-50%); color: var(--c-textMuted); pointer-events: none; }
  .searchWrap input { padding-left: 2.1rem; }
  .filterWrap { position: relative; }
  .filterBtn { height: 100%; padding: 0.4rem 0.7rem; }
  .pop { position: absolute; right: 0; top: calc(100% + 0.4rem); z-index: 25; width: min(16rem, 80vw); max-height: 60vh; overflow-y: auto;
    background: var(--c-bgAlt); border: 1px solid var(--c-border); border-radius: 12px; box-shadow: 0 12px 32px var(--c-shadow); padding: 0.5rem; }
  .popHead { margin: 0.1rem 0.4rem 0.3rem; }
  .opt { display: flex; align-items: center; gap: 0.6rem; padding: 0.45rem 0.4rem; border-radius: 8px; cursor: pointer; }
  .opt:hover { background: var(--c-primarySoft); }
  .reset { margin: 0.3rem 0.2rem 0.1rem; }
  .count { margin: 0.6rem 0.2rem 0.5rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .cards { display: grid; gap: 0.5rem; }
  .noteCard { display: grid; gap: 0.2rem; margin: 0; padding: 0.75rem 0.9rem; color: var(--c-text); border-radius: 12px;
    transition: border-color 0.12s, background 0.12s; min-width: 0; }
  .noteCard:hover { border-color: var(--c-primary); color: var(--c-text); }
  .noteCard.active { border-color: var(--c-primary); background: var(--c-primarySoft); }
  .cardTitle { font-weight: 600; font-size: 0.97rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .cardTitle.untitled { color: var(--c-textMuted); font-style: italic; font-weight: 500; }
  .cardText { font-size: 0.85rem; color: var(--c-textMuted); display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2;
    -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
  .cardMeta { display: flex; gap: 0.5rem; align-items: center; font-size: 0.74rem; color: var(--c-textMuted); flex-wrap: wrap; }
  .chip { padding: 0 0.5rem; border-radius: 999px; background: var(--c-primarySoft); color: var(--c-primary); max-width: 12rem;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .chip.priv { background: color-mix(in srgb, var(--c-accent) 20%, transparent); color: var(--c-text); }
  .more { justify-content: center; }
  .empty { padding: 1rem 0.3rem; display: grid; gap: 0.6rem; justify-items: start; }
  .section { margin: 0.8rem 0 0 0.3rem; text-transform: uppercase; letter-spacing: 0.05em; font-size: 0.72rem; }
  .keysHint { margin-top: 1rem; padding: 0 0.3rem; font-size: 0.72rem; }
  .view { min-width: 0; }
  .noteBar { display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.8rem; position: sticky; top: var(--headH, 57px); z-index: 4;
    background: color-mix(in srgb, var(--c-bg) 92%, transparent); backdrop-filter: blur(8px); padding: 0.4rem 0; }
  .where { display: grid; min-width: 0; }
  .where .path, .where .meta { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .state.warn { color: var(--c-danger); }
  .back { display: none; }
  .paper { background: var(--c-bgAlt); border: 1px solid var(--c-border); border-radius: 14px; padding: clamp(1rem, 3vw, 2rem);
    min-height: 55vh; font-size: 1rem; line-height: 1.7; }
  .paper :global(input[type="checkbox"]) { cursor: pointer; }
  .md.writable { cursor: text; }
  .conflict { display: flex; gap: 0.6rem; align-items: center; flex-wrap: wrap; border-color: var(--c-warning); }
  .blank { display: grid; justify-items: center; gap: 0.6rem; padding: 18vh 1rem; color: var(--c-textMuted); text-align: center; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  @media (max-width: 860px) {
    .notes { grid-template-columns: minmax(0, 1fr); }
    .side { position: static; max-height: none; overflow: visible; padding: 0; }
    .notes.reading .side { display: none; }
    .notes:not(.reading) .view { display: none; }
    .back { display: inline-flex; margin-left: -0.4rem; }
    .keysHint { display: none; }
    .paper { border-radius: 12px; min-height: 60vh; }
  }
  @media (max-width: 420px) { .newLabel { display: none; } }
</style>
