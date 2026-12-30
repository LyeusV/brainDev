<script lang="ts">
  // The text box with what the work is given to: computer, agent and folder (chosen once, for a new session), model, effort, permissions, files.
  import { onMount, tick, untrack } from "svelte";
  import { get, ours, remove, set } from "../../lib/browser";
  import { newId } from "../../lib/drafts";
  import { hand } from "../../lib/hand.svelte";
  import { errorText, t } from "../../lib/i18n";
  import { backCloses, go, nav } from "../../lib/nav.svelte";
  import { show } from "../../lib/toast.svelte";
  import { base } from "./chat";
  import { works as worksWith } from "./sessions";
  import Limits from "./Limits.svelte";
  import Ready from "./Ready.svelte";
  import Pictures from "./Pictures.svelte";
  import { commandsOf, live, order, sendFile, type Command, type Machine, type Session } from "./live.svelte";
  let { session, machine, place, id, works, turn, put = $bindable(), nameOf, onSent }: { onSent: () => void; session?: Session; machine?: Machine; place?: { agent: string; cwd: string }; id: string; works: boolean; turn: string; put: { text: string; files: any[] } | null; nameOf: (m: Machine | undefined, id: string | undefined) => string } = $props();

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
  // What is chosen here; else what the session has; else, for a new one, the last choice with this agent.
  const choice = (key: "model" | "effort" | "mode"): string => own[key] ?? (session ? session[key] : last[`${who?.id}.${key}`]) ?? "";
  let models = $derived(who?.models ?? []), model = $derived(models.some((x) => x.id === choice("model")) || session ? choice("model") : "");
  let efforts = $derived(models.find((x) => x.id === model)?.efforts ?? who?.efforts ?? []), effort = $derived(efforts.includes(choice("effort")) ? choice("effort") : "");
  let modes = $derived(who?.modes ?? []), mode = $derived(session || modes.some((x) => x.id === choice("mode")) ? choice("mode") : ""), danger = $derived(!!modes.find((x) => x.id === mode)?.danger);

  $effect(() => { if (text) set(TEXT, text); else remove(TEXT); });
  $effect(() => { if (files.length) set(FILES, JSON.stringify(files)); else remove(FILES); });
  $effect(() => { const p = put; if (p) untrack(() => { text = text ? `${text}\n${p.text}` : p.text; files.push(...p.files); put = null; input?.focus(); }); });
  $effect(() => { const h = hand.agent; if (h && h.to === id && m) untrack(() => { hand.agent = null; if (h.text) text = text ? `${text}\n${h.text}` : h.text;
    add(h.files).then((left) => { if (left.length) { hand.capture = { text: "", files: left }; show(t("agent.shareBack", { names: left.map((f) => f.name).join(", ") }), "error"); } }); }); });
  let stopping = $derived(!!m && [...m.orders, ...live.out].some((o) => o.kind === "stop" && o.session === id));
  onMount(() => { if (matchMedia("(pointer: fine)").matches) input?.focus(); });
  // As high as its text: six lines, and with the keyboard open never more than a third of what is seen. Then it scrolls inside.
  function fit() {
    if (!input) return;
    const all = input.closest<HTMLElement>(".composer")!;
    all.style.minHeight = `${all.offsetHeight}px`;  // the chat above must not feel the measuring: with more room for a moment it loses its place
    input.style.height = "auto";
    const line = parseFloat(getComputedStyle(input).lineHeight) || 22, room = window.visualViewport?.height ?? window.innerHeight;
    input.style.height = `${Math.round(Math.min(input.scrollHeight, line * 6 + 14, Math.max(room / 3, line * 2 + 14)))}px`;
    all.style.minHeight = "";
  }
  $effect(() => { text; tick().then(fit); });

  // ---- "/": what the agent knows by name. Codex names its skills with "$"; "/" lists them too. ----
  let known = $state.raw<Command[]>([]), chosen = $state(0), closed = $state(""), caret = $state(0);
  let typed = $derived(/^[/$][^\s]*$/.test(text.slice(0, caret)) && !/\S/.test(text.slice(caret).match(/^\S*/)![0]) ? text.slice(1, caret).toLowerCase() : null);
  let fits = $derived.by(() => {
    if (typed === null || closed === text) return [];
    const at = (c: Command) => c.name.toLowerCase().indexOf(typed!, 1);
    return known.filter((c) => at(c) > 0 && c.name !== text.trimEnd()).sort((a, b) => Math.min(at(a), 2) - Math.min(at(b), 2)).slice(0, 40);
  });
  $effect(() => {
    if (typed === null || !m || !who || !where) return;
    const place = [m.id, who.id, where] as const, online = m.online;
    let on = true;
    untrack(() => { if (online) commandsOf(...place, (x) => { known = x; }).then((x) => { if (on && x.length) known = x; }); });
    return () => { on = false; };
  });
  $effect(() => { typed; chosen = 0; });
  $effect(() => { document.getElementById(`command${chosen}`)?.scrollIntoView({ block: "nearest" }); });
  function take(c: Command) {
    text = c.name + " " + text.slice(caret).trimStart();
    caret = c.name.length + 1;
    input?.focus();
    tick().then(() => input?.setSelectionRange(caret, caret));
  }
  const moved = () => { caret = input?.selectionStart ?? 0; };

  // Back with a text in the box: it says so first (on a phone it comes by accident). The text itself is kept in any case.
  let warned = $state(false), leaving = 0;
  $effect(() => { text; untrack(() => { warned = false; }); });
  backCloses(() => matchMedia("(max-width: 860px)").matches && !!text.trim() && !warned, () => {
    warned = true;
    show(t("exitAgain"));
    clearTimeout(leaving);
    leaving = window.setTimeout(() => { warned = false; }, 4000);
  });
  onMount(() => () => clearTimeout(leaving));

  // Ready messages: beside an empty box in reach of one touch, all of them behind their button.
  let ready = $state(false);
  let near = $derived(!text.trim() && !files.length && !up && !works && !!who && !!m ? live.ready : []);
  backCloses(() => ready, () => { ready = false; });
  let used = 0;
  function use(x: string) {
    if (Date.now() - used < 1000) return;  // a double touch is one
    used = Date.now();
    ready = false;
    const empty = !text.trim() && !files.length && !up;
    text = empty ? x : `${text.trimEnd()}\n${x}`;
    if (empty && x.length <= 80 && !x.includes("\n") && !works) send(); else input?.focus();
  }

  let sheet = $state(false), begins = $derived(!session && !place);
  backCloses(() => sheet, () => { sheet = false; });
  let said = $derived((session && own.model === undefined && own.effort === undefined && worksWith(session, who)) || [...(begins ? [who?.name, m?.folders.find((f) => f.path === where)?.name] : []), models.find((x) => x.id === model)?.name ?? model, effort, begins && !danger && modes.find((x) => x.id === mode)?.name].filter(Boolean).join(" · ") || t("agent.choices"));

  function setMode(e: Event & { currentTarget: HTMLSelectElement }) {
    const want = e.currentTarget.value;
    if (modes.find((x) => x.id === want)?.danger && !confirm(t("agent.skipSure", { name: m?.name ?? "" }))) { e.currentTarget.value = mode; return; }
    own.mode = want;
  }
  // One that arrives after the user went to another session waits in the box of the one it was given to; that box may be open again by then.
  let gone = false;
  onMount(() => {
    const later = (e: Event) => { const x = (e as CustomEvent).detail; if (x.to === FILES) files.push(x.file); };
    window.addEventListener("agentFile", later);
    return () => { gone = true; window.removeEventListener("agentFile", later); };
  });
  function arrived(file: { name: string; sha: string; size: number }) {
    if (!gone) { files.push(file); return; }
    set(FILES, JSON.stringify([...kept(), file]));
    window.dispatchEvent(new CustomEvent("agentFile", { detail: { to: FILES, file } }));
  }
  /** The ones that did not arrive. */
  async function add(list: Iterable<File>): Promise<File[]> {
    const left: File[] = [];
    for (const f of [...list]) {
      if (f.size > MAX) { show(t("agent.tooBig", { name: f.name }), "error"); left.push(f); continue; }
      up++;
      try {
        // Its hash is made here and signed with the message: the computer takes only this file.
        const sha = [...new Uint8Array(await crypto.subtle.digest("SHA-256", await f.arrayBuffer()))].map((x) => x.toString(16).padStart(2, "0")).join("");
        await sendFile(f, sha);
        arrived({ name: f.name || "file", sha, size: f.size });
      } catch (e) { show(errorText(e), "error"); left.push(f); }
      up--;
    }
    return left;
  }
  function paste(e: ClipboardEvent) {
    const got = [...(e.clipboardData?.files ?? [])];
    if (got.length) { e.preventDefault(); add(got); }
  }
  // While it works a message reaches it with its next step, as in a terminal. Not a command of the agent ("/compact"): that is a turn of its own.
  async function send() {
    const now = works && !text.trimStart().startsWith("/");
    if (!m || !who || busy || up || (!text.trim() && !files.length)) return;
    busy = true;
    const to = id || newId(), was = text, with_ = files.length, fresh = !session && !live.out.some((x) => x.session === id) && !m.orders.some((x) => x.session === id);
    try {
      const sent = await order(m.id, "send", { session: to, text, files: $state.snapshot(files), model, effort, mode, ...(now ? { now: true } : {}), ...(!session ? { new: { agent: who.id, cwd: where } } : {}) });
      if (!sent) return;
      onSent();
      if (fresh) { last = { ...last, machine: m.id, agent: who.id, cwd: where }; }
      last = { ...last, [`${who.id}.model`]: model, [`${who.id}.effort`]: effort, [`${who.id}.mode`]: mode };
      set(LAST(), JSON.stringify(last));
      if (text === was) text = "";
      files.splice(0, with_);
      if (!text) remove(TEXT);  // now: the box goes when the new session opens
      if (!files.length) remove(FILES);
      if (!id) go("agent", to);
    } catch (e) { show(errorText(e), "error"); } finally { busy = false; }
  }
  // Enter sends where there is a keyboard; on a phone it is a new line, the button sends.
  const keys = (e: KeyboardEvent) => {
    if (e.isComposing) return;
    if (fits.length) {
      const step = ({ ArrowDown: 1, ArrowUp: -1 } as Record<string, number>)[e.key];
      if (step) { e.preventDefault(); chosen = (chosen + step + fits.length) % fits.length; return; }
      if (e.key === "Tab" || (e.key === "Enter" && !e.ctrlKey && !e.metaKey && matchMedia("(pointer: fine)").matches)) { e.preventDefault(); take(fits[chosen]); return; }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closed = text; return; }
    }
    if (e.key === "Enter" && !e.shiftKey && (e.ctrlKey || e.metaKey || matchMedia("(pointer: fine)").matches)) { e.preventDefault(); send(); }
  };
