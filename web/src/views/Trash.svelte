<script lang="ts">
  import Head from "../components/Head.svelte";
  import { api } from "../lib/api";
  import Waiting from "../components/Waiting.svelte";
  import { panel } from "../lib/load.svelte";
  import { nav } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  import { t, errorText, fmt } from "../lib/i18n";
  const p = panel("trash");
  let readOnly = $derived(!!nav.status?.readOnly);
  let busy = $state(false);
  const PART = 1000;  // ids in one request

  function size(n: number): string {
    return n < 1024 ? `${fmt(n)} B` : n < 1048576 ? `${fmt(Math.round(n / 1024))} KB` : `${fmt(Math.round(n / 104857.6) / 10)} MB`;
  }
  function deleted(stamp: string): string {  // trash/YYYY-MM-DD-HHmm[-n]/
    const m = /^(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})/.exec(stamp);
    return m ? `${m[1]} ${m[2]}:${m[3]}` : stamp;
  }
  async function restore(item: any) {
    const out = await p.send("restore", { id: item.id }, item.item || item.path);
    if (out?.restored) show(t("trash.restored", { path: out.restored }), "ok");
  }
  // For good: only with the server there, never later from the line.
  async function deleteNow(ids: string[]): Promise<boolean> {
    try { const out = await api.act("trash", "deleteForever", { ids, confirm: true }); p.data = out; gone(out); return true; }
    catch (err) { show(errorText(err), "error"); p.reload(); return false; }
  }
  function forever(item: any) {
    if (!confirm(t("trash.confirmOne", { path: item.item || item.path }))) return;
    deleteNow([item.id]);
  }
  async function emptyAll() {  // exactly the files shown here: one that came meanwhile stays
    const ids: string[] = p.data.items.map((x: any) => x.id);
    if (!confirm(t("trash.confirmAll", { n: ids.length }))) return;
    busy = true;
    for (let i = 0; i < ids.length; i += PART) if (!(await deleteNow(ids.slice(i, i + PART)))) break;
    busy = false;
  }
  const gone = (out: any) => out.left ? show(t("trash.left", { n: out.left }), "error") : show(t("trash.deleted"), "ok");
</script>

<Head title={t("panel.trash")} onRefresh={p.reload}>
  {#if p.data?.items.length && !readOnly}<button class="btn danger small" disabled={busy || nav.offline} onclick={emptyAll}>{t("trash.emptyAll")}</button>{/if}
</Head>
<p class="muted small help">{t("trash.help")}</p>
<Waiting panels={["trash"]} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  {#if !p.data.items.length}<div class="card"><p class="muted">{t("trash.empty")}</p></div>
  {:else}
    <p class="muted small">{t("trash.count", { n: p.data.items.length, size: size(p.data.size) })}</p>
    <ul class="card list rows">
      {#each p.data.items as item (item.id)}
        <li class="row wrap">
          <div class="grow">
            <div class:path={!item.item} class="name">{item.item || item.path}</div>
            <div class="small muted">{#if item.item}{(item.path === "plans/repeats.item.md" ? t("plans.repeat") : t("trash.planItem", { day: item.day })) + " · "}{/if}{t("trash.when", { when: deleted(item.stamp) })}{#if !item.item} · {size(item.size)}{/if}</div>
          </div>
          {#if !readOnly}
            <button class="btn small" onclick={() => restore(item)}>{t("trash.restore")}</button>
            <button class="btn danger small" disabled={nav.offline} onclick={() => forever(item)}>{t("trash.forever")}</button>
          {/if}
        </li>
      {/each}
    </ul>
  {/if}
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  .help { margin-top: -0.6rem; }
  .rows { list-style: none; padding: 0.3rem 1rem; }
  .rows li { padding: 0.6rem 0; border-bottom: 1px solid var(--c-divider); gap: 0.5rem; }
  .rows li:last-child { border-bottom: none; }
  .name { font-weight: 500; overflow-wrap: anywhere; }
</style>
