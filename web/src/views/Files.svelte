<script lang="ts">
  // Files: the whole brain as a file browser. PC: folder tree on the left, the open folder or file on the right.
  // Phone: one column, a path bar to go up. A text file opens; Markdown shows rendered and edits in the editor,
  // other text files edit as plain text. A picture shows here, a video or sound plays, a PDF opens in a new tab (the browser's own viewer). Saves check the version (never over a newer file).
  import { untrack } from "svelte";
  import { api } from "../lib/api";
  import { t, errorText, when, fmt } from "../lib/i18n";
  import { nav, go } from "../lib/nav.svelte";
  import { toHash } from "../lib/hash";
  import { render, wikiTarget } from "../lib/markdown";
  import { show } from "../lib/toast.svelte";
  import { undoable } from "../lib/undo";
  import NoteEditor from "../components/NoteEditor.svelte";
  import { keep, kept, stored, forget, adopt, compare, onScreen } from "../lib/drafts";
  import { Writer, settled, isOurs } from "../lib/saver";
  import { putIn, addLater } from "../lib/pictures";
  import { SHOWN, change } from "../lib/load.svelte";
  import { ops, view as ask } from "../lib/view";
  import { overlay } from "../lib/overlay";
  import { onArrived, onQueue } from "../lib/queue";
  import Waiting from "../components/Waiting.svelte";

  type Entry = { name: string; path: string; dir: boolean; size: number; modified: number; text: boolean; shown: string; count: number };
  type Dir = { kind: "dir"; path: string; entries: Entry[]; tree: string[]; kept?: number };
  type File = { kind: "file"; path: string; name: string; size: number; modified: number; private: boolean; text: string | null; hash: string;
    notUtf8?: boolean; shown: string; content?: string; kept?: number };

  let view = $state<Dir | File | null>(null);
  let tree = $state<string[]>([]);
  let opened = $state<Record<string, boolean>>({});
  let error = $state("");
  let draft = $state("");
  let editing = $state(false);
  let saving = $state(false);
  let conflict = $state(false);
  let basedOn = $state("");  // the version the draft is written on; not the shown one while the user has not chosen (conflict)
  let broken = $state<string[] | null>(null);
  let readOnly = $derived(!!nav.status?.readOnly);
  let file = $derived(view?.kind === "file" ? (view as File) : null);
  let line = $state.raw(ops());  // what waits to be sent (lib/queue.ts)
  $effect(() => onQueue(() => (line = ops())));
  $effect(() => onArrived((x) => { if ((x.panel === "files" || x.panel === "trash") && !file) load(nav.arg); }));
  let dir = $derived(view?.kind === "dir" ? (overlay("files", view, line) as Dir) : null);
  let dirty = $derived(!!file && file.text !== null && draft !== file.text);
  let isMd = $derived(!!file && file.path.toLowerCase().endsWith(".md"));
  let crumbs = $derived.by(() => {
    const parts = (view?.path ?? "").split("/").filter(Boolean);
    return parts.map((name, i) => ({ name, path: parts.slice(0, i + 1).join("/") }));
  });

  // Leaving a changed file (Back, another panel, another file) saves it first, with the version it was opened at.
  function flush() {
    if (!file || !writer || readOnly || conflict || file.text === null || draft === file.text) return;
    const name = "files:" + file.path, text = draft;
    if (nav.offline) { show(stored(name) ? t("drafts.kept") : t("drafts.noRoom")); return; }
    writer.save(text).then(() => { if (kept(name)?.text === text) forget(name); show(t("saved"), "ok"); },
      () => (stored(name) ? show(t("drafts.kept")) : show(t("drafts.noRoom"), "error")));
  }
  let writer: Writer<File> | null = null;
  let openPlace = $derived(file?.path ?? "");
  $effect(() => {
    if (!openPlace) return;
    const name = "files:" + openPlace;
    onScreen(name, true);
    return () => onScreen(name, false);
  });
  $effect(() => {  // kept in this browser until the server has it
    if (!file || readOnly || file.text === null) return;
    if (draft !== file.text) keep("files:" + file.path, { text: draft, hash: basedOn });
    else if (!conflict) forget("files:" + file.path);
  });

  let turn = 0;
  async function load(path: string) {
    const mine = ++turn;
    flush();
    try {
      await settled("files:" + path);  // its own last save first
      const v = await ask<Dir | File>("files", path ? { path } : {});
      if (mine !== turn) return;  // another place was chosen meanwhile
      if (file && file.path !== path) flush();  // the old one was still open for writing
      const d = v.kind === "file" && v.text !== null && !readOnly ? adopt("files:" + v.path) : null;
      if (d && v.kind === "file" && isOurs("files:" + v.path, v.text)) d.hash = v.hash;
      const what = v.kind === "file" ? compare(d, v.text ?? "", v.hash) : "none";
      if (v.kind === "file") { writer = new Writer("files", v.path, v.hash); basedOn = what === "ask" ? d!.hash ?? "" : v.hash; }
      saving = false;
      draft = what !== "none" ? d!.text : v.kind === "file" ? v.text ?? "" : "";
      view = v; error = ""; editing = what !== "none"; conflict = what === "ask";
      if (what === "goOn" && !nav.offline) show(t("drafts.restored"));
      if (v.kind === "dir") tree = v.tree;
      const parts = (v.kind === "dir" ? v.path : v.path.split("/").slice(0, -1).join("/")).split("/").filter(Boolean);
      for (let i = 1; i <= parts.length; i++) opened[parts.slice(0, i).join("/")] = true;
      if (v.kind === "dir" && !v.path) loadBroken();
      if (!tree.length) { const root = await ask<Dir>("files"); tree = root.tree; }
    } catch (e) { if (mine === turn) { if (view) flush(); error = errorText(e); view = null; } }
  }
  async function loadBroken() {  // every note is read for it: the page does not wait
    try { broken = (await ask("files", { broken: "1" }, 120_000)).brokenLinks; } catch { broken = null; }
  }
  function openPath(path: string) { go("files", path); }
  $effect(() => { const p = nav.arg; untrack(() => load(p)); });  // only the address reruns it, not the draft

  // The folder tree: children of a folder from the flat list of every folder.
  function children(parent: string): string[] {
    return tree.filter((f) => (parent ? f.startsWith(parent + "/") && !f.slice(parent.length + 1).includes("/") : !f.includes("/")));
  }
  let here = $derived(dir ? dir.path : file ? file.path.split("/").slice(0, -1).join("/") : "");

  async function save() {
    if (!file || !writer || !dirty || saving || conflict) return;
    if (nav.offline) { show(stored("files:" + file.path) ? t("drafts.kept") : t("drafts.noRoom")); return; }  // sent when the server is there
    saving = true;
    const path = file.path, text = draft, mine = writer;
    try {
      const n = await mine.save(text);
      if (writer === mine && file) {  // still here; what was typed meanwhile stays
        view = n; basedOn = n.hash;
        if (draft === text) draft = n.text ?? text;
      } else if (kept("files:" + path)?.text === text) forget("files:" + path);
      show(t("saved"), "ok");
    } catch (e: any) {
      if (e?.code === "changedMeanwhile" && writer === mine) conflict = true;
      show(errorText(e), "error");
    } finally { if (writer === mine) saving = false; }
  }
  async function useMine() {
    if (!file) return;
    const text = draft, path = file.path;
    try {  // over the other version, which goes to the trash
      const now = await api.panel<File>("files", { path });
      const own = new Writer<File>("files", path, now.hash), saved = await own.save(text, true);
      if (file?.path !== path) return;
      writer = own; view = saved; basedOn = saved.hash; if (draft === text) draft = saved.text ?? text;
      conflict = false;
      show(t("drafts.otherInTrash"), "ok");
    } catch (e) { show(errorText(e), "error"); }
  }
  async function useTheirs() {
    if (!file || !confirm(t("drafts.discard"))) return;
    const path = file.path;
    draft = file.text ?? ""; view = null;
    forget("files:" + path);
    await load(path);
  }
  async function linkClick(e: MouseEvent) {  // a [[link]] in a note shown here
    const a = (e.target as HTMLElement).closest("a") as HTMLAnchorElement | null;
    if (!a || a.dataset.wiki === undefined) return;
    e.preventDefault();
    if (!a.dataset.wiki) return;  // [text](#part)
    try {
      const to = await wikiTarget((await ask("notes")).notes, a.dataset.wiki, file?.path ?? "", ask), path = to.note ?? to.file;
      if (path) go("files", path); else show(t("notes.missingLink", { name: a.dataset.wiki }));
    } catch (err) { show(errorText(err), "error"); }
  }
  let closed = false;  // this screen is no longer shown
  const latePicture = (path: string) => (insert: string, at: number, was: string) => {
    const change = (text: string) => putIn(text, was, at, insert);
    if (!closed && file?.path === path) { draft = change(draft); if (!editing) save(); }  // Done was pressed before it arrived
    else addLater("files", path, insert, change);
  };
  async function stopEdit() { if (dirty) await save(); if (!dirty || nav.offline) editing = false; }
  async function trash() {
    if (!file || readOnly) return;
    if (dirty && !confirm(t("drafts.discard"))) return;
    draft = file.text ?? ""; conflict = false;
    const path = file.path, parent = path.split("/").slice(0, -1).join("/");
    const out = await change("files", "trash", { path, hash: file.hash, content: file.content ?? "" }, path);  // one that changed elsewhere meanwhile is not deleted
    if (!out) { load(path); return; }
    forget("files:" + path);
    go("files", parent);
    undoable(t("notes.trashed", { name: path }), out, () => go("files", path));
  }
  function raw(f: File): string { return `/api/files/raw?path=${encodeURIComponent(f.path)}&v=${f.modified}`; }
  function size(n: number): string {
    return n < 1024 ? `${n} B` : n < 1048576 ? `${fmt(Math.round(n / 102.4) / 10)} KB` : `${fmt(Math.round(n / 104857.6) / 10)} MB`;
  }
  function keys(e: KeyboardEvent) {
    if (nav.panel !== "files") return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s" && editing && !isMd) { e.preventDefault(); save(); }
    if (e.key === "Escape" && editing && !(e.target as HTMLElement).closest(".cm-editor, textarea")) stopEdit();
  }
  async function shownAgain() {  // the server is there again: what was typed meanwhile goes to it
    if (dirty && !nav.offline && !view?.kept) { await save(); return; }
    if (dirty && nav.offline) return;
    const was = editing;
    if (view?.kept || error || dir) { await load(nav.arg); if (dirty && !conflict && !nav.offline) { editing = was; await save(); } }
  }
  $effect(() => {
    window.addEventListener("keydown", keys);
    window.addEventListener(SHOWN, shownAgain);
    return () => { window.removeEventListener("keydown", keys); window.removeEventListener(SHOWN, shownAgain); flush(); closed = true; };
  });
