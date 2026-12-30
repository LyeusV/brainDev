<script lang="ts">
  // What of this screen waits on this device (lib/queue.ts), with the server's reason when it refused one. Each can be
  // sent now, changed, or taken back; one that was refused because the thing changed elsewhere can be done all the same.
  import { waiting, onQueue, partOf, take, again, chain, forgetText, type Item } from "../lib/queue";
  import { api } from "../lib/api";
  import { t, errorText, when } from "../lib/i18n";
  import { show } from "../lib/toast.svelte";

  let { kinds = [], panels = [], formFull = () => false, onEdit = null, onForm = null, onOpen = null, hide = "" }: { kinds?: Item["kind"][]; panels?: string[];
    formFull?: () => boolean; onEdit?: ((item: Item & { got?: File[] }) => void) | null; onForm?: ((item: Item) => void) | null; onOpen?: ((path: string) => void) | null; hide?: string } = $props();
  const mine = () => waiting().filter((x) => (x.kind === "act" ? panels.includes(x.panel!) : x.panel ? panels.includes(x.panel) : kinds.includes(x.kind)));
  let all = $state.raw<Item[]>(mine()), items = $derived(all.filter((x) => x.id !== hide));
  let parts = $state.raw<Record<string, number>>({});  // how much of its files is there
  let busy = $state("");
  let open = $state(false);
  let bad = $derived(items.some((x) => x.refused));
  $effect(() => onQueue(() => { all = mine(); parts = Object.fromEntries(all.flatMap((x) => { const n = partOf(x.id); return n === undefined ? [] : [[x.id, n]]; })); }));

  async function out(item: Item, question: string, then: (item: Item) => void, withFiles = false) {
    if (question && !confirm(question)) return;
    busy = item.id;
    try {
      const x = await take(item.id, withFiles);
      if (x) then(x); else if (!waiting().some((y) => y.id === item.id)) show(t("waiting.sentAlready"));  // else it lost a file: said beside it
    } finally { busy = ""; }
  }
  const dropText = (w: Item) => { const n = chain(w.id).length; return n > 1 ? t("waiting.dropMore", { n: n - 1 }) : t("capture.dropConfirm"); };
  const what = (w: Item) => (w.kind === "act" ? t(`act.${w.panel}.${w.action}`) : w.kind === "file" ? t("act.file") : t("act.new"));
  const where = (w: Item) => w.kind === "note" ? w.target + "/" : w.kind === "plan" ? w.target : w.kind === "task" ? t("panel.tasks") : w.panel === "files" && w.kind === "file" ? "attachments/"
    : w.kind === "act" ? (w.body?.newDay || w.body?.day || "") : w.target === "private" ? "private/inbox/" : "inbox/";
  const canForce = (w: Item) => w.refused === "changedMeanwhile" && ["trash", "trashTask", "moveTask", "deleteItem"].includes(w.action ?? "");
  async function force(w: Item) {
    busy = w.id;
    try {
      let now: any = w.action === "deleteItem" ? { wasNotes: null } : { hash: "", content: "" };
      if (w.panel === "tasks") {
        const found = (await api.panel("tasks")).tasks.find((x: any) => x.path === w.body.path);
        if (!found) { show(errorText({ code: "notFound" }), "error"); return; }
        now = { hash: found.hash };
      }
      await again(w.id, now);
    } catch (e) { show(errorText(e), "error"); } finally { busy = ""; }
  }
</script>

{#if items.length}
  <details class="card waiting" open={open || bad} ontoggle={(e) => (open = (e.currentTarget as HTMLDetailsElement).open)}>
    <summary>{t("capture.pending", { n: items.length })}</summary>
    <ul class="list">{#each items as w (w.id)}
      <li><p class="wText">{w.text.length > 300 ? w.text.slice(0, 300) + "..." : w.text}{#if w.files?.length}{w.text ? "\n" : ""}<span class="muted">{w.files.map((f) => f.name).join(", ")}</span>{/if}</p>
        <div class="row wrap"><span class="muted small facts">{what(w)} · {when(Date.parse(w.at) / 1000)}{where(w) ? ` · ${where(w)}` : ""}{parts[w.id] === undefined ? "" : ` · %${Math.floor(parts[w.id] * 100)}`}{#if w.refused}{" · "}<span class="tag error">{errorText({ code: w.refused })}</span>{/if}</span>
          {#if canForce(w)}
            {#if onOpen && w.body?.path}<button class="btn ghost small" onclick={() => onOpen(w.body.path)}>{t("open")}</button>{/if}
            <button class="btn ghost small" disabled={!!busy} onclick={() => force(w)}>{t("waiting.anyway")}</button>
          {:else}<button class="btn ghost small" disabled={!!busy} onclick={() => again(w.id)}>{t("retry")}</button>{/if}
          {#if w.form && onForm}<button class="btn ghost small" disabled={!!busy} onclick={() => out(w, chain(w.id).length > 1 ? dropText(w) : "", onForm)}>{t("edit")}</button>
          {:else if onEdit && w.kind !== "act" && w.kind !== "file"}<button class="btn ghost small" disabled={!!busy} onclick={() => out(w, formFull() ? t("capture.replaceForm") : "", onEdit, true)}>{t("edit")}</button>{/if}
          <button class="btn ghost small" disabled={!!busy} onclick={() => out(w, dropText(w), forgetText)}>{t("waiting.takeBack")}</button></div></li>
    {/each}</ul></details>
{/if}

<style>
  .waiting { border-color: var(--c-warning); }
  .waiting summary { font-weight: 600; cursor: pointer; }
  .facts { flex: 1 1 14rem; }
  .wText { margin: 0 0 0.3rem; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
