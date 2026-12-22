<script lang="ts">
  // Notes: one plain list, newest first, grouped by when it changed, with folder choices on top (default notes +
  // private, remembered on this device) and search in names, titles and text. The note is a page on the right (PC) or
  // full screen (phone): its title once, large; a click on the text writes, and it saves by itself. New note: a quick
  // popup (+ or n).
  import { untrack } from "svelte";
  import { api, ApiError } from "../lib/api";
  import { t, errorText, when } from "../lib/i18n";
  import { nav, go, backCloses } from "../lib/nav.svelte";
  import { render, taskLines, flipTask, pageOf, withTitle } from "../lib/markdown";
  import { show } from "../lib/toast.svelte";
  import { remember, recall } from "../lib/settings.svelte";
  import { loadEditor } from "../lib/editorLoad";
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
  const ID_NAME = /^(note|private|task|capture)-[a-z0-9]{8}$/;  // core/names.py: only such a note takes its title from its text
  const stem = (path: string) => path.slice(path.lastIndexOf("/") + 1).replace(/\.md$/, "");
  let page = $derived(note ? pageOf(draft, note.title) : null);
  let canTitle = $derived(!!note && !readOnly && !conflict && ID_NAME.test(stem(note.path)) && !/^---\n(?:.*\n)*?title:[ \t]*\S/.test(draft));
  let named = $derived(!!note && note.title !== stem(note.path));
  async function setTitle(box: HTMLTextAreaElement) {
    if (!note || box.value.trim() === (named ? note.title : "")) return;
    draft = withTitle(draft, box.value);
    await save();
  }
  function grow(el: HTMLTextAreaElement, _title: string) {  // a long title wraps: the box is as tall as its text
    const fit = () => { el.style.height = "auto"; el.style.height = `${el.scrollHeight}px`; };
    fit();
    el.addEventListener("input", fit);
    window.addEventListener("resize", fit);
    return { update: () => queueMicrotask(fit), destroy: () => { el.removeEventListener("input", fit); window.removeEventListener("resize", fit); } };
  }
  function titleKeys(e: KeyboardEvent) {
    const box = e.target as HTMLTextAreaElement;
    if (e.key === "Enter") { e.preventDefault(); box.blur(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); box.value = named ? note!.title : ""; box.blur(); }
  }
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
  <a href={"#notes/" + n.path} class="item" class:active={nav.arg === n.path} onclick={(e) => { e.preventDefault(); select(n.path); }}>
    <span class="itemTop">
      <span class="itemTitle" class:idName={n.title === n.name && ID_NAME.test(n.name)}>{n.title}</span>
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
          <span class="muted small meta"><span class="metaPath">{note.path}</span> · <span class="state" class:warn={failed || conflict}>{saving ? t("notes.saving") : failed ? t("notes.notSaved") : dirty ? t("notes.unsaved") : t("notes.allSaved")}</span></span>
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
      <div class="page">
      {#if !editing || !page?.heading}
        {#if canTitle}
          <textarea class="pageTitle" rows="1" maxlength="120" value={named ? note.title : ""} placeholder={note.title} use:grow={note.title}
            title={t("notes.setTitle")} aria-label={t("notes.newTitle")} onchange={(e) => setTitle(e.currentTarget)} onkeydown={titleKeys}></textarea>
        {:else}<h1 class="pageTitle">{note.title}</h1>{/if}
        <p class="facts muted small">
          <span>{t("notes.modified", { d: when(note.modified) })}</span>
          {#if !editing}{#each page?.props ?? [] as [k, v]}<span><span class="factKey">{k}</span> {v}</span>{/each}{/if}
        </p>
      {/if}
      {#if editing}
        {#await loadEditor()}<p class="muted">{t("loading")}</p>{:then Editor}<Editor value={draft} onChange={(v: string) => (draft = v)} onSave={save} focus={true} {startAt} />{/await}
      {:else}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
        <article class="md paper" class:writable={!readOnly} onclick={previewClick} title={readOnly ? "" : t("notes.clickToEdit")}>
          {#if page?.body.trim()}{@html render(page.body)}{:else}<p class="muted">{t("notes.emptyNote")}</p>{/if}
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
  .itemTitle.idName { font-weight: 400; color: var(--c-textMuted); }  /* no title written: the file name, and the text says what it is */
  .item:has(.idName) .itemText { color: var(--c-text); }
  .itemWhen { flex: 0 0 auto; font-size: 0.75rem; color: var(--c-textMuted); font-variant-numeric: tabular-nums; }
  .itemText { font-size: 0.86rem; color: var(--c-textMuted); display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2;
    -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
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
  .pageTitle { display: block; width: 100%; margin: 0; padding: 0 !important; border: none !important; box-shadow: none !important; background: none !important;
    font-size: clamp(1.55rem, 1.2rem + 1.6vw, 2.1rem); font-weight: 600; line-height: 1.25; letter-spacing: -0.02em; overflow-wrap: anywhere;
    min-height: 0; resize: none; overflow: hidden; }
  .pageTitle::placeholder { color: var(--c-textMuted); font-weight: 400; opacity: 0.75; }
  .facts { display: flex; flex-wrap: wrap; gap: 0.2rem 1rem; margin: 0.35rem 0 1.3rem; }
  .factKey { opacity: 0.75; }
  .paper { min-height: 50vh; font-size: 1.06rem; line-height: 1.75; padding-bottom: 4rem; }
  .paper :global(> :first-child) { margin-top: 0; }
  .paper :global(input[type="checkbox"]) { cursor: pointer; }
  .md.writable { cursor: text; }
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
