<script lang="ts">
  // A file the agent put into the chat (runtime/agent/give.py): to save; a picture and a PDF also open. The server keeps it FILE_DAYS.
  import { t } from "../../lib/i18n";
  import { errorText } from "../../lib/i18n";
  import { show } from "../../lib/toast.svelte";
  import { FILE_DAYS, opens, sizeOf, type Item } from "./chat";
  let { x }: { x: Item } = $props();
  let gone = $state(false), kind = $derived(opens(x.name ?? ""));
  let over = $derived(gone || !!x.error || Date.now() / 1000 - x.at > FILE_DAYS * 86400);
  const at = (more = {}) => "/api/agent/file?" + new URLSearchParams({ sha: x.sha ?? "", ...more });
  /** First whether it is still there: a link to nothing would leave the page. */
  async function there(e: MouseEvent) {
    const a = e.currentTarget as HTMLAnchorElement;
    if (a.dataset.there) { delete a.dataset.there; return; }
    e.preventDefault();
    try {
      const r = await fetch(a.href, { method: "HEAD", credentials: "same-origin" });
      if (r.ok) { a.dataset.there = "1"; a.click(); } else if (r.status === 404) gone = true; else show(t("error.offline"), "error");
    } catch (e) { show(errorText(e), "error"); }
  }
</script>

<div class="given" class:over>
  {#if kind === "picture" && !over}<img data-large src={at()} alt={x.name} onerror={() => (kind === "picture" && navigator.onLine ? (gone = true) : 0)} />
  {:else}<svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true"><path d="M6 3h8l4 4v14H6zM14 3v4h4" stroke="currentColor" stroke-width="1.6" fill="none" stroke-linejoin="round"/></svg>{/if}
  <div class="what"><b>{x.name}</b><span class="muted small">{over ? t(x.error ? "agent.give.failed" : "agent.give.gone", { n: FILE_DAYS }) : sizeOf(x.size ?? 0)}</span></div>
  {#if !over}<div class="do">
    {#if kind === "pdf"}<a class="btn small ghost" href={at()} target="_blank" rel="noopener">{t("agent.give.open")}</a>{/if}
    <a class="btn small" href={at({ save: x.name ?? "file" })} download={x.name} onclick={there}>{t("agent.give.save")}</a></div>{/if}
</div>

<style>
  .given { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem 0.7rem; width: fit-content; max-width: 100%; margin: 0.6rem 0; border: 1px solid var(--c-divider); border-radius: var(--cornerL); background: var(--c-bgAlt); padding: 0.5rem 0.7rem; }
  svg { color: var(--c-textMuted); flex-shrink: 0; }
  img { max-width: 100%; max-height: 14rem; border-radius: var(--cornerS); cursor: zoom-in; }
  .what { display: flex; flex-direction: column; flex: 1 1 8rem; min-width: 0; } .what b { font-weight: 600; font-size: 0.9rem; overflow-wrap: anywhere; }
  .over b { color: var(--c-textMuted); }
  .do { display: flex; gap: 0.4rem; margin-left: auto; }
</style>
