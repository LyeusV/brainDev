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
  <section class="card"><h2>{t("sessions.live")} <span class="muted">({p.data.live.length})</span></h2>
    {#if p.data.live.length}<ul class="list">{#each p.data.live as c}
      <li><details><summary><span class="row wrap inline"><strong>{c.date} {c.time}</strong>{#if c.agent}<span class="tag">{c.agent}</span>{/if}<span>{c.topic}</span></span></summary>
        <pre class="note">{c.text}</pre><NoteLink path={c.path} /></details></li>
    {/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
  </section>
  <section class="card"><h2>{t("sessions.diary", { n: p.data.days })} <span class="muted">({p.data.diary.length})</span></h2>
    {#if p.data.diary.length}<ul class="list">{#each p.data.diary as e}
      <li><details><summary><strong>{e.date}</strong> · {e.heading}</summary><pre class="note">{e.text}</pre><NoteLink path={e.path} /></details></li>
    {/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
  </section>
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  summary { color: var(--c-text); }
  .inline { display: inline-flex; }
</style>
