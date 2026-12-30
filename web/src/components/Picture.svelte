<script lang="ts">
  // A picture alone over the page, in a frame, so a dark one is seen on the dark ground too. The cross, a tap beside it, Esc or Back
  // closes it. Two fingers enlarge it as they do any page.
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
  <div class="large" role="dialog" aria-modal="true" aria-label={picture.alt}>
    <button class="around" tabindex="-1" aria-label={t("close")} onclick={close}></button>
    <img src={picture.src} alt={picture.alt} />
    <button class="cross" aria-label={t("close")} title={t("close")} onclick={close}><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg></button>
  </div>
{/if}

<style>
  .large { --edge: clamp(0.6rem, 3vw, 2rem); position: fixed; inset: 0; z-index: 90; display: grid; place-items: center; background: rgba(0, 0, 0, 0.88);
    padding: calc(3.6rem + env(safe-area-inset-top, 0px)) var(--edge) calc(var(--edge) + env(safe-area-inset-bottom, 0px)); }
  .around { position: absolute; inset: 0; border: none; background: none; cursor: zoom-out; }
  .large img { position: relative; max-width: 100%; max-height: calc(100dvh - 3.6rem - var(--edge) - env(safe-area-inset-top, 0px) - env(safe-area-inset-bottom, 0px)); object-fit: contain;
    background: #77738c; border-radius: var(--cornerS); box-shadow: 0 0 0 1px #000, 0 0 0 4px #8a86a0, 0 12px 48px rgba(0, 0, 0, 0.6); }  /* a line and a ground (see-through pictures) in the middle of light and dark: seen beside both */
  .cross { position: absolute; top: calc(0.5rem + env(safe-area-inset-top, 0px)); right: calc(0.6rem + env(safe-area-inset-right, 0px)); width: 44px; height: 44px; display: grid; place-items: center; padding: 0;
    border-radius: var(--cornerL); border: 1px solid rgba(255, 255, 255, 0.35); background: rgba(40, 38, 52, 0.9); color: #fff; cursor: pointer; }
  .cross:hover { background: rgba(80, 76, 100, 0.95); }
</style>
