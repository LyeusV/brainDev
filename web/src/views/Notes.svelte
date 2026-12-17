<script lang="ts">
  import Head from "../components/Head.svelte";
    import { api, ApiError } from "../lib/api";
  import { t, errorText, when } from "../lib/i18n";
  import { nav, go } from "../lib/nav.svelte";
  import { render, taskLines, flipTask } from "../lib/markdown";
  import { show } from "../lib/toast.svelte";

  const MD_HELP: [string, string][] = [
    ["# Title", "md.h1"], ["## Section", "md.h2"], ["**bold**", "md.bold"], ["*italic*", "md.italic"],
    ["~~old~~", "md.strike"], ["- item", "md.list"], ["1. item", "md.numbered"], ["- [ ] task", "md.task"],
    ["- [x] task", "md.done"], ["[[noteName]]", "md.wiki"], ["[text](https://...)", "md.link"], ["> quote", "md.quote"],
    ["`code`", "md.code"], ["```\ncode\n```", "md.codeBlock"], ["---", "md.rule"], ["| a | b |", "md.table"],
  ];

  type Entry = { path: string; folder: string; name: string; modified: number; private: boolean };
  type Note = { path: string; text: string; hash: string; modified: number; private: boolean };

  let tree = $state<{ folders: string[]; notes: Entry[] } | null>(null);
  let filter = $state("");
  let note = $state<Note | null>(null);
  let draft = $state("");
  let editing = $state(false);
  let conflict = $state(false);
  let creating = $state(false);
  let newFolder = $state("notes");
  let newTitle = $state("");
  let newText = $state("");
  let help = $state(false);
  let opened = $state<Record<string, boolean>>({});  // folders start closed; a click or the open note opens one
  let error = $state("");
  let dirty = $derived(!!note && draft !== note.text);
  let readOnly = $derived(!!nav.status?.readOnly);

  // Where a new note may go: notes/ first (default), its subfolders, each project, then knowledge, resources, private.
  let targets = $derived.by(() => {
    const all = tree?.folders ?? [];
    const sub = (root: string, depth: number) => all.filter((f) => f.startsWith(root + "/") && f.split("/").length === depth).sort();
    return ["notes", ...sub("notes", 2), ...sub("projects", 2), "knowledge", "resources", "private"];
  });

  let groups = $derived.by(() => {
    const q = filter.trim().toLowerCase();
    const out = new Map<string, Entry[]>();
    for (const n of tree?.notes ?? []) {
      if (q && !n.path.toLowerCase().includes(q)) continue;
      const list = out.get(n.folder) ?? [];
      list.push(n);
      out.set(n.folder, list);
    }
    return [...out.entries()].sort(([a], [b]) => a.localeCompare(b))
      .map(([folder, list]) => ({ folder, list: list.sort((a, b) => a.name.localeCompare(b.name)) }));
  });

  async function loadTree() {
    try { tree = await api.panel("notes"); error = ""; } catch (e) { error = errorText(e); }
  }

  async function open(path: string) {
    if (!path || !path.endsWith(".md")) { note = null; if (path) filter = path; return; }
    try {
      const n = await api.panel<Note>("notes", { path });
      note = n; draft = n.text; conflict = false; editing = false;
    } catch (e) { show(errorText(e), "error"); note = null; }
  }

  function select(path: string) {
    if (dirty && !confirm(t("notes.unsaved") + " · " + t("cancel") + "?")) return;
    go("notes", path);
  }

  async function save() {
    if (!note || !dirty || readOnly) return;
    try {
      const n = await api.act<Note>("notes", "save", { path: note.path, text: draft, hash: note.hash });
      note = n; draft = n.text; conflict = false;
      show(t("saved"), "ok");
      loadTree();
    } catch (e) {
      if (e instanceof ApiError && e.code === "changedMeanwhile") conflict = true;
      else show(errorText(e), "error");
    }
  }

  async function reload() {
    if (!note) return;
    const path = note.path;
    note = null;
    await open(path);
  }

  async function trash() {
    if (!note || !confirm(t("notes.trashConfirm", { name: note.path }))) return;
    try { tree = await api.act("notes", "trash", { path: note.path }); note = null; go("notes"); }
    catch (e) { show(errorText(e), "error"); }
  }

  async function copy(text: string) {
    try { await navigator.clipboard.writeText(text); }
    catch {  // older phone browsers, or no permission: the old way
      const area = Object.assign(document.createElement("textarea"), { value: text });
      document.body.append(area); area.select(); document.execCommand("copy"); area.remove();
    }
    show(t("md.copied", { text }), "ok");
  }

  async function create(e: Event) {
    e.preventDefault();
    try {
      const n = await api.act<Note>("notes", "create", { folder: newFolder, title: newTitle, text: newText });
      creating = false; newTitle = ""; newText = "";
      show(t("notes.created", { path: n.path }), "ok");
      await loadTree();
      go("notes", n.path);
      editing = true;
    } catch (err) { show(errorText(err), "error"); }
  }

  // A click on a task box in the preview flips that `- [ ]` line and saves (no separate todo code). The line comes
  // from the same Markdown parser that drew the boxes, so the n-th box is always the n-th task line.
  let ticking = false;
  async function tick(box: HTMLInputElement, article: HTMLElement) {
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

  function wiki(e: MouseEvent) {
    const box = (e.target as HTMLElement).closest("input[type=checkbox]") as HTMLInputElement | null;
    if (box) { e.preventDefault(); if (!readOnly) tick(box, e.currentTarget as HTMLElement); return; }
    const a = (e.target as HTMLElement).closest("a[data-wiki]") as HTMLAnchorElement | null;
    if (!a) return;
    e.preventDefault();
    const target = (a.dataset.wiki || "").toLowerCase().replace(/\.md$/, "");
    const hit = tree?.notes.find((n) => n.name.toLowerCase() === target || n.path.toLowerCase().replace(/\.md$/, "").endsWith(target));
    if (hit) select(hit.path); else show(t("notes.missingLink", { name: a.dataset.wiki || "" }));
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
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  });
</script>

