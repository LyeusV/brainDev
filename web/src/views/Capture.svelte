<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { t, errorText } from "../lib/i18n";
  import { capture, pending } from "../lib/queue";
  import { show } from "../lib/toast.svelte";
  import { nav } from "../lib/nav.svelte";
  const p = panel("capture");
  let text = $state("");
  let note = $state("");
  let target = $state<"inbox" | "private">("inbox");
  let busy = $state(false);
  let waiting = $state(pending().length);

  async function send(e: Event) {
    e.preventDefault();
    if (!text.trim() || busy) return;
    busy = true;
    try {
      const r = await capture({ text: text.trim(), note: note.trim(), target });
      if (r.queued) show(t("capture.queued"));
      else { show(t("capture.saved", { path: r.saved ?? "" }), "ok"); p.reload(); }
      text = ""; note = "";
    } catch (err) { show(errorText(err), "error"); }
    busy = false;
    waiting = pending().length;
  }
</script>

<Head title={t("capture.title")} />
<form class="card form" onsubmit={send}>
  <textarea placeholder={t("capture.placeholder")} bind:value={text} rows="6" aria-label={t("capture.placeholder")}></textarea>
  <input type="text" placeholder={t("capture.note")} bind:value={note} maxlength="500" />
  <div class="targets">
    <label class:on={target === "inbox"}><input type="radio" bind:group={target} value="inbox" /> {t("capture.toInbox")}</label>
    <label class:on={target === "private"}><input type="radio" bind:group={target} value="private" /> {t("capture.toPrivate")}</label>
  </div>
  <div class="row"><button class="btn" type="submit" disabled={busy || !text.trim() || nav.status?.readOnly}>{t("capture.send")}</button>
    {#if waiting}<span class="tag warn">{t("capture.pending", { n: waiting })}</span>{/if}</div>
</form>
{#if p.data}
  <div class="two">
    <section class="card"><h2>{t("capture.recentInbox")}</h2>
      {#if p.data.inbox.length}<ul class="list">{#each p.data.inbox as n}<li><NoteLink path={n.path} label={n.title} /></li>{/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
    </section>
    <section class="card"><h2>{t("capture.recentPrivate")}</h2>
      {#if p.data.privateInbox.length}<ul class="list">{#each p.data.privateInbox as n}<li><NoteLink path={n.path} label={n.title} /></li>{/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
    </section>
  </div>
{/if}

<style>
  .form { display: grid; gap: 0.75rem; }
  .targets { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: 0.6rem; }
  .targets label { display: flex; gap: 0.5rem; align-items: center; padding: 0.65rem 0.8rem; border: 1px solid var(--c-border);
    border-radius: 10px; cursor: pointer; font-size: 0.92rem; }
  .targets label.on { border-color: var(--c-primary); background: var(--c-primarySoft); }
  .targets input { accent-color: var(--c-primary); }
  .two { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr)); gap: 1rem; }
  .two .card { margin: 0; }
</style>
