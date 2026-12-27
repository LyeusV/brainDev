<script lang="ts">
  // A picture alone over the page; a tap, Esc or Back closes it. Two fingers enlarge it as they do any page.
  import { picture, enlarge } from "../lib/picture.svelte";
  import { backCloses } from "../lib/nav.svelte";
  import { t } from "../lib/i18n";
  const close = () => enlarge("");
  backCloses(() => !!picture.src, close);
  function key(e: KeyboardEvent) {  // before the page's own keys: Esc closes only the picture
    if (!picture.src) return;
    e.stopPropagation();
    if (e.key === "Escape" || e.key === "Enter" || e.key === " ") { e.preventDefault(); close(); }
  }
</script>

<svelte:window onkeydowncapture={key} />
{#if picture.src}
  <button class="large" onclick={close} aria-label={t("close")}><img src={picture.src} alt={picture.alt} /></button>
{/if}

<style>
  .large { position: fixed; inset: 0; z-index: 90; display: grid; place-items: center; width: 100%; padding: 0; border: none; cursor: zoom-out;
    background: rgba(0, 0, 0, 0.92); }
  .large img { max-width: 100vw; max-height: 100dvh; object-fit: contain; }
</style>
