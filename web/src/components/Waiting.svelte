<script lang="ts">
  // The texts of this screen that wait on this device (lib/queue.ts), with the server's reason when it refused one.
  import { waiting, onQueue, take, again, type Item } from "../lib/queue";
  import { t, errorText, when } from "../lib/i18n";

  let { kinds, formFull, onEdit, onSent }: { kinds: Item["kind"][]; formFull: () => boolean; onEdit: (item: Item) => void; onSent: () => void } = $props();
  const mine = () => waiting().filter((x) => kinds.includes(x.kind));
  let items = $state<Item[]>(mine());
  let busy = $state("");
  $effect(() => onQueue(() => {
    const now = mine(), arrived = !busy && now.length < items.length;
    items = now;
    if (arrived) onSent();
  }));

  async function out(item: Item, question: string, then: (item: Item) => void) {
    if (question && !confirm(question)) return;
    busy = item.id;
    try {
      const x = await take(item.id);
      if (x) then(x); else onSent();  // it was on its way and arrived
    } finally { busy = ""; }
  }
  const where = (w: Item) => w.kind === "note" ? w.target + "/" : w.kind === "plan" ? w.target : w.kind === "task" ? t("panel.tasks")
    : w.target === "private" ? "private/inbox/" : "inbox/";
</script>

{#if items.length}
  <section class="card waiting"><h2>{t("capture.pending", { n: items.length })}</h2>
    <ul class="list">{#each items as w (w.id)}
      <li><p class="wText">{w.text.length > 300 ? w.text.slice(0, 300) + "..." : w.text}</p>
        <div class="row wrap"><span class="muted small facts">{when(Date.parse(w.at) / 1000)} · {where(w)}{#if w.refused}{" · "}<span class="tag error">{errorText({ code: w.refused })}</span>{/if}</span>
          <button class="btn ghost small" disabled={!!busy} onclick={() => again(w.id)}>{t("retry")}</button>
          <button class="btn ghost small" disabled={!!busy} onclick={() => out(w, formFull() ? t("capture.replaceForm") : "", onEdit)}>{t("edit")}</button>
          <button class="btn ghost small" disabled={!!busy} onclick={() => out(w, t("capture.dropConfirm"), () => {})}>{t("tasks.delete")}</button></div></li>
    {/each}</ul></section>
{/if}

<style>
  .waiting { border-color: var(--c-warning); }
  .facts { flex: 1 1 14rem; }
  .wText { margin: 0 0 0.3rem; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
