<script lang="ts">
  import Head from "../components/Head.svelte";
  import { panel } from "../lib/load.svelte";
  import { t, fmt } from "../lib/i18n";
  const p = panel("files");
</script>

<Head title={t("panel.files")} onRefresh={p.reload} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  <section class="card"><h2>{t("files.folders")}</h2>
    <div class="tableWrap"><table>
      <thead><tr><th>{t("files.folder")}</th><th class="num">{t("files.notes")}</th><th class="num">{t("files.files")}</th></tr></thead>
      <tbody>{#each p.data.folders as f}
        <tr><td>{f.folder}/ {#if f.hidden}<span class="tag">{t("files.hidden")}</span>{/if}</td><td class="num">{fmt(f.notes)}</td><td class="num">{fmt(f.files)}</td></tr>
      {/each}</tbody>
    </table></div>
  </section>
  <section class="card"><h2>{t("files.broken")} <span class="muted">({p.data.brokenLinks.length})</span></h2>
    {#if p.data.brokenLinks.length}<ul class="list">{#each p.data.brokenLinks as m}<li class="small">{m}</li>{/each}</ul>
    {:else}<p class="muted">{t("files.noBroken")}</p>{/if}
  </section>
{:else}<p class="muted">{t("loading")}</p>{/if}