</script>

{#snippet branch(parent: string, depth: number)}
  {#each children(parent) as f (f)}
    {@const kids = children(f).length}
    <div class="node" style:--depth={depth}>
      <button class="twist" class:shut={!opened[f]} class:none={!kids} aria-label={opened[f] ? t("files.collapse") : t("files.expand")}
        aria-expanded={kids ? !!opened[f] : undefined} onclick={() => (opened[f] = !opened[f])} tabindex={kids ? 0 : -1}><svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M6 9l6 6 6-6" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
      <a href={toHash("files", f)} class="nodeName" class:active={here === f} onclick={(e) => { e.preventDefault(); openPath(f); }}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M3 7h6l2 2h10v10H3z" stroke="currentColor" stroke-width="1.7" fill="none" stroke-linejoin="round"/></svg>
        <span>{f.slice(f.lastIndexOf("/") + 1)}</span>
      </a>
    </div>
    {#if opened[f] && kids}{@render branch(f, depth + 1)}{/if}
  {/each}
{/snippet}

<div class="files">
  <aside class="treeCol">
    <h1>{t("panel.files")}</h1>
    <nav class="tree" aria-label={t("files.folders")}>
      <a href="#files" class="nodeName rootNode" class:active={here === "" && !!dir} onclick={(e) => { e.preventDefault(); openPath(""); }}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M3 12l9-8 9 8M5 10v10h14V10" stroke="currentColor" stroke-width="1.7" fill="none" stroke-linejoin="round"/></svg>
        <span>{nav.status?.title || "Brain"}</span>
      </a>
      {@render branch("", 0)}
    </nav>
  </aside>

  <section class="main">
    <nav class="crumbs" aria-label={t("files.path")}>
      <a href="#files" onclick={(e) => { e.preventDefault(); openPath(""); }}>{nav.status?.title || "Brain"}</a>
      {#each crumbs as c, i}
        <span class="sep" aria-hidden="true">/</span>
        {#if i < crumbs.length - 1 || dir}<a href={toHash("files", c.path)} onclick={(e) => { e.preventDefault(); openPath(c.path); }}>{c.name}</a>
        {:else}<span class="cur">{c.name}</span>{/if}
      {/each}
    </nav>

    <Waiting panels={["files"]} onOpen={openPath} />
    {#if error}<div class="card"><p>{error}</p><button class="btn small" onclick={() => load(nav.arg)}>{t("retry")}</button></div>
    {:else if dir}
      {#if dir.path}
        <button class="btn ghost small up" onclick={() => openPath(dir!.path.split("/").slice(0, -1).join("/"))}>&#8592; {t("files.up")}</button>
      {/if}
      {#if dir.entries.length}
        <ul class="entries">
          {#each dir.entries as e (e.path)}
            <li>
              <a href={toHash("files", e.path)} class="ent" class:dim={!e.dir && !e.text && !e.shown} onclick={(ev) => { ev.preventDefault(); openPath(e.path); }}>
                {#if e.dir}
                  <svg class="ico folderIco" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M3 7h6l2 2h10v10H3z" stroke="currentColor" stroke-width="1.7" fill="none" stroke-linejoin="round"/></svg>
                {:else}
                  <svg class="ico" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M6 3h9l4 4v14H6zM14 3v5h5" stroke="currentColor" stroke-width="1.6" fill="none" stroke-linejoin="round"/></svg>
                {/if}
                <span class="entName">{e.name}</span>
                <span class="entMeta">{e.dir ? t("files.items", { n: e.count }) : size(e.size)}</span>
                <span class="entDate">{when(e.modified)}</span>
              </a>
            </li>
          {/each}
        </ul>
      {:else}<p class="muted emptyDir">{t("files.empty")}</p>{/if}
      {#if !dir.path && broken}
        <details class="card broken">
          <summary>{t("files.broken")} <span class="muted">({broken.length})</span></summary>
          {#if broken.length}<ul class="list">{#each broken as m}<li class="small">{m}</li>{/each}</ul>
          {:else}<p class="muted">{t("files.noBroken")}</p>{/if}
        </details>
      {/if}
    {:else if file}
      <div class="fileBar">
        <div class="grow fileInfo">
          <strong class="fileName">{file.name}</strong>
          <span class="muted small">{size(file.size)} · {when(file.modified)}{#if saving} · {t("notes.saving")}{:else if dirty} · {t("notes.unsaved")}{/if}</span>
        </div>
        {#if file.text !== null && !readOnly}
          {#if editing && !isMd}<button class="btn small" onclick={save} disabled={!dirty || saving}>{t("save")}</button>{/if}
          <button class="btn small" class:ghost={!editing} onclick={() => (editing ? stopEdit() : (editing = true))}>{editing ? t("notes.done") : t("edit")}</button>
        {/if}
        {#if isMd}<button class="btn ghost small" onclick={() => go("notes", file!.path)}>{t("files.inNotes")}</button>{/if}
        {#if !readOnly}
          <button class="iconBtn" title={t("delete")} aria-label={t("delete")} onclick={trash}>
            <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round"/></svg>
          </button>
        {/if}
      </div>
      {#if conflict}<div class="card conflictBox"><span class="grow">{t("files.conflict")}</span>
        <button class="btn small" onclick={useMine}>{t("drafts.useMine")}</button>
        <button class="btn ghost small" onclick={useTheirs}>{t("drafts.useTheirs")}</button></div>{/if}
      {#if file.shown === "image"}
        <a class="picture" href={raw(file)} target="_blank" rel="noopener" title={t("files.newTab")}><img src={raw(file)} alt={file.name} /></a>
      {:else if file.shown === "video" || file.shown === "audio"}
        <div class="md">{@html render(`![[${file.path}]]`)}</div>
      {:else if file.shown === "pdf"}
        <div class="card"><a class="btn" href={raw(file)} target="_blank" rel="noopener">{t("files.openPdf")}</a></div>
      {:else if file.text === null}
        <div class="card"><p class="muted">{file.notUtf8 ? t("files.notUtf8") : t("files.noPreview")}</p></div>
      {:else if editing && isMd}
        {#key file.path}<NoteEditor value={draft} onChange={(v) => (draft = v)} onSave={save} focus={true} picturesPrivate={file.private} onLate={latePicture(file.path)} />{/key}
        <p class="muted small">{t("files.mdSaves")}</p>
      {:else if editing}
        <textarea class="plain" bind:value={draft} spellcheck="false" aria-label={file.name}></textarea>
      {:else if isMd}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
        <article class="md paper" onclick={linkClick}>{@html render(draft, file.path)}</article>
      {:else}
        <pre class="paper plainView">{draft}</pre>
      {/if}
    {:else}<p class="muted">{t("loading")}</p>{/if}
  </section>
</div>

<style>
  .files { display: grid; grid-template-columns: minmax(13rem, 17rem) minmax(0, 1fr); gap: clamp(1rem, 2.5vw, 2rem); align-items: start; }
  .treeCol { position: sticky; top: calc(var(--headH, 57px) + 1rem); max-height: calc(100dvh - var(--headH, 57px) - 2rem); overflow-y: auto; scrollbar-width: thin; }
  .treeCol h1 { margin-bottom: 0.8rem; }
  .tree { display: grid; gap: 1px; }
  .node { display: flex; align-items: center; padding-left: calc(var(--depth) * 0.9rem); min-width: 0; }
  .twist { width: 1.5rem; height: 1.8rem; flex: 0 0 auto; background: none; border: none; color: var(--c-textMuted); cursor: pointer; padding: 0;
    transition: transform 0.12s; font-size: 0.8rem; }
  .twist.shut { transform: rotate(-90deg); }
  .twist.none { visibility: hidden; }
  .nodeName { flex: 1; min-width: 0; display: flex; align-items: center; gap: 0.45rem; padding: 0.3rem 0.5rem; border-radius: var(--cornerS);
    color: var(--c-text); font-size: 0.9rem; }
  .nodeName span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .nodeName svg { flex: 0 0 auto; color: var(--c-textMuted); }
  .nodeName:hover { background: var(--c-primarySoft); color: var(--c-text); }
  .nodeName.active { background: var(--c-primarySoft); color: var(--c-primary); font-weight: 600; }
  .rootNode { margin-bottom: 0.2rem; font-weight: 600; }
  .main { min-width: 0; }
  .crumbs { display: flex; flex-wrap: wrap; align-items: center; gap: 0.3rem; margin-bottom: 0.9rem; font-size: 0.9rem; min-width: 0; }
  .crumbs a, .crumbs .cur { overflow-wrap: anywhere; }
  .crumbs .cur { font-weight: 600; }
  .sep { color: var(--c-textMuted); }
  .up { margin-bottom: 0.6rem; }
  .entries { list-style: none; margin: 0; padding: 0; border: 1px solid var(--c-border); border-radius: var(--cornerL); background: var(--c-bgAlt); overflow: hidden; }
  .entries li + li { border-top: 1px solid var(--c-divider); }
  .ent { display: grid; grid-template-columns: auto minmax(0, 1fr) auto auto; gap: 0.3rem 0.8rem; align-items: center; padding: 0.6rem 0.9rem;
    color: var(--c-text); }
  .ent:hover { background: var(--c-primarySoft); color: var(--c-text); }
  .ent.dim .entName { color: var(--c-textMuted); }
  .ico { color: var(--c-textMuted); }
  .folderIco { color: var(--c-primary); }
  .entName { overflow-wrap: anywhere; }
  .entMeta, .entDate { font-size: 0.8rem; color: var(--c-textMuted); white-space: nowrap; font-variant-numeric: tabular-nums; }
  .emptyDir { padding: 1rem; border: 1px dashed var(--c-border); border-radius: var(--cornerL); }
  .broken { margin-top: 1rem; }
  .fileBar { display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap; margin-bottom: 0.8rem; }
  .fileInfo { display: grid; min-width: 0; }
  .fileName { overflow-wrap: anywhere; }
  .paper { background: var(--c-bgAlt); border: 1px solid var(--c-border); border-radius: var(--cornerXL); padding: clamp(1rem, 3vw, 2rem); min-height: 40vh; }
  .picture { display: block; }
  .picture img { display: block; max-width: 100%; max-height: 80vh; border: 1px solid var(--c-border); border-radius: var(--cornerL); }
  .plainView { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 0.86rem; margin: 0; }
  .plain { min-height: 60vh; font-family: ui-monospace, "Cascadia Code", Consolas, monospace; font-size: 0.86rem; line-height: 1.55; }
  .conflictBox .grow { flex: 1 1 16rem; }
  .conflictBox { display: flex; gap: 0.6rem; align-items: center; flex-wrap: wrap; border-color: var(--c-warning); }
  @media (max-width: 860px) {
    .files { grid-template-columns: minmax(0, 1fr); }
    .treeCol { position: static; max-height: none; }
    .tree { display: none; }
    .ent { grid-template-columns: auto minmax(0, 1fr) auto; }
    .entDate { display: none; }
  }
</style>
