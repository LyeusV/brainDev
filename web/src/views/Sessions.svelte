<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { t } from "../lib/i18n";
  const p = panel("sessions");
</script>

<Head title={t("panel.sessions")} onRefresh={p.reload} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  {#each [[t("sessions.live"), p.data.live], [t("sessions.diary", { n: p.data.days }), p.data.diary]] as [title, cards]}
    <section class="card"><h2>{title} <span class="muted">({cards.length})</span></h2>
      {#if cards.length}<ul class="list">{#each cards as c}
        <li><details><summary><span class="row wrap inline"><strong>{c.date} {c.time}</strong>{#if c.agent}<span class="tag">{c.agent}</span>{/if}<span>{c.topic}</span></span></summary>
          <pre class="note">{c.text}</pre><NoteLink path={c.path} /></details></li>
      {/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
    </section>
  {/each}
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  summary { color: var(--c-text); }
  .inline { display: inline-flex; }
</style>
