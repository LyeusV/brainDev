<script lang="ts">
  import Head from "../components/Head.svelte";
  import { panel } from "../lib/load.svelte";
  import { t } from "../lib/i18n";
  import { go } from "../lib/nav.svelte";
  const p = panel("overview");
  let open = $derived(p.data ? p.data.today.items.filter((i: any) => !i.done).length : 0);
</script>

<Head title={t("panel.overview")} onRefresh={p.reload} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  {@const d = p.data}
  <div class="grid">
    <div class="card strong">
      <div class="label">{t("overview.brain")}</div>
      <div class="big">{d.brain}</div>
      <div class="muted small">{t("overview.version")} {d.version}</div>
    </div>
    <button class="card tile" onclick={() => go("review")}>
      <div class="label">{t("overview.inbox")}</div>
      <div class="big">{d.inbox}</div>
      <div class="muted small">{t("overview.inboxCount", { n: d.inbox })}</div>
    </button>
    <button class="card tile" onclick={() => go("plans")}>
      <div class="label">{t("panel.plans")}</div>
      <div class="big">{open}</div>
      <div class="muted small">{t("tasks.open", { n: open })}</div>
    </button>
  </div>
  <section class="card">
    <h2>{t("overview.health")}</h2>
    <div class="big health" class:fine={!d.doctor.needYou}>{d.doctor.needYou ? t("overview.needYou", { n: d.doctor.needYou }) : t("overview.allFine")}</div>
    {#if d.doctor.items.length}
      <ul class="list">
        {#each d.doctor.items as i}
          <li class="row top"><span class="tag {i.level === 'error' ? 'error' : i.level === 'warn' || i.level === 'fixable' ? 'warn' : ''}">{i.level}</span><span class="grow small">{i.message}</span></li>
        {/each}
      </ul>
    {/if}
    {#if d.doctor.more}<p class="muted small">{t("more", { n: d.doctor.more })} · {t("overview.doctorHint")}</p>{/if}
  </section>
  <div class="two">
    <section class="card">
      <h2>{t("overview.today")} <span class="muted small">{d.today.path.slice(6, -3)}</span></h2>
      {#if d.today.items.length}
        <ul class="list">
          {#each d.today.items as i}<li class:done={i.done}>{i.done ? "✓" : "○"} {i.text}</li>{/each}
        </ul>
      {:else}<p class="muted">{t("tasks.none")}</p>{/if}
    </section>
    <section class="card">
      <h2>{t("overview.cards")}</h2>
      {#if d.cards.length}
        <ul class="list">
          {#each d.cards as c}
            <li>
              <div class="row"><strong>{c.date} {c.time}</strong>{#if c.agent}<span class="tag">{c.agent}</span>{/if}<span class="grow">{c.topic}</span></div>
              <div class="muted small">{c.text.split("\n").filter(Boolean).slice(0, 3).join(" · ")}</div>
            </li>
          {/each}
        </ul>
      {:else}<p class="muted">{t("empty")}</p>{/if}
    </section>
  </div>
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  .tile { text-align: left; cursor: pointer; font: inherit; color: inherit; transition: border-color 0.15s, transform 0.1s; }
  .tile:hover { border-color: var(--c-primary); transform: translateY(-1px); }
  .health { font-size: 1.2rem; margin-bottom: 0.4rem; color: var(--c-warning); }
  .health.fine { color: var(--c-primary); }
  .two { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); gap: 1rem; }
  .two .card { margin: 0; }
</style>
