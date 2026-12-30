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
  import { capture, drop, onQueue, partOf, type Item } from "../lib/queue";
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
  const HEAVY = 20 * 1024 * 1024;  // bytes: from here on it is said that git keeps it for ever
  let most = $derived(p.data?.maxFile ?? 95 * 1024 * 1024);  // the server's limit: what sync takes along (sync.MAX_FILE)
  function takeBack(item: Item & { got?: File[] }) {  // into the form again, to change or copy it
    files = item.got ?? [];
    files.forEach((f, n) => ids.set(f, item.files![n].id));
    from = item.files ? item.id : "";
    text = item.text; note = item.note; target = item.target.split("/")[0] === "private" ? "private" : "inbox";
    if (from) last = { key: keyOf({ text: item.text, note: item.note }), id: from };  // saved as it was: the same capture (it may have arrived)
  }

  function choose(e: Event) {
    const box = e.target as HTMLInputElement;
    put(box.files ?? []);
    box.value = "";  // the same file can be chosen again
  }
  function put(list: Iterable<File>) {
    for (const f of list) {
      if (f.size > most) show(t("capture.tooBig", { name: f.name }), "error");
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

  // All of it together: one card. Sent again after an error, the same content keeps its ids: the server makes it once, and has what
  // arrived of the files.
  let last = { key: "", id: "" };
  let from = $state("");  // the one in the list below that is in the form now; it goes when the form has been sent
  const keyOf = (mine: { text: string; note: string }) => JSON.stringify([mine, target, files.map((f) => ids.get(f))]);
  $effect(() => { if (from && !text.trim() && !note.trim() && !files.length) from = ""; });
  /** What was sent leaves the form, what was typed or chosen meanwhile stays. */
  const rest = (now: string, sent: string) => now.trimStart().startsWith(sent) ? now.trimStart().slice(sent.length).trimStart() : now;
  async function send(e: Event) {
    e.preventDefault();
    if (!(text.trim() || files.length) || busy) return;
    const mine = { text: text.trim(), note: note.trim() }, own = files, goes = target;
    for (const f of own) if (!ids.has(f)) ids.set(f, newId());
    const key = keyOf(mine), old = from;
    if (last.key !== key) last = { key, id: newId() };
    const { id } = last, clear = () => {
      if (free) return;
      free = true; busy = false; from = "";
      text = rest(text, mine.text); note = rest(note, mine.note); files = files.filter((f) => !own.includes(f));
      if (old && old !== id) drop(old);
    };
    let free = false;  // the queue has it: the form is empty for the next one
    busy = true;
    const going = capture({ id, kind: "capture", ...mine, target: goes, ...(own.length ? { files: own.map((f) => ({ id: ids.get(f)!, name: f.name || "file", size: f.size, type: f.type })) } : {}) },
      undefined, own.length ? own : undefined, clear);
    if (!own.length) clear();
    try {
      const r = await going;
      clear();
      if (r.queued) show(t("capture.queued"));
      else if (r.refused) {
        if (!text.trim() && !note.trim() && !files.length) { drop(id); ({ text, note } = mine); files = own; }  // else it stays in the list below, marked
        show(errorText({ code: r.refused }), "error");
      } else show(t("capture.saved", { path: r.saved ?? "" }), "ok");
      last = { key: "", id: "" };
    } catch (err) {  // not kept here either: back into the form, before what was typed meanwhile
      if (free) { text = [mine.text, text].filter((x) => x.trim()).join("\n\n"); note = note || mine.note; files = [...own, ...files]; }
      show(errorText(err), "error");
    } finally { if (!free) busy = false; }
  }
  let part = $state<number | undefined>();
  $effect(() => onQueue(() => { part = last.id ? partOf(last.id) : undefined; }));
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
  {#if files.some((f) => f.size > HEAVY)}<p class="muted small heavy">{t("capture.heavy")}</p>{/if}
  <input type="text" placeholder={t("capture.note")} bind:value={note} maxlength="500" />
  <div class="targets">
    <label class:on={target === "inbox"}><input type="radio" bind:group={target} value="inbox" /> {t("capture.toInbox")}</label>
    <label class:on={target === "private"}><input type="radio" bind:group={target} value="private" /> {t("capture.toPrivate")}</label>
  </div>
  <div class="row"><button class="btn" type="submit" disabled={busy || !(text.trim() || files.length) || nav.status?.readOnly}>{!busy || !files.length ? t("capture.send") : part ? t("capture.sendingPart", { n: Math.floor(part * 100) }) : t("capture.sending")}</button>
    </div>
  {#if (text.trim() || files.length) && !busy && !nav.offline}{#each FEATURES.filter((f) => f.share && nav.status?.panels.includes(f.panel)) as f (f.panel)}{@const Share = f.share!}<Share {take} />{/each}{/if}
</form>
<Waiting kinds={["capture", "file"]} formFull={() => !!text.trim() || !!files.length} onEdit={takeBack} hide={from} />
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
  .heavy { margin: 0; }
  .shot { flex-shrink: 0; width: 52px; height: 52px; object-fit: cover; border-radius: var(--cornerS); cursor: zoom-in; }
  .chosen li { display: flex; align-items: center; gap: 0.6rem; padding: 0.3rem 0; border-bottom: 1px solid var(--c-divider); overflow-wrap: anywhere; }
  .targets { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: 0.6rem; }
  .targets label { display: flex; gap: 0.5rem; align-items: center; padding: 0.65rem 0.8rem; border: 1px solid var(--c-border);
    border-radius: var(--corner); cursor: pointer; font-size: 0.92rem; }
  .targets label.on { border-color: var(--c-primary); background: var(--c-primarySoft); }
  .targets input { accent-color: var(--c-primary); }
  .two { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr)); gap: 1rem; }
  .two .card { margin: 0; }
</style>
