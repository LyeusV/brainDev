<script lang="ts">
  import Head from "../components/Head.svelte";
    import { api, ApiError } from "../lib/api";
  import { t, errorText, when } from "../lib/i18n";
  import { nav, go } from "../lib/nav.svelte";
  import { render } from "../lib/markdown";
  import { show } from "../lib/toast.svelte";

  type Entry = { path: string; folder: string; name: string; modified: number; private: boolean };
  type Note = { path: string; text: string; hash: string; modified: number; private: boolean };

  let tree = $state<{ folders: string[]; notes: Entry[] } | null>(null);
  let filter = $state("");
  let note = $state<Note | null>(null);
  let draft = $state("");
  let editing = $state(false);
  let conflict = $state(false);
  let creating = $state(false);
  let newFolder = $state("inbox");
  let newName = $state("");
  let closed = $state<Record<string, boolean>>({});
  let error = $state("");
  let dirty = $derived(!!note && draft !== note.text);
  let readOnly = $derived(!!nav.status?.readOnly);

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

  async function create(e: Event) {
    e.preventDefault();
    try {
      const n = await api.act<Note>("notes", "create", { folder: newFolder, name: newName });
      creating = false; newName = "";
      await loadTree();
      go("notes", n.path);
      editing = true;
    } catch (err) { show(errorText(err), "error"); }
  }

  function wiki(e: MouseEvent) {
    const a = (e.target as HTMLElement).closest("a[data-wiki]") as HTMLAnchorElement | null;
    if (!a) return;
    e.preventDefault();
    const target = (a.dataset.wiki || "").toLowerCase().replace(/\.md$/, "");
    const hit = tree?.notes.find((n) => n.name.toLowerCase() === target || n.path.toLowerCase().replace(/\.md$/, "").endsWith(target));
    if (hit) select(hit.path); else show(t("notes.missingLink", { name: a.dataset.wiki || "" }));
  }

  $effect(() => { loadTree(); });
  $effect(() => { const p = nav.arg; open(p); });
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
        <label class="small muted" for="nf">{t("notes.folder")}</label>
        <select id="nf" bind:value={newFolder}>
          <option value="">{t("notes.root")}</option>
          {#each [...new Set(["inbox", "private", "projects", "areas", "resources", "knowledge", ...(tree?.folders ?? [])])].sort() as f}<option value={f}>{f}</option>{/each}
        </select>
        <input type="text" placeholder={t("notes.newName")} bind:value={newName} maxlength="120" />
        <div class="row"><button class="btn small" type="submit">{t("notes.new")}</button><button class="btn ghost small" type="button" onclick={() => (creating = false)}>{t("cancel")}</button></div>
      </form>
    {/if}
    {#if error}<p class="muted">{error}</p>{/if}
    {#if tree}<p class="muted small count">{t("notes.count", { n: tree.notes.length })}</p>{/if}
    {#each groups as g}
      <div class="group">
        <button class="folder" onclick={() => (closed[g.folder] = !closed[g.folder])}>
          <span class="chev" class:shut={closed[g.folder] && !filter}>▾</span>{g.folder || t("notes.root")}<span class="muted small">{g.list.length}</span>
        </button>
        {#if !closed[g.folder] || filter}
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
