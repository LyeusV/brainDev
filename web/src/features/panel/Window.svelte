<script lang="ts">
  // A free window: the page an agent wrote, in a frame that can reach nothing (runtime/panel/window.py). It gets the notes the user allowed by a
  // message, and tells only its height back.
  import { lang, t } from "../../lib/i18n";
  import { effectiveTheme, settings } from "../../lib/settings.svelte";

  let { path, version, notes, today }: { path: string; version: string; notes: Record<string, string | null>; today: string } = $props();
  let frame: HTMLIFrameElement | undefined = $state(), height = $state(240), ready = $state(false), late = $state(false);
  const shown = $derived(path + version);  // not the props themselves: they are new objects at every look, and the frame stays
  $effect(() => { shown; ready = false; late = false; const timer = setTimeout(() => { late = !ready; }, 9000); return () => clearTimeout(timer); });

  function tell() {
    const style = getComputedStyle(document.documentElement), colors: Record<string, string> = {};
    for (const k of ["bg", "bgAlt", "text", "textMuted", "primary", "primaryText", "primarySoft", "onPrimary", "accent", "divider", "border", "danger", "warning"]) colors[`--c-${k}`] = style.getPropertyValue(`--c-${k}`).trim();
    frame?.contentWindow?.postMessage({ brain: { notes: $state.snapshot(notes), today, lang: lang(), dark: effectiveTheme() === "dark" }, colors }, "*");
  }
  function heard(e: MessageEvent) {
    if (e.source !== frame?.contentWindow) return;
    if (e.data === "ready") { ready = true; late = false; tell(); }
    else if (typeof e.data?.height === "number" && e.data.height > 0) height = Math.min(Math.max(e.data.height, 60), 6000);
  }
  $effect(() => { settings.theme; settings.lang; notes; today; if (ready) tell(); });
</script>

<svelte:window onmessage={heard} />
{#if late}<p class="muted">{t("pan.noFrame")}</p>{/if}
{#key shown}<iframe bind:this={frame} title={path} src={"/api/panel/window?" + new URLSearchParams({ path, v: version })} style:height="{height}px" style:color-scheme={effectiveTheme()} class:late referrerpolicy="no-referrer"></iframe>{/key}

<style>
  iframe { display: block; width: 100%; border: none; }  /* its color-scheme is the page's: else the browser paints it */
  .late { display: none; }
</style>
