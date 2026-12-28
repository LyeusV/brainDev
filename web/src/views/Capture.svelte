<script lang="ts">
  import { onDestroy, untrack } from "svelte";
  import { FEATURES } from "../lib/features";
  import { hand } from "../lib/hand.svelte";
  import { releaseShared } from "../lib/share";
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import Waiting from "../components/Waiting.svelte";
  import { t, errorText, fmt } from "../lib/i18n";
  import { capture, drop, type Item } from "../lib/queue";
  import { keep, adopt, forget, newId } from "../lib/drafts";
  import { show } from "../lib/toast.svelte";
  import { nav } from "../lib/nav.svelte";
  const p = panel("capture");
  const FORM = "form:capture";
  const before = adopt(FORM);  // typed and not sent before the page was closed
  let text = $state(before?.text ?? "");
  let note = $state(before?.id ?? "");
  let target = $state<"inbox" | "private">(before?.folder === "private" ? "private" : "inbox");
  $effect(() => { if (text.trim() || note.trim()) keep(FORM, { text, id: note, folder: target }); else forget(FORM); });
  let busy = $state(false);
  let files = $state.raw<File[]>([]);
  const ids = new WeakMap<File, string>();  // sent again after a lost answer, a file is kept once
  let sent = $state(0);  // files of this Save already there
  const MAX_FILE = 20 * 1024 * 1024;  // the server's limit (web/app.py)
  function takeBack(item: Item) {  // into the form again, to change or copy it
    text = item.text; note = item.note; target = item.target.split("/")[0] === "private" ? "private" : "inbox";
  }

  function choose(e: Event) {
    const box = e.target as HTMLInputElement;
    put(box.files ?? []);
    box.value = "";  // the same file can be chosen again
  }
  function put(list: Iterable<File>) {
    for (const f of list) {
      if (f.size > MAX_FILE) show(t("capture.tooBig", { name: f.name }), "error");
      else if (!f.size) show(t("capture.emptyFile", { name: f.name }), "error");
      else files = [...files, f];
    }
  }
  // A small picture of each chosen photo, made here, not sent anywhere; let go when the file leaves the list.
  const shots = new Map<File, string>();
  function shot(f: File): string {
    if (!/^image\/(png|jpeg|gif|webp|bmp|avif)$/.test(f.type)) return "";
    if (!shots.has(f)) shots.set(f, URL.createObjectURL(f));
    return shots.get(f)!;
  }
  function letGo(keep: File[]) { for (const [f, url] of shots) if (!keep.includes(f)) { URL.revokeObjectURL(url); shots.delete(f); } }
  $effect(() => letGo(files));
  onDestroy(() => letGo([]));
  // From the phone's Share menu: added to what is there.
  let taken = false;
  $effect(() => { const h = hand.capture; if (h) untrack(() => {
    hand.capture = null; taken = true;
    if (h.text) text = text.trim() ? `${text.trimEnd()}\n\n${h.text}` : h.text;
    put(h.files);
    if (h.left?.length) show(t("capture.shareLeft", { names: h.left.slice(0, 5).join(", ") + (h.left.length > 5 ? " ..." : "") }), "error");
    else if (h.fresh) show(t("capture.shared"));
  }); });
  $effect(() => { const kept = files; if (taken) releaseShared(kept); });
  function take() {  // to a session instead
    const out = { text: [text.trim(), note.trim()].filter(Boolean).join("\n"), files };
    text = note = ""; files = [];
    releaseShared([]);
    forget(FORM);  // now: this screen goes before the effect above runs
    return out;
  }
  const size = (n: number) => n < 1048576 ? `${fmt(Math.max(1, Math.round(n / 1024)))} KB` : `${fmt(Math.round(n / 104857.6) / 10)} MB`;

  async function send(e: Event) {
    e.preventDefault();
    if (!(text.trim() || files.length) || busy) return;
    busy = true;
    try {
      sent = 0;
      let last = "", waits = 0;
      while (files.length) {  // one by one: what is already sent leaves the list, a failure keeps the rest
        const f = files[0];
        if (!ids.has(f)) ids.set(f, newId());
        const id = ids.get(f)!, r = await capture({ id, kind: "file", text: f.name, note: text.trim() ? "" : note.trim(), target }, f);
        if (r.refused) { drop(id); throw { code: r.refused }; }
        files = files.slice(1);
        if (r.queued) waits++; else { last = r.saved ?? ""; sent++; }
      }
      if (waits) show(t("capture.queued"));
      else if (sent) { show(sent === 1 ? t("capture.saved", { path: last }) : t("capture.savedFiles", { n: sent }), "ok"); }
    } catch (err) { show(errorText(err), "error"); return; } finally { busy = false; }
    if (!text.trim()) { note = ""; return; }
    const id = newId(), mine = { text: text.trim(), note: note.trim() };
    const going = capture({ id, kind: "capture", ...mine, target });
    text = ""; note = "";  // the queue has it; the form is free for the next one
    try {
      const r = await going;
      if (r.queued) show(t("capture.queued"));
      else if (r.refused) {
        if (!text.trim() && !note.trim()) { drop(id); ({ text, note } = mine); }  // else it stays in the list below, marked
        show(errorText({ code: r.refused }), "error");
      } else { show(t("capture.saved", { path: r.saved ?? "" }), "ok"); }
    } catch (err) {  // not kept here either: back into the form, before what was typed meanwhile
      text = [mine.text, text].filter((x) => x.trim()).join("\n\n"); note = note || mine.note;
      show(errorText(err), "error");
    }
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
      {#each files as f (f)}
        <li>{#if shot(f)}<img class="shot" data-large src={shot(f)} alt={f.name} />{/if}<span class="grow">{f.name}</span><span class="muted small">{size(f.size)}</span>
          <button type="button" class="iconBtn" disabled={busy} aria-label={t("capture.removeFile", { name: f.name })} onclick={() => (files = files.filter((x) => x !== f))}>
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
    </div>
  {#if (text.trim() || files.length) && !busy && !nav.offline}{#each FEATURES.filter((f) => f.share && nav.status?.panels.includes(f.panel)) as f (f.panel)}{@const Share = f.share!}<Share {take} />{/each}{/if}
</form>
<Waiting kinds={["capture", "file"]} formFull={() => !!text.trim()} onEdit={takeBack} />
{#if p.data}
  <div class="two">
    <section class="card"><h2>{t("capture.recentInbox")}</h2>
      {#if p.data.inbox.length}<ul class="list">{#each p.data.inbox as n}<li><NoteLink path={n.path} first={n.first} picture={n.picture} /></li>{/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
    </section>
    <section class="card"><h2>{t("capture.recentPrivate")}</h2>
      {#if p.data.privateInbox.length}<ul class="list">{#each p.data.privateInbox as n}<li><NoteLink path={n.path} first={n.first} picture={n.picture} /></li>{/each}</ul>{:else}<p class="muted">{t("empty")}</p>{/if}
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
  .shot { flex-shrink: 0; width: 52px; height: 52px; object-fit: cover; border-radius: 8px; cursor: zoom-in; }
  .chosen li { display: flex; align-items: center; gap: 0.6rem; padding: 0.3rem 0; border-bottom: 1px solid var(--c-divider); overflow-wrap: anywhere; }
  .targets { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: 0.6rem; }
  .targets label { display: flex; gap: 0.5rem; align-items: center; padding: 0.65rem 0.8rem; border: 1px solid var(--c-border);
    border-radius: 10px; cursor: pointer; font-size: 0.92rem; }
  .targets label.on { border-color: var(--c-primary); background: var(--c-primarySoft); }
  .targets input { accent-color: var(--c-primary); }
  .two { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr)); gap: 1rem; }
  .two .card { margin: 0; }
</style>
