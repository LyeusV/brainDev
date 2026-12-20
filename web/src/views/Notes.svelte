<script lang="ts">
  import Head from "../components/Head.svelte";
  import { api, ApiError } from "../lib/api";
  import { t, errorText, when } from "../lib/i18n";
  import { nav, go } from "../lib/nav.svelte";
  import { render, taskLines, flipTask } from "../lib/markdown";
  import { show } from "../lib/toast.svelte";
  import { remember, recall } from "../lib/settings.svelte";
  import { tick as settle } from "svelte";

  const MD_HELP: [string, string][] = [
    ["# Title", "md.h1"], ["## Section", "md.h2"], ["**bold**", "md.bold"], ["*italic*", "md.italic"],
    ["~~old~~", "md.strike"], ["- item", "md.list"], ["1. item", "md.numbered"], ["- [ ] task", "md.task"],
    ["- [x] task", "md.done"], ["[[noteName]]", "md.wiki"], ["[text](https://...)", "md.link"], ["> quote", "md.quote"],
    ["`code`", "md.code"], ["```\ncode\n```", "md.codeBlock"], ["---", "md.rule"], ["| a | b |", "md.table"],
  ];
  const AUTOSAVE_MS = 1200;

  type Entry = { path: string; folder: string; name: string; title: string; preview: string; modified: number; private: boolean };
  type Note = { path: string; text: string; hash: string; modified: number; private: boolean };

  let tree = $state<{ folders: string[]; notes: Entry[] } | null>(null);
  let filter = $state("");
  let found = $state<{ path: string; snippet: string }[]>([]);  // full-text hits for the filter
  let mode = $state(recall("notesMode") === "folders" ? "folders" : "recent");
  let note = $state<Note | null>(null);
  let draft = $state("");
  let editing = $state(false);
  let conflict = $state(false);
  let saving = $state(false);
  let failed = $state(false);
  let creating = $state(false);
  let newFolder = $state("notes");
  let newTitle = $state("");
  let help = $state(false);
  let opened = $state<Record<string, boolean>>({});  // folders start closed; a click or the open note opens one
  let error = $state("");
  let editNext = false;  // open the next note in the editor (a new note)
  let searchBox: HTMLInputElement | undefined = $state();
  let titleBox: HTMLInputElement | undefined = $state();
  let dirty = $derived(!!note && draft !== note.text);
  let readOnly = $derived(!!nav.status?.readOnly);

  // Where a new note may go: notes/ first (the default), then the brain root and every folder.
  let targets = $derived(["notes", "", ...(tree?.folders ?? []).filter((f) => f !== "notes").sort()]);

  function matches(n: Entry, q: string): boolean {
    return n.path.toLowerCase().includes(q) || n.title.toLowerCase().includes(q);
  }
  let recent = $derived.by(() => {
    const q = filter.trim().toLowerCase();
    return (tree?.notes ?? []).filter((n) => !q || matches(n, q)).sort((a, b) => b.modified - a.modified).slice(0, q ? 200 : 80);
  });
  let groups = $derived.by(() => {
    const q = filter.trim().toLowerCase();
    const out = new Map<string, Entry[]>();
    // every folder shows, empty ones too (a new brain); a filter keeps the folders whose name matches it
    for (const f of tree?.folders ?? []) if (!q || f.toLowerCase().includes(q)) out.set(f, []);
    for (const n of tree?.notes ?? []) {
      if (q && !matches(n, q)) continue;
      const list = out.get(n.folder) ?? [];
      list.push(n);
      out.set(n.folder, list);
    }
    return [...out.entries()].sort(([a], [b]) => a.localeCompare(b))
      .map(([folder, list]) => ({ folder, list: list.sort((a, b) => a.title.localeCompare(b.title)) }));
  });
  let inText = $derived.by(() => {  // content hits that the name filter did not show already
    const shown = new Set(recent.map((n) => n.path));
    return found.filter((h) => !shown.has(h.path)).map((h) => ({ ...h, entry: tree?.notes.find((n) => n.path === h.path) }));
  });

  let searchTimer = 0;
  $effect(() => {
    const q = filter.trim();
    clearTimeout(searchTimer);
    if (q.length < 2) { found = []; return; }
    searchTimer = window.setTimeout(async () => {
      try { const r = await api.panel("search", { q, prefix: "1" }); if (filter.trim() === q) found = r.results; }
      catch { found = []; }
    }, 250);
  });

  async function loadTree() {
    try { tree = await api.panel("notes"); error = ""; } catch (e) { error = errorText(e); }
  }

  async function open(path: string) {
    if (!path || !path.endsWith(".md")) { note = null; if (path) filter = path; return; }
    try {
      const n = await api.panel<Note>("notes", { path });
      note = n; draft = n.text; conflict = false; failed = false; editing = editNext; editNext = false;
    } catch (e) { show(errorText(e), "error"); note = null; }
  }

  async function select(path: string) {
    if (dirty && !conflict) await save();
    if (dirty && !confirm(t("notes.unsaved") + " · " + t("cancel") + "?")) return;
    go("notes", path);
  }

  // Saving runs one at a time; keys typed while it runs stay in the draft and are saved next.
  async function save() {
    if (!note || !dirty || readOnly || conflict || saving) return;
    const sent = draft, path = note.path;
    saving = true;
    try {
      const n = await api.act<Note>("notes", "save", { path, text: sent, hash: note.hash });
      if (note?.path === path) { note = n; if (draft === sent) draft = n.text; }
      failed = false;
      loadTree();
    } catch (e) {
      if (e instanceof ApiError && e.code === "changedMeanwhile") conflict = true;
      else { failed = true; show(errorText(e), "error"); }
    } finally {
      saving = false;
    }
    if (dirty && !conflict && !failed) schedule();
  }
  let saveTimer = 0;
  function schedule() {
    clearTimeout(saveTimer);
    saveTimer = window.setTimeout(save, AUTOSAVE_MS);
  }
  $effect(() => { if (dirty && editing && !conflict) { draft; schedule(); } });

  async function reload() {
    if (!note) return;
    if (dirty) { try { await navigator.clipboard.writeText(draft); show(t("notes.copiedMine"), "ok"); } catch { /* no clipboard */ } }
    const path = note.path;
    note = null;
    await open(path);
  }

  async function startEdit() {
    if (!note || readOnly) return;
    editing = true;
  }
  async function stopEdit() {
    if (dirty) await save();
    editing = false;
  }

  async function trash() {
    if (!note || readOnly) return;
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

  async function copy(text: string) {
    try { await navigator.clipboard.writeText(text); }
    catch {  // older phone browsers, or no permission: the old way
      const area = Object.assign(document.createElement("textarea"), { value: text });
      document.body.append(area); area.select(); document.execCommand("copy"); area.remove();
    }
    show(t("md.copied", { text }), "ok");
  }

  async function startCreate() {
    if (readOnly) return;
    creating = true;
    newFolder = note?.path.includes("/") ? note.path.slice(0, note.path.lastIndexOf("/")) : newFolder;
    await settle();
    titleBox?.focus();
  }
  async function create(e: Event) {
    e.preventDefault();
    if (!newTitle.trim()) return;
    try {
      const n = await api.act<Note>("notes", "create", { folder: newFolder, title: newTitle });
      creating = false; newTitle = "";
      await loadTree();
      editNext = true;
      go("notes", n.path);
    } catch (err) { show(errorText(err), "error"); }
  }

  function setMode(m: string) { mode = m; remember("notesMode", m); }

  // A click on a task box in the preview flips that `- [ ]` line and saves (no separate todo code). The line comes
  // from the same Markdown parser that drew the boxes, so the n-th box is always the n-th task line.
  let ticking = false;
  async function tickBox(box: HTMLInputElement, article: HTMLElement) {
    if (ticking) return;
    const index = [...article.querySelectorAll("input[type=checkbox]")].indexOf(box);
    const line = taskLines(draft)[index];
    if (line === undefined) return;
    const lines = draft.split("\n");
    const flipped = flipTask(lines[line]);
    if (flipped === lines[line]) return;  // not a task line (should not happen): change nothing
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
    if (a || window.getSelection()?.toString()) return;  // a web link, or text being selected
    startEdit();  // a click on the text starts writing (Keep-like)
  }

  // Keys: n new note, / or Ctrl+K search, e edit, Delete to the trash, Esc back. Not while typing (Ctrl+K always).
  function keys(e: KeyboardEvent) {
    if (nav.panel !== "notes") return;
    const el = e.target as HTMLElement;
    const typing = el.closest("input, textarea, select, [contenteditable=true], .cm-editor");
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); searchBox?.focus(); searchBox?.select(); return; }
    if (e.key === "Escape") {
      if (el.closest(".cm-editor")) { e.preventDefault(); stopEdit(); return; }
      if (el === searchBox && filter) { filter = ""; return; }
      if (creating) { creating = false; return; }
      if (!typing && note) { e.preventDefault(); select(""); }
      return;
    }
    if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "/") { e.preventDefault(); searchBox?.focus(); }
    else if (e.key === "n") { e.preventDefault(); startCreate(); }
    else if (e.key === "e" && note && !editing) { e.preventDefault(); startEdit(); }
    else if (e.key === "Delete" && note) { e.preventDefault(); trash(); }
  }
  function searchKeys(e: KeyboardEvent) {  // Enter opens the first hit
    if (e.key !== "Enter") return;
    const first = recent[0]?.path ?? inText[0]?.path;
    if (first) { e.preventDefault(); select(first); searchBox?.blur(); }
  }

  $effect(() => { loadTree(); });
  $effect(() => { const p = nav.arg; open(p); });
  $effect(() => {  // the open note's folder (and its parents) stay open
    const p = nav.arg;
    if (!p) return;
    const parts = p.split("/").slice(0, -1);
    for (let i = parts.length; i >= 0; i--) opened[parts.slice(0, i).join("/")] = true;
  });
  $effect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) { e.preventDefault(); } };
    const hide = () => { if (document.visibilityState === "hidden" && dirty) save(); };
    window.addEventListener("beforeunload", warn);
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("keydown", keys);
    return () => { window.removeEventListener("beforeunload", warn); document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("keydown", keys); clearTimeout(saveTimer); };
  });
