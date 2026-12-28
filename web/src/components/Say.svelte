<script lang="ts">
  // Two small buttons beside a text: read it aloud, hand it to another app (without the phone's Share menu: copied).
  import { aloud, canSpeak, hush, read } from "../lib/aloud.svelte";
  import { t } from "../lib/i18n";
  import { show } from "../lib/toast.svelte";
  import { outside } from "../lib/words";
  let { id, title = "", text }: { id: string; title?: string; text: () => string } = $props();
  let reads = $derived(aloud.key === id);
  const menu = typeof navigator.share === "function";
  async function share() {
    const said = outside(text());
    if (!said) return show(t("aloud.nothing"));
    if (menu) try { return await navigator.share({ ...(title ? { title } : {}), text: said }); } catch (e) { if ((e as Error).name === "AbortError") return; }
    try { await navigator.clipboard.writeText(said); show(t("share.copied"), "ok"); } catch { show(t("share.failed"), "error"); }
  }
</script>

<span class="say">
  {#if canSpeak}<button class="iconBtn" class:reads aria-pressed={reads} title={t(reads ? "aloud.stop" : "aloud.read")} aria-label={t(reads ? "aloud.stop" : "aloud.read")} onclick={() => (reads ? hush() : read(id, title, text()))}>
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d={reads ? "M6 6h12v12H6z" : "M4 9.5v5h3.5L12 18V6L7.5 9.5zM15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11"} stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>{/if}
  <button class="iconBtn" title={t(menu ? "share.out" : "share.copy")} aria-label={t(menu ? "share.out" : "share.copy")} onclick={share}>
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d={menu ? "M12 15V4M8 7.5L12 4l4 3.5M6 11v9h12v-9" : "M9 9h11v11H9zM5 15H4V4h11v1"} stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
</span>

<style>
  .say { display: inline-flex; gap: 0.1rem; flex-shrink: 0; color: var(--c-textMuted); }
  .say .iconBtn { color: inherit; } .say .reads { color: var(--c-primaryText); }
</style>
