<script lang="ts">
  // The text box with what the work is given to: computer, agent and folder (chosen once, for a new session), model, effort, permissions, files.
  import { onMount, tick, untrack } from "svelte";
  import { get, ours, remove, set } from "../../lib/browser";
  import { newId } from "../../lib/drafts";
  import { errorText, t } from "../../lib/i18n";
  import { go, nav } from "../../lib/nav.svelte";
  import { show } from "../../lib/toast.svelte";
  import { live, order, sendFile, type Machine, type Session } from "./live.svelte";
  let { session, machine, place, id, works, turn, put = $bindable(), nameOf }: { session?: Session; machine?: Machine; place?: { agent: string; cwd: string }; id: string; works: boolean; turn: string; put: { text: string; files: any[] } | null; nameOf: (m: Machine | undefined, id: string | undefined) => string } = $props();

  // place: a new session whose computer has not taken it yet; it stays with that computer, agent and folder.
  const LAST = () => ours("agentLast"), TEXT = untrack(() => ours("agentText." + (id || "new"))), FILES = untrack(() => ours("agentFiles." + (id || "new"))), MAX = 20 * 1024 * 1024;
  let last: Record<string, any> = {};
  try { last = JSON.parse(get(LAST()) ?? "{}"); } catch { /* old value */ }
  function kept(): any[] { try { return JSON.parse(get(FILES) ?? "[]"); } catch { return []; } }  // they are on the server already
  let text = $state(get(TEXT) ?? ""), files = $state<{ name: string; sha: string; size: number }[]>(kept()), up = $state(0), busy = $state(false);
  let at = $state<string>(last.machine ?? ""), agent = $state<string>(last.agent ?? ""), cwd = $state<string>(last.cwd ?? ""), own = $state<Record<string, string>>({});
  let input: HTMLTextAreaElement | undefined = $state(), chooser: HTMLInputElement | undefined = $state();

  let machines = $derived(live.machines.filter((m) => m.approved));
  let m = $derived(machine ?? machines.find((x) => x.id === at) ?? machines.find((x) => x.online) ?? machines[0]);
  let who = $derived(m?.agents.find((a) => a.id === (session?.agent ?? place?.agent ?? agent)) ?? (session || place ? undefined : m?.agents[0]));
  let where = $derived(session?.cwd ?? place?.cwd ?? (m?.folders.find((f) => f.path === cwd) ?? m?.folders[0])?.path ?? "");
  // What is chosen here; else what the session has; else, for model and effort of a new one, the last choice. A permission mode is never carried over.
  const choice = (key: "model" | "effort" | "mode"): string => own[key] ?? (session ? session[key] : key === "mode" ? "" : last[`${who?.id}.${key}`]) ?? "";
  let models = $derived(who?.models ?? []), model = $derived(models.some((x) => x.id === choice("model")) || session ? choice("model") : "");
  let efforts = $derived(models.find((x) => x.id === model)?.efforts ?? who?.efforts ?? []), effort = $derived(efforts.includes(choice("effort")) ? choice("effort") : "");
  let modes = $derived(who?.modes ?? []), mode = $derived(choice("mode")), danger = $derived(!!modes.find((x) => x.id === mode)?.danger);

  $effect(() => { if (text) set(TEXT, text); else remove(TEXT); });
  $effect(() => { if (files.length) set(FILES, JSON.stringify(files)); else remove(FILES); });
  $effect(() => { const p = put; if (p) untrack(() => { text = text ? `${text}\n${p.text}` : p.text; files.push(...p.files); put = null; input?.focus(); }); });
  let stopping = $derived(!!m && [...m.orders, ...live.out].some((o) => o.kind === "stop" && o.session === id));
  onMount(() => { if (matchMedia("(pointer: fine)").matches) input?.focus(); });
  $effect(() => { text; if (input) tick().then(() => { if (input) { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight + 2, window.innerHeight * 0.35)}px`; } }); });

  function setMode(e: Event & { currentTarget: HTMLSelectElement }) {
    const want = e.currentTarget.value;
    if (modes.find((x) => x.id === want)?.danger && !confirm(t("agent.skipSure", { name: m?.name ?? "" }))) { e.currentTarget.value = mode; return; }
    own.mode = want;
  }
  async function add(list: Iterable<File>) {
    for (const f of [...list]) {
      if (f.size > MAX) { show(t("agent.tooBig", { name: f.name }), "error"); continue; }
      up++;
      try {
        // Its hash is made here and signed with the message: the computer takes only this file.
        const sha = [...new Uint8Array(await crypto.subtle.digest("SHA-256", await f.arrayBuffer()))].map((x) => x.toString(16).padStart(2, "0")).join("");
        await sendFile(f, sha);
        files.push({ name: f.name || "file", sha, size: f.size });
      } catch (e) { show(errorText(e), "error"); }
      up--;
    }
  }
  function paste(e: ClipboardEvent) {
    const got = [...(e.clipboardData?.files ?? [])];
    if (got.length) { e.preventDefault(); add(got); }
  }
  async function send() {
    if (!m || !who || busy || up || (!text.trim() && !files.length)) return;
    busy = true;
    const to = id || newId(), was = text, with_ = files.length, fresh = !session && !live.out.some((x) => x.session === id) && !m.orders.some((x) => x.session === id);
    try {
      const sent = await order(m.id, "send", { session: to, text, files: $state.snapshot(files), model, effort, mode, ...(!session ? { new: { agent: who.id, cwd: where } } : {}) });
      if (!sent) return;
      if (fresh) { last = { ...last, machine: m.id, agent: who.id, cwd: where }; }
      last = { ...last, [`${who.id}.model`]: model, [`${who.id}.effort`]: effort };
      set(LAST(), JSON.stringify(last));
      if (text === was) text = "";
      files.splice(0, with_);
      if (!text) remove(TEXT);  // now: the box goes when the new session opens
      if (!files.length) remove(FILES);
      if (!id) go("agent", to);
    } catch (e) { show(errorText(e), "error"); } finally { busy = false; }
  }
  // Enter sends where there is a keyboard; on a phone it is a new line, the button sends.
  const keys = (e: KeyboardEvent) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && matchMedia("(pointer: fine)").matches) { e.preventDefault(); send(); } };
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="composer" class:danger ondragover={(e) => { if (e.dataTransfer?.types.includes("Files")) e.preventDefault(); }} ondrop={(e) => { if (e.dataTransfer?.files.length) { e.preventDefault(); add(e.dataTransfer.files); } }}>
  {#if m && !m.online}<p class="muted small">{t("agent.offNote", { name: m.name })}</p>{/if}
  {#if m && !m.agents.length}<p class="muted small">{t("agent.noAgents", { name: m.name })}</p>{/if}
  {#if files.length || up}<div class="row wrap">{#each files as f, n}<span class="tag">{f.name} <button class="x" aria-label={t("agent.takeBack")} onclick={() => files.splice(n, 1)}>×</button></span>{/each}{#if up}<span class="muted small">{t("agent.uploading")}</span>{/if}</div>{/if}
  <div class="line">
    <button class="iconBtn" title={t("agent.attach")} aria-label={t("agent.attach")} disabled={nav.offline} onclick={() => chooser?.click()}><svg viewBox="0 0 24 24" width="21" height="21"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg></button>
    <input type="file" multiple hidden bind:this={chooser} onchange={(e) => { add(e.currentTarget.files ?? []); e.currentTarget.value = ""; }} />
    <textarea rows="1" bind:this={input} bind:value={text} onkeydown={keys} onpaste={paste} maxlength="200000" placeholder={t("agent.write", { name: nameOf(m, who?.id) })} aria-label={t("agent.write", { name: nameOf(m, who?.id) })}></textarea>
    {#if works}<button class="btn stop" disabled={stopping} onclick={() => order(machine!.id, "stop", { session: session!.id, turn })}>{t(stopping ? "agent.stopping" : "agent.stop")}</button>{/if}
    {#if !works || text.trim() || files.length}<button class="btn" disabled={!who || busy || !!up || (!text.trim() && !files.length)} onclick={send}>{t("agent.send")}</button>{/if}
  </div>
  {#if session?.state === "asks" && (text.trim() || files.length)}<p class="muted small" role="status">{t("agent.asksNote")}</p>{/if}
  <div class="choices">
    {#if !session && !place}
      <select aria-label={t("agent.machine")} value={m?.id} onchange={(e) => { at = e.currentTarget.value; own = {}; }}>{#each machines as x (x.id)}<option value={x.id}>{x.name}{x.online ? "" : ` (${t("agent.off")})`}</option>{/each}</select>
      <select aria-label={t("agent.agent")} value={who?.id} onchange={(e) => { agent = e.currentTarget.value; own = {}; }}>{#each m?.agents ?? [] as a (a.id)}<option value={a.id}>{a.name}</option>{/each}</select>
      <select aria-label={t("agent.folder")} title={where} value={where} onchange={(e) => { cwd = e.currentTarget.value; }}>{#each m?.folders ?? [] as f (f.path)}<option value={f.path}>{f.name}</option>{/each}</select>
    {/if}
    {#if models.length}<select aria-label={t("agent.model")} value={model} onchange={(e) => { own.model = e.currentTarget.value; }}><option value="">{t("agent.own.model")}</option>{#if model && !models.some((x) => x.id === model)}<option value={model}>{model}</option>{/if}{#each models as x (x.id)}<option value={x.id}>{x.name}</option>{/each}</select>{/if}
    {#if efforts.length}<select aria-label={t("agent.effort")} value={effort} onchange={(e) => { own.effort = e.currentTarget.value; }}><option value="">{t("agent.own.effort")}</option>{#each efforts as x}<option value={x}>{x}</option>{/each}</select>{/if}
    {#if modes.length}<select class="mode" aria-label={t("agent.mode")} value={mode} onchange={setMode}><option value="">{t("agent.own.mode")}</option>{#each modes as x (x.id)}<option value={x.id}>{x.name}</option>{/each}</select>{/if}
    {#if danger}<span class="tag error">{t("agent.skips")}</span>{/if}
  </div>
</div>

<style>
  .composer { border: 1px solid var(--c-border); border-radius: 16px; padding: 0.45rem 0.55rem; background: var(--c-bgAlt); }
  .composer:focus-within { border-color: var(--c-primary); }
  .composer.danger { border-color: var(--c-danger); }
  p { margin: 0.1rem 0.3rem 0.3rem; }
  .line { display: flex; align-items: flex-end; gap: 0.3rem; }
  textarea { flex: 1; min-width: 0; min-height: 2.5rem; border: none; background: none; resize: none; padding: 0.5rem 0.4rem; line-height: 1.45; }
  textarea:focus { box-shadow: none; }
  .stop { background: var(--c-danger); color: #fff; }
  .choices { display: flex; gap: 0.3rem; flex-wrap: wrap; align-items: center; margin-top: 0.25rem; }
  .choices select { width: auto; max-width: min(12rem, 46%); padding: 0.2rem 0.45rem; font-size: 0.8rem; border-radius: 999px; background: var(--c-bg); color: var(--c-textMuted); text-overflow: ellipsis; }
  @media (pointer: coarse) { .choices select { min-height: 2.1rem; } }
  .danger .mode { border-color: var(--c-danger); color: var(--c-danger); }
  .x { background: none; border: none; cursor: pointer; padding: 0 0.2rem; }
</style>
