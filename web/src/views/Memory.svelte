<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { t, fmt } from "../lib/i18n";
  const p = panel("memory");
  const pct = (v: number, max: number) => Math.min(100, Math.round((100 * v) / Math.max(1, max)));
</script>

<Head title={t("panel.memory")} onRefresh={p.reload} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  {#each p.data.files as f}
    <section class="card">
      <div class="row wrap"><h2 class="grow">{f.title}</h2>
        {#if f.exists}<span class="tag">{t("chars", { n: fmt(f.chars) })}</span>{:else}<span class="tag warn">{t("memory.missing")}</span>{/if}
        {#if f.limit}<span class="tag" class:error={f.chars > f.limit}>{t("memory.limit", { n: fmt(f.limit) })}</span>{/if}
        {#if f.exists}<span class="tag" class:warn={f.trimmed} class:ok={!f.trimmed && f.inContext}>{f.trimmed ? t("memory.trimmed") : f.inContext ? t("memory.full") : t("memory.notLoaded")}</span>{/if}
      </div>
      {#if f.limit}<div class="bar" class:over={f.chars > f.limit}><span style:width={pct(f.chars, f.limit) + "%"}></span></div>{/if}
      {#if f.exists}<p class="small"><NoteLink path={f.path} /></p>
        <details><summary class="small">{t("open")}</summary><pre class="note">{f.text}</pre></details>{/if}
    </section>
  {/each}
{:else}<p class="muted">{t("loading")}</p>{/if}