</script>

{#snippet choices()}
  {#if !session && !place}
    <label>{t("agent.machine")}<select value={m?.id} onchange={(e) => { at = e.currentTarget.value; own = {}; }}>{#each machines as x (x.id)}<option value={x.id}>{x.name}{x.online ? "" : ` (${t("agent.off")})`}</option>{/each}</select></label>
    <label>{t("agent.agent")}<select value={who?.id} onchange={(e) => { agent = e.currentTarget.value; own = {}; }}>{#each m?.agents ?? [] as a (a.id)}<option value={a.id}>{a.name}</option>{/each}</select></label>
    <label>{t("agent.folder")}<select title={where} value={where} onchange={(e) => { cwd = e.currentTarget.value; }}>{#each m?.folders ?? [] as f (f.path)}<option value={f.path}>{f.name}</option>{/each}</select></label>
  {:else}<p class="about"><b>{nameOf(m, session?.agent ?? place?.agent)} · {base(where)}</b><br /><span class="muted small">{where} · {m?.name ?? ""}</span></p>{/if}
  {#if models.length}<label>{t("agent.model")}<select value={model} onchange={(e) => { own.model = e.currentTarget.value; }}><option value="">{t("agent.own")}{who?.own ? ` (${who.own})` : ""}</option>{#if model && !models.some((x) => x.id === model)}<option value={model}>{model}</option>{/if}{#each models as x (x.id)}<option value={x.id}>{x.name}</option>{/each}</select></label>{/if}
  {#if efforts.length}<label>{t("agent.effort")}<select value={effort} onchange={(e) => { own.effort = e.currentTarget.value; }}><option value="">{t("agent.own")}</option>{#each efforts as x}<option value={x}>{x}</option>{/each}</select></label>{/if}
  {#if modes.length}<label class="mode">{t("agent.mode")}<select value={mode} onchange={setMode}><option value="">{t("agent.own")}</option>{#each modes as x (x.id)}<option value={x.id}>{x.name}</option>{/each}</select></label>{/if}
  {#if m?.online && who && where}<Limits machine={m.id} agent={who.id} cwd={where} tells={!!who.limits} name={who.name} />{/if}
{/snippet}

<svelte:window onresize={fit} onkeydown={(e) => { if (e.key === "Escape") sheet = ready = false; }} />
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="composer" class:danger ondragover={(e) => { if (e.dataTransfer?.types.includes("Files")) e.preventDefault(); }} ondrop={(e) => { if (e.dataTransfer?.files.length) { e.preventDefault(); add(e.dataTransfer.files); } }}>
  {#if fits.length}
    <ul class="commands" role="listbox" id="commands" aria-label={t("agent.commands")}>
      {#each fits as c, n (c.name)}<li role="option" id="command{n}" aria-selected={n === chosen}><button tabindex="-1" class:on={n === chosen} onpointerdown={(e) => e.preventDefault()} onclick={() => take(c)}><b>{c.name}</b> <span class="muted small">{c.about}</span></button></li>{/each}
    </ul>
  {/if}
  {#if m && !m.online}<p class="muted small">{t("agent.offNote", { name: m.name })}</p>{/if}
  {#if m && !m.agents.length}<p class="muted small">{t("agent.noAgents", { name: m.name })}</p>{/if}
  {#if near.length}<div class="near">{#each near as x (x)}<button class="chip" title={x} disabled={busy} onclick={() => use(x)}>{x.length > 80 || x.includes("\n") ? x.slice(0, 40).split("\n")[0] + " …" : x}</button>{/each}</div>{/if}
  {#if files.length || up}<div class="with"><Pictures {files} onRemove={(n) => files.splice(n, 1)} />{#if up}<span class="muted small">{t("agent.uploading")}</span>{/if}</div>{/if}
  <textarea rows="1" bind:this={input} bind:value={text} onkeydown={keys} onkeyup={moved} onclick={moved} oninput={moved} onpaste={paste} maxlength="200000" placeholder={t("agent.write", { name: nameOf(m, who?.id) })} aria-label={t("agent.write", { name: nameOf(m, who?.id) })}></textarea>
  {#if session?.state === "asks" && (text.trim() || files.length)}<p class="muted small" role="status">{t("agent.asksNote")}</p>{/if}
  <div class="line">
    <button class="iconBtn round" title={t("agent.attach")} aria-label={t("agent.attach")} disabled={nav.offline} onclick={() => chooser?.click()}><svg viewBox="0 0 24 24" width="21" height="21"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg></button>
    <input type="file" multiple hidden bind:this={chooser} onchange={(e) => { add(e.currentTarget.files ?? []); e.currentTarget.value = ""; }} />
    {#if who}<button class="set" aria-expanded={sheet} title={t("agent.choices")} onclick={() => (sheet = !sheet)}>{said}</button>{/if}
    <button class="iconBtn round" title={t("agent.ready")} aria-label={t("agent.ready")} aria-expanded={ready} onclick={() => { ready = !ready; sheet = false; }}><svg viewBox="0 0 24 24" width="20" height="20"><path d="M13 3L5 14h6l-1 7 8-11h-6z" stroke="currentColor" stroke-width="1.7" fill="none" stroke-linejoin="round"/></svg></button>
    {#if danger}<span class="tag error">{t("agent.skips")}</span>{/if}
    <span class="grow"></span>
    {#if works}<button class="round stop" title={t(stopping ? "agent.stopping" : "agent.stop")} aria-label={t(stopping ? "agent.stopping" : "agent.stop")} disabled={stopping} onclick={() => order(machine!.id, "stop", { session: session!.id, turn })}><svg viewBox="0 0 24 24" width="20" height="20"><rect x="6" y="6" width="12" height="12" rx="2.5" fill="currentColor"/></svg></button>{/if}
    {#if !works || text.trim() || files.length}<button class="round send" title={t(works && who?.now ? "agent.sendKeys" : "agent.send")} aria-label={t("agent.send")} disabled={!who || busy || !!up || (!text.trim() && !files.length)} onpointerdown={(e) => e.preventDefault()} onclick={() => send()}><svg viewBox="0 0 24 24" width="21" height="21"><path d="M12 19V5M6 11l6-6 6 6" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>{/if}
  </div>
  {#if ready}
    <button class="scrim" aria-label={t("close")} onclick={() => (ready = false)}></button>
    <div class="sheet" role="dialog" aria-label={t("agent.ready")}><Ready {text} {use} /></div>
  {/if}
  {#if sheet}
    <button class="scrim" aria-label={t("close")} onclick={() => (sheet = false)}></button>
    <div class="sheet" role="dialog" aria-label={t("agent.choices")}>{@render choices()}<p class="muted small">{t("agent.choicesNote")}</p></div>
  {/if}
</div>

<style>
  .composer { position: relative; border: 1px solid var(--c-border); border-radius: var(--cornerXL); padding: 0.35rem 0.4rem; background: var(--c-bgAlt); }
  .composer:focus-within { border-color: var(--c-primary); }
  .composer.danger { border-color: var(--c-danger); }
  p { margin: 0.1rem 0.4rem 0.3rem; }
  textarea { display: block; width: 100%; min-height: 0; border: none; background: none; resize: none; padding: 7px 0.6rem; line-height: 1.45; overflow-y: auto; }
  textarea:focus { box-shadow: none; }
  .near { display: flex; gap: 0.4rem; overflow-x: auto; scrollbar-width: none; padding: 0.15rem 0.3rem 0.25rem; }
  .chip { flex-shrink: 0; max-width: 80vw; background: var(--c-bg); border: 1px solid var(--c-border); border-radius: var(--cornerRound); padding: 0.35rem 0.75rem; font-size: 0.82rem; cursor: pointer; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .chip:hover { border-color: var(--c-primary); }
  .with { padding: 0.2rem 0.3rem; }
  .line { display: flex; align-items: center; gap: 0.35rem; }
  .round { flex-shrink: 0; display: inline-grid; place-items: center; width: 2.3rem; height: 2.3rem; padding: 0; border: none; border-radius: 50%; cursor: pointer; }
  .send { background: var(--c-primary); color: var(--c-onPrimary); } .send:hover { background: var(--c-primaryHover); }
  .stop { background: var(--c-primarySoft); color: var(--c-primaryText); }
  .round:disabled { opacity: 0.45; cursor: default; }
  .set { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; background: none; border: none; border-radius: var(--cornerRound); padding: 0.3rem 0.6rem; font-size: 0.82rem; color: var(--c-textMuted); cursor: pointer; }
  .set:hover { background: var(--c-primarySoft); color: var(--c-text); }
  @media (pointer: coarse) { .round { width: 44px; height: 44px; } .set { min-height: 44px; } }
  label { display: grid; gap: 0.15rem; min-width: 0; font-size: 0.75rem; color: var(--c-textMuted); }
  label select { padding: 0.35rem 0.5rem; font-size: 0.86rem; color: var(--c-text); text-overflow: ellipsis; }
  .danger .mode select { border-color: var(--c-danger); color: var(--c-danger); }
  .sheet { position: absolute; z-index: 41; left: 0; bottom: calc(100% + 0.4rem); width: min(24rem, 100%); max-height: 60vh; overflow-y: auto; display: grid; gap: 0.6rem; padding: 0.9rem; background: var(--c-bg); border: 1px solid var(--c-border); border-radius: var(--cornerXL); box-shadow: 0 8px 28px var(--c-shadow); }
  .about { margin: 0; grid-column: 1 / -1; overflow-wrap: anywhere; }
  .scrim { position: fixed; inset: 0; z-index: 40; background: none; border: none; }
  .commands { position: absolute; z-index: 41; left: 0; right: 0; bottom: calc(100% + 0.4rem); max-height: min(17rem, 40vh); overflow-y: auto; list-style: none; margin: 0; padding: 0.3rem; background: var(--c-bg); border: 1px solid var(--c-border); border-radius: var(--cornerXL); box-shadow: 0 8px 28px var(--c-shadow); }
  .commands button { display: block; width: 100%; text-align: left; background: none; border: none; border-radius: var(--cornerS); padding: 0.45rem 0.6rem; cursor: pointer; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .commands .on, .commands button:hover { background: var(--c-primarySoft); }
  @media (max-width: 860px), (max-height: 560px) {
    .scrim { background: rgba(0, 0, 0, 0.3); }
    .sheet { position: fixed; left: 0; right: 0; bottom: 0; width: auto; max-height: 92vh; border-radius: var(--cornerXL) var(--cornerXL) 0 0; padding: 1.1rem 1rem 1.3rem; grid-template-columns: repeat(auto-fit, minmax(min(15rem, 100%), 1fr)); }
    .sheet select { min-height: 44px; }
  }
</style>
