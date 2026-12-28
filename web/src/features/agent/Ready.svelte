<script lang="ts">
  // Ready messages: a touch sends one. A long one, or one beside a text that is there already, goes into the text box first: what is sent was seen.
  import { api } from "../../lib/api";
  import { errorText, t } from "../../lib/i18n";
  import { nav } from "../../lib/nav.svelte";
  import { show } from "../../lib/toast.svelte";
  import { live } from "./live.svelte";
  let { text, use }: { text: string; use: (text: string) => void } = $props();
  let busy = $state(false), typed = $state("");
  const ideas = $derived([t("agent.ready.idea1"), t("agent.ready.idea2"), t("agent.ready.idea3")].filter((x) => !live.ready.includes(x)));
  async function change(body: { add?: string; remove?: string }) {
    if (busy) return;
    busy = true;
    try { live.ready = (await api.act("agent", "ready", body)).ready; if (body.add === typed) typed = ""; } catch (e) { show(errorText(e), "error"); } finally { busy = false; }
  }
  const cross = "M6 6l12 12M18 6L6 18", plus = "M12 5v14M5 12h14";
</script>

{#snippet icon(d: string)}<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path {d} stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>{/snippet}
<h2>{t("agent.ready")}</h2>
<ul>
  {#each live.ready as x (x)}<li><button class="one" onclick={() => use(x)}><span>{x}</span></button><button class="iconBtn" disabled={busy || nav.offline} aria-label={t("agent.ready.remove", { text: x.slice(0, 60) })} onclick={() => change({ remove: x })}>{@render icon(cross)}</button></li>{/each}
</ul>
{#if text.trim() && !live.ready.includes(text.trim())}<button class="btn small ghost" disabled={busy || nav.offline} onclick={() => change({ add: text })}>{t("agent.ready.keep")}</button>{/if}
<form onsubmit={(e) => { e.preventDefault(); if (typed.trim()) change({ add: typed }); }}>
  <input type="text" maxlength="4000" bind:value={typed} placeholder={t("agent.ready.add")} aria-label={t("agent.ready.add")} /><button class="btn small" type="submit" disabled={busy || !typed.trim() || nav.offline}>{t("agent.ready.save")}</button></form>
{#if live.ready.length < 3}<div class="ideas"><span class="muted small">{t("agent.ready.ideas")}</span>{#each ideas as x}<button class="btn small ghost" disabled={busy || nav.offline} onclick={() => change({ add: x })}>+ {x}</button>{/each}</div>{/if}

<style>
  h2 { font-size: 0.95rem; margin: 0; } h2, ul, form, .ideas { grid-column: 1 / -1; }
  ul { list-style: none; margin: 0; padding: 0; } li { display: flex; align-items: center; border-bottom: 1px solid var(--c-divider); }
  .one { flex: 1; min-width: 0; text-align: left; background: none; border: none; padding: 0.7rem 0.2rem; cursor: pointer; }
  .one span { overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; line-clamp: 3; overflow: hidden; }
  .one:hover { color: var(--c-primaryText); }
  form { display: flex; gap: 0.5rem; } form input { flex: 1; min-width: 0; }
  .ideas { display: flex; flex-wrap: wrap; gap: 0.4rem; align-items: center; }
</style>
