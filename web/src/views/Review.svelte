<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { t } from "../lib/i18n";
  const p = panel("review");
</script>

<Head title={t("panel.review")} onRefresh={p.reload} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  {@const d = p.data}
  <section class="card"><h2>{t("review.inbox")} <span class="muted">({d.inbox.length})</span></h2>
    {#if d.inbox.length}<ul class="list">{#each d.inbox as i}
      <li class="row wrap"><span class="grow"><strong>{i.title}</strong><br /><NoteLink path={i.path} /></span>
        {#if i.captured}<span class="tag">{t("review.captured")} {i.captured}</span>{/if}</li>
    {/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
  </section>
  <section class="card"><h2>{t("review.threads")} <span class="muted">({d.threads.length})</span></h2>
    {#if d.threads.length}<ul class="list">{#each d.threads as th}
      <li><div class="row wrap"><strong class="grow">{th.topic}</strong>
        {#if th.status}<span class="tag" class:warn={th.stale}>{th.status}{th.stale ? " · " + t("review.stale.tag") : ""}</span>{/if}</div>
        {#if th.next}<div class="muted small">{t("review.next")}: {th.next}</div>{/if}</li>
    {/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
  </section>
  <section class="card"><h2>{t("review.due")} <span class="muted">({d.due.length})</span></h2>
    {#if d.due.length}<ul class="list">{#each d.due as n}
      <li class="row wrap"><span class="grow"><strong>{n.title}</strong><br /><NoteLink path={n.path} /></span>
        <span class="tag" class:warn={n.late}>{n.reviewAt}{n.late ? " · " + t("review.late", { n: n.late }) : ""}</span></li>
    {/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
  </section>
  <section class="card"><h2>{t("review.stale")} <span class="muted">({d.stale.length})</span></h2>
    {#if d.stale.length}<ul class="list">{#each d.stale as s}
      <li class="row wrap"><span class="grow"><strong>{s.title}</strong><br /><NoteLink path={s.path} /></span>
        <span class="tag warn">{t("review.unchanged", { n: s.days })}</span></li>
    {/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
  </section>
{:else}<p class="muted">{t("loading")}</p>{/if}
