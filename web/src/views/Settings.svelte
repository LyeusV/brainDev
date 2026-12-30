<script lang="ts">
  import Head from "../components/Head.svelte";
  import { api } from "../lib/api";
  import { panel } from "../lib/load.svelte";
  import { nav } from "../lib/nav.svelte";
  import { effectiveTheme, settings, setColors, setFloats, setTheme, setLang } from "../lib/settings.svelte";
  import { show } from "../lib/toast.svelte";
  import { t, errorText, fmt, when } from "../lib/i18n";
  import { themes, type Theme } from "../lib/colors";
  import * as offline from "../lib/offline";
  import { asked } from "../lib/asked";
  import { flush, pending } from "../lib/queue";
  import { resend } from "../lib/resend";
  import { allKept } from "../lib/drafts";
  import { FEATURES } from "../lib/features";
  import Parts from "../components/Parts.svelte";
  const p = panel("settings", undefined, false);
  let title = $state("");
  let saving = $state(false);
  $effect(() => { if (p.data) title = p.data.titleSet ? p.data.title : ""; });

  // reading without a connection (lib/offline.ts): only on a server; this device's own choice
  let keeps = $state(offline.wanted()), busy = $state(false), there = $state<offline.Info>(null);
  const look = async () => { keeps = offline.wanted(); there = await offline.info(); };
  const size = (n: number) => (n < 1048576 ? `${fmt(Math.max(1, Math.round(n / 1024)))} KB` : `${fmt(Math.round(n / 104857.6) / 10)} MB`);
  look();
  async function keepHere(on: boolean) {
    busy = true;
    try {
      if (on) await offline.switchOn(asked);
      else {
        const left = () => pending().length + allKept("notes:").length + allKept("files:").length;
        if (left() && !nav.offline) { await flush(); await resend(); }
        if (left() && !confirm(t("settings.offlineWaits", { n: left() }))) return;  // they stay in the line; the user chose to keep all as it is
        nav.kept = 0; await offline.switchOff(); show(t("settings.offlineDeleted"), "ok"); }
    } catch (err) { show(errorText(err), "error"); }
    finally { busy = false; }
    await look();
  }

  async function save(e: Event) {
    e.preventDefault();
    saving = true;
    try {
      p.data = await api.act("settings", "title", { title });
      if (nav.status) nav.status.title = p.data.title;
      show(t("settings.saved"), "ok");
    } catch (err) {
      show(errorText(err), "error");
    } finally {
      saving = false;
    }
  }
</script>

<Head title={t("panel.settings")} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  <section class="card">
    <h2>{t("settings.title")}</h2>
    <form class="row wrap" onsubmit={save}>
      <input type="text" class="grow" bind:value={title} maxlength={p.data.maxTitle} placeholder={p.data.defaultTitle}
             aria-label={t("settings.title")} disabled={nav.status?.readOnly || nav.offline} />
      <button class="btn" type="submit" disabled={saving || nav.status?.readOnly || nav.offline}>{t("settings.save")}</button>
    </form>
    <p class="muted small">{t("settings.titleHelp", { d: p.data.defaultTitle })}{#if !p.data.titleSet} · {t("settings.notSet")}{/if}</p>
  </section>
{:else}<p class="muted">{t("loading")}</p>{/if}
<section class="card">
  <h2>{t("settings.device")}</h2>
  <div class="colors" role="radiogroup" aria-label={t("settings.colors")}>
    {#each Object.keys(themes) as Theme[] as name (name)}{@const c = themes[name][(settings.theme, effectiveTheme())]}
      <button role="radio" aria-checked={settings.colors === name} class:on={settings.colors === name} onclick={() => setColors(name)}>
        <span class="show" style="background: {c.bg}; border-color: {c.border}" aria-hidden="true"><i style="background: {c.primary}"></i><i style="background: {c.text}"></i><i style="background: {c.surface}"></i></span>{t("settings.colors." + name)}</button>
    {/each}
  </div>
  <div class="row wrap">
    <span class="lbl">{t("settings.theme")}</span>
    {#each ["system", "light", "dark"] as choice}
      <button class="btn small" class:ghost={settings.theme !== choice} onclick={() => setTheme(choice as any)}>{t("settings." + choice)}</button>
    {/each}
  </div>
  <div class="row wrap">
    <span class="lbl">{t("settings.lang")}</span>
    <button class="btn small" class:ghost={settings.lang !== "tr"} onclick={() => setLang("tr")}>Türkçe</button>
    <button class="btn small" class:ghost={settings.lang !== "en"} onclick={() => setLang("en")}>English</button>
  </div>
  <div class="row wrap phoneOnly">
    <span class="lbl">{t("settings.floats")}</span>
    <button class="btn small" class:ghost={!settings.floats} onclick={() => setFloats(true)}>{t("settings.offlineOn")}</button>
    <button class="btn small" class:ghost={settings.floats} onclick={() => setFloats(false)}>{t("settings.offlineOff")}</button>
  </div>
  <p class="muted small phoneOnly">{t("settings.floatsHelp")}</p>
  {#if nav.status?.mode === "server" && offline.possible()}
    <div class="row wrap">
      <span class="lbl">{t("settings.offline")}</span>
      <button class="btn small" class:ghost={!keeps} disabled={busy} onclick={() => !keeps && keepHere(true)}>{t("settings.offlineOn")}</button>
      <button class="btn small" class:ghost={keeps} disabled={busy} onclick={() => keeps && keepHere(false)}>{t("settings.offlineOff")}</button>
    </div>
    <p class="muted small">{t("settings.offlineHelp")}</p>
    {#if there}
      <div class="row wrap"><span class="muted small">{t("settings.offlineLast", { d: when(there.at / 1000), n: size(there.size), f: fmt(there.files) })}{#if there.missing}{" · " + t("settings.offlineMissing", { n: fmt(there.missing) })}{/if}</span>
        <button class="btn ghost small" disabled={busy} onclick={() => keepHere(false)}>{t("settings.offlineDelete")}</button></div>
    {/if}
  {/if}
</section>
{#if !nav.offline}{#each FEATURES.filter((f) => f.settings && nav.status?.panels.includes(f.panel)) as f (f.panel)}{@const Part = f.settings!}<Part />{/each}{/if}

{#if p.data?.parts}<Parts parts={p.data.parts} />{/if}

<style>
  form { gap: 0.6rem; margin: 0.4rem 0 0.5rem; }
  form .grow { min-width: min(12rem, 100%); flex-basis: 12rem; }
  input { min-width: 12rem; }
  .row { gap: 0.5rem; align-items: center; margin-top: 0.6rem; }
  .lbl { min-width: 5.5rem; }
  @media (min-width: 861px) { .phoneOnly { display: none; } }
  .colors { display: grid; grid-template-columns: repeat(auto-fill, minmax(8.2rem, 1fr)); gap: 0.5rem; margin-top: 0.6rem; }
  .colors button { display: grid; gap: 0.35rem; justify-items: stretch; text-align: left; background: none; border: 1px solid var(--c-divider); border-radius: var(--cornerL); padding: 0.45rem 0.55rem; cursor: pointer; font-size: 0.86rem; }
  .colors .on { border-color: var(--c-primary); box-shadow: 0 0 0 1px var(--c-primary); }
  .show { display: flex; gap: 0.3rem; padding: 0.5rem; border: 1px solid; border-radius: var(--cornerS); } .show i { flex: 1; height: 0.8rem; border-radius: 4px; }
</style>
