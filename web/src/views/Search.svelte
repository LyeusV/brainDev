<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { nav } from "../lib/nav.svelte";
  import { view } from "../lib/view";
  import { t, errorText } from "../lib/i18n";
  import { recall, remember } from "../lib/settings.svelte";
  let q = $state(recall("search") ?? "");
  let result = $state<any>(null);
  let error = $state("");
  let input: HTMLInputElement;

  $effect(() => {
    const query = q.trim();
    remember("search", query);
    void nav.offline;  // the connection came or went: ask again
    if (query.length < 2) { result = null; error = ""; return; }
    const id = setTimeout(async () => {
      try {
        const r = await view("search", { q: query });
        if (r.q === q.trim()) { result = r; error = ""; }
      } catch (e) { error = errorText(e); }
    }, 250);
    return () => clearTimeout(id);
  });
  $effect(() => { input?.focus(); });
</script>

<Head title={t("panel.search")} />
<div class="card"><input bind:this={input} type="search" placeholder={t("search.placeholder")} aria-label={t("search.placeholder")} bind:value={q} /></div>
{#if error}<p class="muted">{error}</p>{/if}
{#if result}
  <section class="card">
    <h2>{t("search.results", { n: result.results.length })}</h2>
    {#if result.results.length}
      <ul class="list">{#each result.results as r}<li><NoteLink path={r.path} /><div class="small">{r.snippet}</div></li>{/each}</ul>
    {:else}<p class="muted">{t("search.none")}</p>{/if}
    {#if result.more}<p class="muted small">{t("search.more")}</p>{/if}
  </section>
{/if}
