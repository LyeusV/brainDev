<script lang="ts" module>
  export type Form = { text: string; time: string; end: string; date: string; days: number[]; cells: string[] };
</script>
<script lang="ts">
  // One row of a panel: a sheet on the right (PC) or the whole page (phone). fields: which of the form this panel has.
  import { onMount } from "svelte";
  import { t } from "../../lib/i18n";
  import { backCloses } from "../../lib/nav.svelte";

  let { start, isNew, fields, columns = [], onSave, onDelete, onClose }: { start: Form; isNew: boolean; fields: ("time" | "date" | "days")[]; columns?: string[];
    onSave: (f: Form) => Promise<boolean>; onDelete: () => boolean; onClose: () => void } = $props();
  // svelte-ignore state_referenced_locally
  let f = $state<Form>(structuredClone($state.snapshot(start) as Form)), busy = $state(false), first: HTMLElement | undefined = $state();
  let full = $derived(columns.length ? f.cells.some((c) => c.trim()) : !!f.text.trim() && (!fields.includes("date") || !!f.date));
  const names = $derived(t("pan.days.short").split(" "));
  async function save(e: Event) {
    e.preventDefault();
    if (busy || !full) return;
    busy = true;
    try { if (await onSave($state.snapshot(f) as Form)) onClose(); } finally { busy = false; }
  }
  const flip = (d: number) => { f.days = f.days.includes(d) ? f.days.filter((x) => x !== d) : [...f.days, d].sort(); };
  // svelte-ignore state_referenced_locally
  const was = JSON.stringify(f);
  function leave(): boolean {
    if (!busy && JSON.stringify(f) !== was && !confirm(t("taskSheet.discard"))) return false;
    onClose();
    return true;
  }
  backCloses(() => true, leave);
  onMount(() => { document.body.classList.add("modalOpen"); first?.focus(); return () => document.body.classList.remove("modalOpen"); });
</script>

<svelte:window onkeydown={(e) => { if (e.key === "Escape") { e.preventDefault(); leave(); } }} />
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="backdrop" onpointerdown={(e) => { if (e.target === e.currentTarget) leave(); }}>
  <div class="sheet" role="dialog" aria-modal="true" aria-label={t(isNew ? "pan.add" : "pan.edit")}><form onsubmit={save}>
    <header class="row">
      <button type="button" class="iconBtn" onclick={leave} aria-label={t("close")}><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>
      <strong class="grow">{t(isNew ? "pan.add" : "pan.edit")}</strong>
      <button class="btn" type="submit" disabled={busy || !full}>{t("save")}</button>
    </header>
    {#if columns.length}
      {#each columns as c, n}<label><span>{c || n + 1}</span>{#if n}<input type="text" bind:value={f.cells[n]} maxlength="300" />{:else}<input type="text" bind:this={first} bind:value={f.cells[n]} maxlength="300" />{/if}</label>{/each}
    {:else}
      <label><span>{t("pan.text")}</span><input type="text" bind:this={first} bind:value={f.text} maxlength="500" enterkeyhint="done" /></label>
      {#if fields.includes("date")}<label><span>{t("pan.date")}</span><input type="date" bind:value={f.date} required /></label>{/if}
      {#if fields.includes("time")}<div class="row two"><label class="grow"><span>{t("pan.from")}</span><input type="time" bind:value={f.time} /></label>
        <label class="grow"><span>{t("pan.to")}</span><input type="time" bind:value={f.end} disabled={!f.time} /></label></div>{/if}
    {/if}
    {#if fields.includes("days")}<div class="field"><span>{t("pan.days")}</span><div class="row wrap">
      <button type="button" class="pick" class:on={!f.days.length || f.days.length === 7} onclick={() => (f.days = [])}>{t("pan.everyDay")}</button>
      {#each names as d, n}<button type="button" class="pick" class:on={f.days.includes(n) && f.days.length < 7} aria-pressed={f.days.includes(n)} onclick={() => flip(n)}>{d}</button>{/each}</div></div>{/if}
    {#if !isNew}<button type="button" class="btn danger small" onclick={() => { if (onDelete()) onClose(); }}>{t("pan.deleteRow")}</button>{/if}
  </form></div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; z-index: 60; background: color-mix(in srgb, #000 45%, transparent); display: flex; justify-content: flex-end; }
  .sheet { width: min(30rem, 100%); height: 100%; overflow-y: auto; overscroll-behavior: contain; background: var(--c-bg); padding: 1rem 1.1rem calc(1rem + env(safe-area-inset-bottom)); }
  form { display: flex; flex-direction: column; gap: 1rem; }
  label, .field { display: grid; gap: 0.3rem; }
  label > span, .field > span { font-size: 0.85rem; color: var(--c-textMuted); }
  input[type="date"], input[type="time"] { width: 100%; padding: 0.6rem 0.8rem; border-radius: var(--corner); border: 1px solid var(--c-border); background: var(--c-bg); }
  .two { align-items: flex-end; }
  .danger { align-self: flex-start; margin-top: 0.5rem; }
  .pick { padding: 0.4rem 0.8rem; }
</style>
