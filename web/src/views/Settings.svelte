<script lang="ts">
  import Head from "../components/Head.svelte";
  import { api } from "../lib/api";
  import { panel } from "../lib/load.svelte";
  import { nav } from "../lib/nav.svelte";
  import { settings, setTheme, setLang } from "../lib/settings.svelte";
  import { show } from "../lib/toast.svelte";
  import { t, errorText } from "../lib/i18n";
  const p = panel("settings", undefined, false);
  let title = $state("");
  let saving = $state(false);
  $effect(() => { if (p.data) title = p.data.titleSet ? p.data.title : ""; });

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
             aria-label={t("settings.title")} disabled={nav.status?.readOnly} />
      <button class="btn" type="submit" disabled={saving || nav.status?.readOnly}>{t("settings.save")}</button>
    </form>
    <p class="muted small">{t("settings.titleHelp", { d: p.data.defaultTitle })}{#if !p.data.titleSet} · {t("settings.notSet")}{/if}</p>
  </section>
  <section class="card">
    <h2>{t("settings.device")}</h2>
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
  </section>
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  form { gap: 0.6rem; margin: 0.4rem 0 0.5rem; }
  form .grow { min-width: min(12rem, 100%); flex-basis: 12rem; }
  input { min-width: 12rem; }
  .row { gap: 0.5rem; align-items: center; margin-top: 0.6rem; }
  .lbl { min-width: 5.5rem; }
</style>
