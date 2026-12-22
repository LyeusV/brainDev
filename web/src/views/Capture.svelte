<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { api } from "../lib/api";
  import { t, errorText, fmt } from "../lib/i18n";
  import { capture, pending } from "../lib/queue";
  import { show } from "../lib/toast.svelte";
  import { nav } from "../lib/nav.svelte";
  const p = panel("capture");
  let text = $state("");
  let note = $state("");
  let target = $state<"inbox" | "private">("inbox");
  let busy = $state(false);
  let files = $state<File[]>([]);
  let sent = $state(0);  // files of this Save already there
  const MAX_FILE = 20 * 1024 * 1024;  // the server's limit (web/app.py)
  let waiting = $state(pending().length);

  function choose(e: Event) {
    const box = e.target as HTMLInputElement;
    for (const f of box.files ?? []) {
      if (f.size > MAX_FILE) show(t("capture.tooBig", { name: f.name }), "error");
      else if (!f.size) show(t("capture.emptyFile", { name: f.name }), "error");
      else files.push(f);
    }
    box.value = "";  // the same file can be chosen again
  }
  const size = (n: number) => n < 1048576 ? `${fmt(Math.max(1, Math.round(n / 1024)))} KB` : `${fmt(Math.round(n / 104857.6) / 10)} MB`;

  async function send(e: Event) {
    e.preventDefault();
    if (!(text.trim() || files.length) || busy) return;
    busy = true;
    try {
      sent = 0;
      let last = "";
      while (files.length) {  // one by one: what is already sent leaves the list, a failure keeps the rest
        last = (await api.upload(files[0], { target, note: text.trim() ? "" : note.trim() })).saved;
        files.shift();
        sent++;
      }
      if (sent) { show(sent === 1 ? t("capture.saved", { path: last }) : t("capture.savedFiles", { n: sent }), "ok"); p.reload(); }
      if (!text.trim()) { note = ""; busy = false; return; }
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
  <div class="files">
    <label class="btn ghost pickFile"><svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M20 11l-8.5 8.5a5 5 0 0 1-7-7L13 4a3.3 3.3 0 0 1 4.7 4.7L9.3 17a1.7 1.7 0 0 1-2.4-2.4L14.5 7" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
      {t("capture.addFile")}<input type="file" multiple onchange={choose} disabled={busy || nav.status?.readOnly} /></label>
    <span class="muted small">{t("capture.fileHint")}</span>
  </div>
  {#if files.length}
    <ul class="chosen">
      {#each files as f, i (f)}
        <li><span class="grow">{f.name}</span><span class="muted small">{size(f.size)}</span>
          <button type="button" class="iconBtn" disabled={busy} aria-label={t("capture.removeFile", { name: f.name })} onclick={() => files.splice(i, 1)}>
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button></li>
      {/each}
    </ul>
  {/if}
  <input type="text" placeholder={t("capture.note")} bind:value={note} maxlength="500" />
  <div class="targets">
    <label class:on={target === "inbox"}><input type="radio" bind:group={target} value="inbox" /> {t("capture.toInbox")}</label>
    <label class:on={target === "private"}><input type="radio" bind:group={target} value="private" /> {t("capture.toPrivate")}</label>
  </div>
  <div class="row"><button class="btn" type="submit" disabled={busy || !(text.trim() || files.length) || nav.status?.readOnly}>{busy && files.length ? t("capture.sending") : t("capture.send")}</button>
    {#if waiting}<span class="tag warn">{t("capture.pending", { n: waiting })}</span>{/if}</div>
</form>
{#if p.data}
  <div class="two">
    <section class="card"><h2>{t("capture.recentInbox")}</h2>
      {#if p.data.inbox.length}<ul class="list">{#each p.data.inbox as n}<li><NoteLink path={n.path} first={n.first} /></li>{/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
    </section>
    <section class="card"><h2>{t("capture.recentPrivate")}</h2>
      {#if p.data.privateInbox.length}<ul class="list">{#each p.data.privateInbox as n}<li><NoteLink path={n.path} first={n.first} /></li>{/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
    </section>
  </div>
{/if}

<style>
  .form { display: grid; gap: 0.75rem; }
  .files { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem 0.8rem; }
  .pickFile { position: relative; overflow: hidden; cursor: pointer; }
  .pickFile input { position: absolute; inset: 0; opacity: 0; width: 100%; padding: 0; cursor: pointer; }  /* a file can be dropped on it too */
  .pickFile:focus-within { outline: 2px solid var(--c-primary); outline-offset: 2px; }
  .chosen { list-style: none; margin: 0; padding: 0; }
  .chosen li { display: flex; align-items: center; gap: 0.6rem; border-bottom: 1px solid var(--c-divider); overflow-wrap: anywhere; }
  .targets { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: 0.6rem; }
  .targets label { display: flex; gap: 0.5rem; align-items: center; padding: 0.65rem 0.8rem; border: 1px solid var(--c-border);
    border-radius: 10px; cursor: pointer; font-size: 0.92rem; }
  .targets label.on { border-color: var(--c-primary); background: var(--c-primarySoft); }
  .targets input { accent-color: var(--c-primary); }
  .two { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr)); gap: 1rem; }
  .two .card { margin: 0; }
</style>
