<script lang="ts">
  import Head from "../components/Head.svelte";
  import { panel } from "../lib/load.svelte";
  import { t, fmt } from "../lib/i18n";
  const p = panel("usage");
  const KEYS = ["calls", "input", "cacheWrite", "cacheRead", "output", "firstInput", "brainTokens", "cost"];
  const pct = (v: number, max: number) => Math.min(100, Math.round((100 * v) / Math.max(1, max)));
</script>

<Head title={t("panel.usage")} onRefresh={p.reload} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  {@const d = p.data}
  <div class="card strong">
    <div class="label">{t("usage.sessionStart")}</div>
    <div class="big">{t("tokens", { n: fmt(d.sessionStart.tokens) })}</div>
    <div class="muted small">{t("chars", { n: fmt(d.sessionStart.chars) })} · {t("usage.estimate", { n: d.charsPerToken })}</div>
    <div class="bar" class:over={d.sessionStart.chars > d.contextBudget}><span style:width={pct(d.sessionStart.chars, d.contextBudget) + "%"}></span></div>
  </div>
  <section class="card"><h2>{t("usage.items")}</h2>
    <div class="tableWrap"><table>
      <thead><tr><th>{t("usage.loads")}</th><th>{t("usage.item")}</th><th class="num">{t("usage.chars")}</th><th class="num">{t("usage.tokens")}</th></tr></thead>
      <tbody>{#each [...d.items].sort((a, b) => b.chars - a.chars) as i}
        <tr><td>{t("loads." + i.loads)}</td><td>{i.item} {#if i.trimmed}<span class="tag warn">{t("usage.trimmed")}</span>{/if}{#if i.largest}<span class="tag">{t("usage.largest")}</span>{/if}</td>
          <td class="num">{fmt(i.chars)}</td><td class="num">{fmt(i.tokens)}</td></tr>
      {/each}</tbody>
    </table></div>
  </section>
  <section class="card"><h2>{t("usage.real", { n: d.real.days })}</h2>
    {#if d.real.sessions.length}
      <p class="muted">{t("usage.sessions", { n: d.real.sessions.length })} · {t("usage.average")}</p>
      <div class="tableWrap"><table><tbody>
        {#each KEYS.filter((k) => d.real.average?.[k] !== undefined && d.real.average?.[k] !== null) as k}
          <tr><td>{t("usage." + k)}</td><td class="num">{fmt(d.real.average[k])}</td></tr>
        {/each}
      </tbody></table></div>
    {:else}<p class="muted">{t("usage.noReal")}</p>{/if}
  </section>
{:else}<p class="muted">{t("loading")}</p>{/if}