<div class="notes" class:reading={!!nav.arg}>
  <aside class="list">
    <div class="row tools">
      <input type="search" placeholder={t("notes.filter")} bind:value={filter} aria-label={t("notes.filter")} />
      {#if !readOnly}<button class="btn small" onclick={() => (creating = !creating)} title={t("notes.new")}>+</button>{/if}
    </div>
    {#if creating}
      <form class="card newNote" onsubmit={create}>
        <!-- svelte-ignore a11y_autofocus -->
        <input type="text" placeholder={t("notes.newTitle")} bind:value={newTitle} maxlength="120" aria-label={t("notes.newTitle")} autofocus />
        <select bind:value={newFolder} aria-label={t("notes.folder")}>
          {#each targets as f}<option value={f}>{f}</option>{/each}
        </select>
        <textarea rows="3" placeholder={t("notes.firstText")} bind:value={newText} aria-label={t("notes.firstText")}
          onkeydown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) create(e); }}></textarea>
        <p class="small muted hint">{t("notes.nameHint")}</p>
        <div class="row"><button class="btn small" type="submit" disabled={!newTitle.trim()}>{t("notes.new")}</button><button class="btn ghost small" type="button" onclick={() => (creating = false)}>{t("cancel")}</button></div>
      </form>
    {/if}
    {#if error}<p class="muted">{error}</p>{/if}
    {#if tree}<p class="muted small count">{t("notes.count", { n: tree.notes.length })}</p>{/if}
    {#each groups as g}
      <div class="group">
        <button class="folder" onclick={() => (opened[g.folder] = !opened[g.folder])} aria-expanded={!!opened[g.folder] || !!filter}>
          <span class="chev" class:shut={!opened[g.folder] && !filter}>▾</span>{g.folder || t("notes.root")}<span class="muted small">{g.list.length}</span>
        </button>
        {#if opened[g.folder] || filter}
          {#each g.list as n}
            <a href={"#notes/" + n.path} class="item" class:active={nav.arg === n.path} onclick={(e) => { e.preventDefault(); select(n.path); }}>
              <span class="grow">{n.name}</span>{#if n.private}<span class="lock" title={t("notes.private")}>●</span>{/if}
            </a>
          {/each}
        {/if}
      </div>
    {/each}
  </aside>

  <section class="view">
    {#if note}
      <div class="row wrap noteBar">
        <button class="btn ghost small back" onclick={() => select("")}>← {t("back")}</button>
        <div class="grow">
          <div class="path">{note.path}</div>
          <div class="muted small">{t("notes.modified", { d: when(note.modified) })}{#if note.private} · <span class="tag">{t("notes.private")}</span>{/if}{#if dirty} · <span class="tag warn">{t("notes.unsaved")}</span>{/if}</div>
        </div>
        {#if !readOnly}
          <button class="btn ghost small" onclick={() => (help = !help)} title={t("md.help")} aria-label={t("md.help")} aria-pressed={help}>?</button>
          <button class="btn ghost small" onclick={() => (editing = !editing)}>{editing ? t("preview") : t("edit")}</button>
          {#if dirty}<button class="btn small" onclick={save}>{t("save")}</button>{/if}
          <button class="iconBtn" title={t("delete")} aria-label={t("delete")} onclick={trash}>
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
        {#await import("../components/Editor.svelte")}<p class="muted">{t("loading")}</p>{:then m}<m.default value={draft} onChange={(v: string) => (draft = v)} onSave={save} />{/await}
      {:else}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
        <article class="md card" onclick={wiki}>{@html render(draft)}</article>
      {/if}
    {:else}
      <Head title={t("panel.notes")} />
      <p class="muted">{t("notes.pick")}</p>
    {/if}
  </section>
</div>

<style>
  .notes { display: grid; grid-template-columns: 290px minmax(0, 1fr); gap: 1.4rem; align-items: start; }
  .list { position: sticky; top: 70px; max-height: calc(100vh - 90px); overflow-y: auto; padding-right: 0.3rem; }
  .tools { margin-bottom: 0.6rem; }
  .count { margin: 0.2rem 0 0.4rem; }
  .newNote { display: grid; gap: 0.5rem; padding: 0.8rem; }
  .newNote textarea { resize: vertical; font: inherit; }
  .hint { margin: 0; }
  .help { margin-bottom: 0.9rem; padding: 0.9rem 1.1rem; }
  .helpList { margin: 0.4rem 0 0; padding-left: 1.6rem; display: grid; gap: 0.15rem; }
  .helpItem { display: flex; gap: 0.8rem; align-items: baseline; width: 100%; text-align: left; background: none; border: none;
    border-radius: 8px; padding: 0.35rem 0.5rem; cursor: pointer; color: var(--c-text); font: inherit; }
  .helpItem:hover, .helpItem:active { background: var(--c-primarySoft); }
  .helpItem code { white-space: pre; font-size: 0.85rem; min-width: 9rem; }
  .helpItem span { color: var(--c-textMuted); font-size: 0.9rem; }
  .md :global(input[type="checkbox"]) { cursor: pointer; accent-color: var(--c-primary); }
  .folder { display: flex; gap: 0.4rem; align-items: center; width: 100%; background: none; border: none; cursor: pointer;
    padding: 0.45rem 0.3rem; font-weight: 600; font-size: 0.82rem; color: var(--c-textMuted); text-align: left; }
  .folder .muted { margin-left: auto; }
  .chev { transition: transform 0.15s; display: inline-block; }
  .chev.shut { transform: rotate(-90deg); }
  .item { display: flex; align-items: center; padding: 0.32rem 0.6rem 0.32rem 1.3rem; border-radius: 8px; color: var(--c-text); font-size: 0.92rem; }
  .item:hover { background: var(--c-primarySoft); }
  .item.active { background: var(--c-primarySoft); color: var(--c-primary); font-weight: 500; }
  .lock { color: var(--c-accent); font-size: 0.6rem; }
  .noteBar { margin-bottom: 0.9rem; }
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
  }
</style>