</script>

{#snippet row(n: Entry, extra: string = "")}
  <a href={"#notes/" + n.path} class="item" class:active={nav.arg === n.path} onclick={(e) => { e.preventDefault(); select(n.path); }}>
    <span class="itemTitle">{n.title}{#if n.private}<span class="lock" title={t("notes.private")}> ●</span>{/if}</span>
    {#if extra || n.preview}<span class="itemPreview">{extra || n.preview}</span>{/if}
    {#if mode === "recent"}<span class="itemMeta">{n.folder || t("notes.root")} · {when(n.modified)}</span>{/if}
  </a>
{/snippet}

<div class="notes" class:reading={!!nav.arg}>
  <aside class="list">
    <div class="row tools">
      <input type="search" placeholder={t("notes.filter")} bind:value={filter} bind:this={searchBox} onkeydown={searchKeys}
        aria-label={t("notes.filter")} />
      {#if !readOnly}<button class="btn small" onclick={startCreate} title={t("notes.newKey")} aria-label={t("notes.new")}>+</button>{/if}
    </div>
    {#if creating}
      <form class="newNote" onsubmit={create}>
        <input type="text" placeholder={t("notes.newTitle")} bind:value={newTitle} bind:this={titleBox} maxlength="120" aria-label={t("notes.newTitle")} />
        <div class="row">
          <select bind:value={newFolder} aria-label={t("notes.folder")} class="grow">
            {#each targets as f}<option value={f}>{f || t("notes.root")}</option>{/each}
          </select>
          <button class="btn small" type="submit" disabled={!newTitle.trim()}>{t("notes.new")}</button>
        </div>
      </form>
    {/if}
    <div class="row modes">
      <button class="mode" class:on={mode === "recent"} onclick={() => setMode("recent")}>{t("notes.recent")}</button>
      <button class="mode" class:on={mode === "folders"} onclick={() => setMode("folders")}>{t("notes.folders")}</button>
      <span class="grow"></span>
      {#if tree}<span class="muted small">{t("notes.count", { n: tree.notes.length })}</span>{/if}
    </div>
    {#if error}<p class="muted">{error}</p>{/if}
    {#if mode === "recent"}
      {#each recent as n (n.path)}{@render row(n)}{/each}
      {#if tree && !recent.length && !inText.length}<p class="muted small empty">{filter ? t("notes.noMatch") : t("notes.none")}</p>{/if}
    {:else}
      {#each groups as g}
        <div class="group">
          <button class="folder" onclick={() => (opened[g.folder] = !opened[g.folder])} aria-expanded={!!opened[g.folder] || !!filter}>
            <span class="chev" class:shut={!opened[g.folder] && !filter}>▾</span>{g.folder || t("notes.root")}<span class="muted small">{g.list.length}</span>
          </button>
          {#if opened[g.folder] || filter}
            {#each g.list as n (n.path)}{@render row(n)}{/each}
          {/if}
        </div>
      {/each}
    {/if}
    {#if inText.length}
      <p class="muted small section">{t("notes.inText")}</p>
      {#each inText as h (h.path)}
        {#if h.entry}{@render row(h.entry, h.snippet)}{/if}
      {/each}
    {/if}
    <p class="muted small keysHint">{t("notes.keys")}</p>
  </aside>

  <section class="view">
    {#if note}
      <div class="row wrap noteBar">
        <button class="btn ghost small back" onclick={() => select("")}>← {t("back")}</button>
        <div class="grow">
          <div class="path">{note.path}</div>
          <div class="muted small">{t("notes.modified", { d: when(note.modified) })}{#if note.private} · <span class="tag">{t("notes.private")}</span>{/if}
            · <span class="state" class:warn={failed}>{saving ? t("notes.saving") : failed ? t("notes.notSaved") : dirty ? t("notes.unsaved") : t("notes.allSaved")}</span></div>
        </div>
        {#if !readOnly}
          <button class="btn ghost small" onclick={() => (help = !help)} title={t("md.help")} aria-label={t("md.help")} aria-pressed={help}>?</button>
          <button class="btn ghost small" onclick={() => (editing ? stopEdit() : startEdit())} title={editing ? "Esc" : "e"}>{editing ? t("notes.done") : t("edit")}</button>
          <button class="iconBtn" title={t("delete") + " (Delete)"} aria-label={t("delete")} onclick={trash}>
            <svg viewBox="0 0 24 24" width="18" height="18"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round"/></svg>
          </button>
        {/if}
      </div>
      {#if conflict}
        <div class="card conflict row wrap"><span class="grow">{t("notes.conflict")}</span><button class="btn small" onclick={reload}>{t("notes.reload")}</button></div>
      {/if}
      {#if help}
        <div class="card help">
          <div class="row"><strong class="grow">{t("md.help")}</strong><button class="btn ghost small" onclick={() => (help = false)}>{t("close")}</button></div>
          <p class="small muted">{t("md.tapToCopy")}</p>
          <ol class="helpList">
            {#each MD_HELP as [code, key]}
              <li><button type="button" class="helpItem" onclick={() => copy(code)}><code>{code}</code><span>{t(key)}</span></button></li>
            {/each}
          </ol>
        </div>
      {/if}
      {#if editing}
        {#await import("../components/Editor.svelte")}<p class="muted">{t("loading")}</p>{:then m}<m.default value={draft} onChange={(v: string) => (draft = v)} onSave={save} focus={true} />{/await}
      {:else}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
        <article class="md card" class:writable={!readOnly} onclick={previewClick} title={readOnly ? "" : t("notes.clickToEdit")}>{@html render(draft)}</article>
      {/if}
    {:else}
      <Head title={t("panel.notes")} />
      <p class="muted">{t("notes.pick")}</p>
    {/if}
  </section>
</div>

<style>
  .notes { display: grid; grid-template-columns: 300px minmax(0, 1fr); gap: 1.4rem; align-items: start; }
  .list { position: sticky; top: 70px; max-height: calc(100vh - 90px); overflow-y: auto; padding-right: 0.3rem; }
  .tools { margin-bottom: 0.5rem; }
  .newNote { display: grid; gap: 0.45rem; margin-bottom: 0.6rem; }
  .modes { gap: 0.25rem; margin: 0.2rem 0 0.4rem; }
  .mode { background: none; border: 1px solid transparent; border-radius: 8px; padding: 0.2rem 0.6rem; font: inherit; font-size: 0.82rem;
    color: var(--c-textMuted); cursor: pointer; }
  .mode.on { border-color: var(--c-border); color: var(--c-text); background: var(--c-bgAlt); }
  .section { margin: 0.9rem 0 0.2rem 0.3rem; text-transform: uppercase; letter-spacing: 0.05em; font-size: 0.72rem; }
  .empty { padding: 0.5rem 0.3rem; }
  .keysHint { margin-top: 1rem; padding: 0 0.3rem; font-size: 0.72rem; }
  .help { margin-bottom: 0.9rem; padding: 0.9rem 1.1rem; }
  .helpList { margin: 0.4rem 0 0; padding-left: 1.6rem; display: grid; gap: 0.15rem; }
  .helpItem { display: flex; gap: 0.8rem; align-items: baseline; width: 100%; text-align: left; background: none; border: none;
    border-radius: 8px; padding: 0.35rem 0.5rem; cursor: pointer; color: var(--c-text); font: inherit; }
  .helpItem:hover, .helpItem:active { background: var(--c-primarySoft); }
  .helpItem code { white-space: pre; font-size: 0.85rem; min-width: 9rem; }
  .helpItem span { color: var(--c-textMuted); font-size: 0.9rem; }
  .md :global(input[type="checkbox"]) { cursor: pointer; accent-color: var(--c-primary); }
  .md.writable { cursor: text; }
  .folder { display: flex; gap: 0.4rem; align-items: center; width: 100%; background: none; border: none; cursor: pointer;
    padding: 0.45rem 0.3rem; font-weight: 600; font-size: 0.82rem; color: var(--c-textMuted); text-align: left; }
  .folder .muted { margin-left: auto; }
  .chev { transition: transform 0.15s; display: inline-block; }
  .chev.shut { transform: rotate(-90deg); }
  .item { display: grid; gap: 0.05rem; padding: 0.45rem 0.6rem; border-radius: 10px; color: var(--c-text); margin-bottom: 1px; }
  .group .item { padding-left: 1.3rem; }
  .item:hover { background: var(--c-primarySoft); }
  .item.active { background: var(--c-primarySoft); }
  .item.active .itemTitle { color: var(--c-primary); }
  .itemTitle { font-size: 0.93rem; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .itemPreview { font-size: 0.8rem; color: var(--c-textMuted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .itemMeta { font-size: 0.7rem; color: var(--c-textMuted); opacity: 0.8; }
  .lock { color: var(--c-accent); font-size: 0.6rem; }
  .noteBar { margin-bottom: 0.9rem; }
  .state.warn { color: var(--c-danger); }
  .back { display: none; }
  .md { padding: 1.4rem 1.6rem; min-height: 50vh; }
  .conflict { border-color: var(--c-warning); }
  @media (max-width: 860px) {
    .notes { grid-template-columns: minmax(0, 1fr); }
    .list { position: static; max-height: none; }
    .notes.reading .list { display: none; }
    .notes:not(.reading) .view { display: none; }
    .back { display: inline-flex; }
    .md { padding: 1rem; }
    .keysHint { display: none; }
  }
</style>
