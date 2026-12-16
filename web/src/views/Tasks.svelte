<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { api } from "../lib/api";
  import { t, errorText } from "../lib/i18n";
  import { nav } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  const p = panel("tasks");
  let text = $state("");
  let readOnly = $derived(!!nav.status?.readOnly);

  async function add(e: Event) {
    e.preventDefault();
    if (!text.trim()) return;
    try { p.data = await api.act("tasks", "add", { text: text.trim() }); text = ""; } catch (err) { show(errorText(err), "error"); }
  }
  async function toggle(day: string, i: any, done: boolean) {
    try { p.data = await api.act("tasks", "setDone", { day, line: i.line, text: i.text, done }); }
    catch (err) { show(errorText(err), "error"); p.reload(); }
  }
</script>

<Head title={t("panel.tasks")} onRefresh={p.reload} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  <p class="muted">{t("tasks.open", { n: p.data.openCount })}</p>
  {#if !readOnly}
    <form class="add card" onsubmit={add}>
      <input type="text" maxlength="500" placeholder={t("tasks.placeholder")} bind:value={text} aria-label={t("tasks.placeholder")} />
      <button class="btn" type="submit">{t("tasks.add")}</button>
    </form>
  {/if}
  {#each p.data.days as day}
    <section class="card">
      <h2>{day.today ? `${t("tasks.today")} · ${day.day}` : day.day}</h2>
      {#if day.items.length}
        <ul class="list">
          {#each day.items as i}
            <li><label class="row"><input type="checkbox" checked={i.done} disabled={readOnly} onchange={(e) => toggle(day.day, i, (e.target as HTMLInputElement).checked)} /><span class="grow" class:done={i.done}>{i.text}</span></label></li>
          {/each}
        </ul>
      {:else}<p class="muted">{t("tasks.none")}</p>{/if}
      <NoteLink path={day.path} />
    </section>
  {/each}
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  .add { display: flex; gap: 0.6rem; }
  label { cursor: pointer; }
</style>
