<script lang="ts">
  import Head from "../components/Head.svelte";
  import { api } from "../lib/api";
  import { panel } from "../lib/load.svelte";
  import { nav } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  import { t, errorText, fmt } from "../lib/i18n";
  import { RESTORED } from "../lib/undo";
  const p = panel("trash");
  $effect(() => {  // an Undo pressed while this screen is open
    window.addEventListener(RESTORED, p.reload);
    return () => window.removeEventListener(RESTORED, p.reload);
  });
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
  async function act(action: string, body: any, done: (out: any) => void, undo: () => void) {
    try { const out = await api.act("trash", action, body); p.data = out; done(out); }
    catch (err) { undo(); show(errorText(err), "error"); p.reload(); }
  }
  function restore(item: any) {
    const before = p.data.items;
    p.data.items = before.filter((x: any) => x !== item);
    act("restore", { id: item.id }, (out) => show(t("trash.restored", { path: out.restored }), "ok"), () => (p.data.items = before));
  }
  function forever(item: any) {
    if (!confirm(t("trash.confirmOne", { path: item.item || item.path }))) return;
    const before = p.data.items;
    p.data.items = before.filter((x: any) => x !== item);
    act("deleteForever", { ids: [item.id], confirm: true }, gone, () => (p.data.items = before));
  }
  async function emptyAll() {  // exactly the files shown here: one that came meanwhile stays
    const ids: string[] = p.data.items.map((x: any) => x.id);
    if (!confirm(t("trash.confirmAll", { n: ids.length }))) return;
    busy = true;
    for (let i = 0; i < ids.length; i += PART) await act("deleteForever", { ids: ids.slice(i, i + PART), confirm: true }, gone, () => { i = ids.length; });
    busy = false;
  }
  const gone = (out: any) => out.left ? show(t("trash.left", { n: out.left }), "error") : show(t("trash.deleted"), "ok");
</script>

<Head title={t("panel.trash")} onRefresh={p.reload}>
  {#if p.data?.items.length && !readOnly}<button class="btn danger small" disabled={busy} onclick={emptyAll}>{t("trash.emptyAll")}</button>{/if}
</Head>
<p class="muted small help">{t("trash.help")}</p>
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
            <div class="small muted">{#if item.item}{t("trash.planItem", { day: item.day }) + " · "}{/if}{t("trash.when", { when: deleted(item.stamp) })}{#if !item.item} · {size(item.size)}{/if}</div>
          </div>
          {#if !readOnly}
            <button class="btn small" onclick={() => restore(item)}>{t("trash.restore")}</button>
            <button class="btn danger small" onclick={() => forever(item)}>{t("trash.forever")}</button>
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
