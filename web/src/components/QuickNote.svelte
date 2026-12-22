<script lang="ts">
  // Quick note: a popup with the cursor already in the text, an optional title, and a place picker that remembers
  // the last choice. Nothing is made until something is typed; then it saves while you write (note-<id>.md).
  import { onMount, tick } from "svelte";
  import { api, ApiError } from "../lib/api";
  import { t, errorText } from "../lib/i18n";
  import { backCloses } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  import { remember, recall } from "../lib/settings.svelte";
  import { loadEditor } from "../lib/editorLoad";

  let { places, onClose }: { places: { value: string; label: string }[]; onClose: (path: string) => void } = $props();

  const SAVE_MS = 700;
  const saved = recall("quickPlace") ?? "notes";
  const known = () => places.some((p) => p.value === saved);  // the remembered place, if it still exists
  let place = $state(known() ? saved : "notes");
  let title = $state("");
  let body = $state("");
  let path = $state("");
  let hash = "";
  let sent = "";  // the text the server has
  let busy = $state(false);
  let failed = $state(false);
  let closing = false;
  let timer = 0;
  let dialog: HTMLDivElement | undefined = $state();
  let titleBox: HTMLInputElement | undefined = $state();

  let text = $derived(title.trim() ? `# ${title.trim()}\n\n${body}` : body);
  let status = $derived(busy ? t("notes.saving") : failed ? t("notes.notSaved") : path && text === sent ? t("notes.allSaved") : "");

  function schedule() { clearTimeout(timer); timer = window.setTimeout(save, SAVE_MS); }
  $effect(() => { text; if (!closing) schedule(); });

  // One save at a time; what is typed meanwhile goes in the next one.
  async function save(): Promise<void> {
    if (busy) { schedule(); return; }
    const now = text;
    if (now === sent || (!path && !now.trim())) return;
    busy = true;
    try {
      const n = path ? await api.act("notes", "save", { path, text: now, hash })
                     : await api.act("notes", "create", { folder: place, text: now });
      path = n.path; hash = n.hash; sent = now; failed = false;
      remember("quickPlace", place);
    } catch (e) {
      failed = true;
      if (!(e instanceof ApiError && e.code === "network")) show(errorText(e), "error");
    } finally {
      busy = false;
    }
  }

  let triedOnce = false;
  async function close() {
    if (closing) return;
    closing = true;
    clearTimeout(timer);
    while (busy) await new Promise((r) => setTimeout(r, 50));
    if (text !== sent) await save();
    if (failed && text.trim()) {  // keep the popup: the text is not saved anywhere; the second try offers a way out
      if (triedOnce && confirm(t("notes.quickDiscard"))) {
        try { await navigator.clipboard.writeText(text); } catch { /* no clipboard */ }
        onClose(path);
      }
      triedOnce = true; closing = false; return false;
    }
    if (path && !text.trim()) {  // emptied again: the made note goes away (to the trash, K17)
      try { await api.act("notes", "trash", { path }); } catch { /* left as an empty note */ }
      path = "";
    }
    onClose(path);
  }
  backCloses(() => true, close);

  function keys(e: KeyboardEvent) {
    if (e.key === "Escape" && !e.defaultPrevented) { e.preventDefault(); close(); }
    else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); close(); }
  }
  function titleKeys(e: KeyboardEvent) {  // Enter or Down in the title: on to the text
    if (e.key === "Enter" || e.key === "ArrowDown") {
      e.preventDefault();
      (dialog?.querySelector(".cm-content") as HTMLElement | null)?.focus();
    }
  }

  onMount(() => {
    const before = document.activeElement as HTMLElement | null;
    document.body.classList.add("modalOpen");
    return () => { clearTimeout(timer); document.body.classList.remove("modalOpen"); before?.focus?.(); };
  });
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="backdrop" onpointerdown={(e) => { if (e.target === e.currentTarget) close(); }} onkeydown={keys}>
  <div class="sheet" role="dialog" aria-modal="true" aria-label={t("notes.new")} bind:this={dialog}>
    <div class="topRow">
      <label class="place">
        <span class="sr">{t("notes.place")}</span>
        <select bind:value={place} disabled={!!path} aria-label={t("notes.place")}>
          {#each places as p}<option value={p.value}>{p.label}</option>{/each}
        </select>
      </label>
      <span class="state small muted" class:warn={failed} aria-live="polite">{status}</span>
      <span class="grow"></span>
      <button class="btn small" onclick={close}>{t("notes.done")}</button>
    </div>
    <input class="title" type="text" placeholder={t("notes.titleOptional")} maxlength="120" bind:value={title} bind:this={titleBox}
      onkeydown={titleKeys} aria-label={t("notes.newTitle")} />
    <div class="body">
      {#await loadEditor()}
        <p class="muted small">{t("loading")}</p>
      {:then Editor}
        <Editor value={body} onChange={(v: string) => (body = v)} onSave={save} focus={true} placeholder={t("notes.writeHere")} compact={true} onSubmit={close} />
      {/await}
    </div>
    <p class="hint small muted">{t("notes.quickHint")}</p>
  </div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; z-index: 60; background: rgba(8, 6, 20, 0.45); display: grid; grid-template-columns: minmax(0, 1fr); place-items: start center;
    padding: clamp(0.5rem, 8vh, 6rem) 1rem 1rem; overflow-y: auto; }
  .sheet { width: min(680px, 100%); background: var(--c-bgAlt); border: 1px solid var(--c-border); border-radius: 16px;
    box-shadow: 0 24px 60px var(--c-shadow); padding: 0.8rem 1rem 0.6rem; display: flex; flex-direction: column; gap: 0.4rem;
    max-height: calc(100dvh - 2rem); min-height: min(22rem, calc(100dvh - 2rem)); }
  .topRow, .title, .hint { flex-shrink: 0; }
  .sheet, .body, .topRow { min-width: 0; }  /* the editor's toolbar scrolls inside; it never widens the popup */
  .topRow { display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; }
  .place select { width: auto; max-width: 14rem; padding: 0.3rem 0.6rem; border-radius: 999px; font-size: 0.85rem; background: var(--c-bg); }
  .state.warn { color: var(--c-danger); }
  .title { border: none !important; box-shadow: none !important; background: transparent !important; font-size: 1.25rem; font-weight: 600;
    padding: 0.3rem 0.1rem !important; }
  .body { flex: 1; min-height: 10rem; overflow: auto; display: flex; flex-direction: column; }
  .hint { margin: 0; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  @media (max-width: 640px) {
    .backdrop { padding: 0; place-items: stretch; }
    .sheet { width: 100%; max-height: none; min-height: 100dvh; border-radius: 0; border: none;
      padding: calc(0.6rem + env(safe-area-inset-top)) 0.8rem calc(0.6rem + env(safe-area-inset-bottom)); }
    .hint { display: none; }
  }
</style>
