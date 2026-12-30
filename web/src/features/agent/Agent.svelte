<script lang="ts">
  // The agents of the user's computers: the open session with the text box below, the list of sessions at the right edge (on a phone a drawer from the left).
  import { watchTop } from "../../lib/top";
  import { onMount, untrack } from "svelte";
  import { errorText, when } from "../../lib/i18n";
  import { recall, remember } from "../../lib/settings.svelte";
  import { show } from "../../lib/toast.svelte";
  import { t } from "../../lib/i18n";
  import { backCloses, go, nav } from "../../lib/nav.svelte";
  import { changedIn, waitingOf } from "./chat";
  import Changes from "./Changes.svelte";
  import Composer from "./Composer.svelte";
  import Items from "./Items.svelte";
  import List from "./List.svelte";
  import { opensWith } from "./sessions";
  import { get, ours, set } from "../../lib/browser";
  import { ownDrawer } from "../../lib/swipe";
  import { aside, fitting, LEAST, MOST, Width, WIDTH } from "../../lib/aside.svelte";
  import Past from "./Past.svelte";
  import Pictures from "./Pictures.svelte";
  import { Place } from "./place.svelte";
  import { follow, forgetOut, known, leave, live, onVisible, open, order, takeBack, wholeOf, type Machine, type Session } from "./live.svelte";

  let list = $state(false), box: HTMLElement | undefined = $state(), put = $state<{ text: string; files: any[] } | null>(null), missing = $state(false), root: HTMLElement | undefined = $state(), top = $state(0);
  // On a phone the screen without an address opens what was open last; "new" is a new session there.
  const narrow = matchMedia("(max-width: 860px)");
  let phone = $state(narrow.matches), id = $derived(nav.arg === "new" ? "" : nav.arg), byItself = $state("");
  let beside = $state(recall("agentList") !== "0"), drawer: HTMLElement | undefined = $state(), pulled = $state<number | null>(null);
  const fresh = () => go("agent", phone ? "new" : "");
  $effect(() => {
    aside.now = phone ? null : { name: t("agent.sessions"), open: beside, turn: () => { beside = !beside; remember("agentList", beside ? "1" : "0"); } };
    return () => { aside.now = null; };
  });
  // Its width: the edge is pulled or moved with the arrows, a double click gives the first one back.
  const wide = new Width("agentListWidth");
  let inner = $state(innerWidth), pulls = $state(false), listW = $derived(fitting(wide.at, inner));
  function grab(e: PointerEvent) { if (e.button) return; e.preventDefault(); (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); pulls = true; }
  function drag(e: PointerEvent) { if (pulls) wide.put(drawer!.getBoundingClientRect().right - e.clientX); }
  function drop() { if (pulls) { pulls = false; wide.keep(); } }
  function edgeKeys(e: KeyboardEvent) {
    const to = e.key === "ArrowLeft" ? listW + 20 : e.key === "ArrowRight" ? listW - 20 : e.key === "Home" ? LEAST : e.key === "End" ? MOST : e.key === "Enter" ? WIDTH : 0;
    if (to) { e.preventDefault(); wide.put(to); wide.keep(); }
  }
  const pull = { open: () => list, usable: () => phone, pull: (part: number | null) => { pulled = part; }, done: (now: boolean) => { list = now; }, width: () => drawer?.offsetWidth ?? 300 };
  let one = $derived(id ? known(id) : undefined);
  let orders = $derived(live.machines.flatMap((m) => m.orders.map((o) => ({ ...o, machine: m.id }))));
  // A new one that its computer has not taken yet: known only by its first message.
  let begun = $derived([...orders, ...live.out].filter((o, n, all) => o.kind === "send" && o.new && !known(o.session) && all.findIndex((x) => x.session === o.session) === n));
  let first = $derived(begun.find((o) => o.session === id));
  const LAST = ours("agentOpen"), there = (x: string) => !!known(x) || live.expects === x || begun.some((o) => o.session === x);
  $effect.pre(() => {
    if (nav.arg || !phone) { if (nav.arg !== byItself) byItself = ""; set(LAST, nav.arg || "new"); return; }
    untrack(() => { const to = opensWith(get(LAST), live.known, there); byItself = to; go("agent", to); });
  });
  $effect(() => {  // it was deleted meanwhile: a new one
    if (!byItself || byItself !== id || !live.known) return;
    const gone = opensWith(id, true, there) === "new";
    untrack(() => { byItself = ""; if (gone) fresh(); });
  });
  let machine = $derived(one?.machine ?? live.machines.find((m) => m.id === first?.machine));
  let waits = $derived(id ? waitingOf(id, live.out, orders, one?.session.queue ?? [], open.items) : []);
  let works = $derived(["running", "asks"].includes(one?.session.state ?? ""));
  let approved = $derived(live.machines.some((m) => m.approved));
  const agentOf = (m: Machine | undefined, id: string | undefined) => m?.agents.find((a) => a.id === id);
  const nameOf = (m: Machine | undefined, id: string | undefined) => agentOf(m, id)?.name ?? ({ claude: "Claude", codex: "Codex", agy: "Antigravity" } as Record<string, string>)[id ?? ""] ?? id ?? "";
  const danger = (m: Machine | undefined, s: Session) => !!agentOf(m, s.agent)?.modes?.find((x) => x.id === s.mode)?.danger;

  onMount(() => ownDrawer(pull));
  onMount(() => {
    document.addEventListener("visibilitychange", onVisible);
    const width = () => { if (narrow.matches && !nav.arg) go("agent", "new"); phone = narrow.matches; list = false; };
    narrow.addEventListener("change", width);
    return () => { narrow.removeEventListener("change", width); document.removeEventListener("visibilitychange", onVisible); leave(); };
  });
  $effect(() => { const now = id, off = nav.offline; untrack(() => { if (!off || open.id !== now) follow(now); }); });
  const place = new Place(), loading = () => open.id !== id || open.loading;
  $effect(() => { const now = id, at = box; if (at) return untrack(() => place.watch(at, now, loading)); });
  $effect(() => { open.items; waits.length; open.loading; if (box) place.settle(loading()); });
  let canNow = $derived(works && !!agentOf(machine, one?.session.agent)?.now), held = $derived(waits.filter((w) => w.held).length);
  const say = async (kind: string, more = {}) => { try { await order(one!.machine.id, kind, { session: one!.session.id, ...more }); } catch (e) { show(errorText(e), "error"); } };
  // Just begun or opened: its computer tells of it in a moment.
  $effect(() => {
    missing = false;
    if (!id || one || first || !live.known) return;
    const timer = setTimeout(() => { missing = true; }, live.expects === id ? 20_000 : 3000);
    return () => clearTimeout(timer);
  });
  $effect(() => {  // lines above (no connection) take room: the text box stays on the screen
    if (root) return watchTop(root, (y) => { top = y; });
  });
  const going = (kind: string, message = "") => [...(one?.machine.orders ?? []), ...live.out].some((o) => o.kind === kind && o.session === id && (!message || o.order === message));
  let turn = $derived([...open.items].reverse().find((x) => x.k === "user" && !x.now)?.order ?? "");
  let files = $derived(open.id === id ? changedIn(open.items) : []), filesOpen = $state(false);
  let asks = $derived(one?.session.state === "asks");
  $effect(() => { id; asks; filesOpen = false; });  // a question is never behind it
  backCloses(() => filesOpen, () => { filesOpen = false; });
  backCloses(() => list, () => { list = false; });

  function pick(to: string) { list = false; if (!to) fresh(); else if (to !== nav.arg) go("agent", to); }
  async function again(w: { id: string; text: string; where: string }) {
    const whole = wholeOf(w.id, w.text), begins = !one;
    await takeBack(id, w);
    if (begins) fresh();  // it never began: back to a new one
    put = whole;
  }
  async function toDevices() {
    go("settings");
    for (let n = 0; n < 30; n++) {
      await new Promise((done) => setTimeout(done, 100));
      document.getElementById("devices")?.scrollIntoView();
    }
  }
  let naming = $state<string | null>(null), renamed = $state("");
  $effect(() => { id; naming = null; });
  const focused = (el: HTMLInputElement) => { el.focus(); el.select(); };
  /** An empty name: it finds one by itself again. */
  async function rename() {
    const title = naming?.trim();
    naming = null;
    if (title === undefined || !one || title === one.session.title) return;
    renamed = title;
    await order(one.machine.id, "name", { session: one.session.id, title });
  }
  async function forget() {
    if (!one || !confirm(t("agent.forgetSure"))) return;
    await order(one.machine.id, "forget", { session: one.session.id });
    fresh();
  }
</script>

<svelte:window bind:innerWidth={inner} onkeydown={(e) => { if (e.key === "Escape") { if (list) list = false; else filesOpen = false; } }} />

<div class="agent" class:noList={!beside} class:pulls bind:this={root} style="--listW: {listW}px{top ? `; --top: ${top}px` : ""}">
  <aside bind:this={drawer} class:open={list} class:pulled={pulled !== null} style={pulled === null ? "" : `transform: translateX(${(pulled - 1) * 100}%)`}><List current={id} {begun} {pick} {nameOf} /></aside>
  {#if !phone && beside}<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
    <div class="edgeOf" role="separator" aria-orientation="vertical" tabindex="0" aria-label={t("agent.listWidth")} title={t("agent.listWidthHow")} aria-valuenow={listW} aria-valuemin={LEAST} aria-valuemax={MOST}
      onpointerdown={grab} onpointermove={drag} onpointerup={drop} onpointercancel={drop} ondblclick={() => { wide.put(WIDTH); wide.keep(); }} onkeydown={edgeKeys}></div>{/if}
  {#if list || pulled !== null}<button class="shade" aria-label={t("close")} onclick={() => (list = false)}></button>{/if}

  <section class="chat">
    <header>
      {#if phone}<button class="iconBtn lists" aria-label={t("agent.sessions")} onclick={() => (list = true)}>
        <svg viewBox="0 0 24 24" width="21" height="21"><path d="M4 5h16v14H4zM9.5 5v14" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round"/></svg></button>{/if}
      {#if one}<span class="dot" class:up={one.machine.online} role="img" title={`${one.machine.name}: ${t(one.machine.online ? "agent.on" : "agent.off")}`} aria-label={t(one.machine.online ? "agent.on" : "agent.off")}></span>{/if}
      <div class="grow">{#if naming !== null}<input class="name" maxlength="80" bind:value={naming} aria-label={t("agent.rename")} use:focused onblur={rename} onkeydown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); else if (e.key === "Escape") { e.stopPropagation(); naming = null; } }} />
        {:else if one}<h1><button title={t("agent.rename")} onclick={() => (naming = one?.session.title ?? "")}>{going("name") && renamed || one.session.title || t("agent.new")}</button></h1>
        {:else}<h1>{first?.text || t(id ? "panel.agent" : "agent.new")}</h1>{/if}
        </div>
      {#if one && danger(one.machine, one.session)}<span class="tag error">{t("agent.skips")}</span>{/if}
      {#if files.length}<button class="btn small ghost count" class:active={filesOpen} aria-expanded={filesOpen} title={t("agent.changed", { n: files.length })} aria-label={t("agent.changed", { n: files.length })} onclick={() => (filesOpen = !filesOpen)}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M6 3h8l4 4v14H6zM12 9v6M9 12h6M9 18h6" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>{files.length}</button>{/if}
      {#if one && !works}<button class="iconBtn" title={t("agent.forget")} aria-label={t("agent.forget")} onclick={forget}><svg viewBox="0 0 24 24" width="19" height="19"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>{/if}
    </header>

    {#if filesOpen}<div class="allFiles"><h2>{t("agent.changed", { n: files.length })}</h2><p class="muted small">{t("agent.changedNote")}</p><Changes {files} /></div>{/if}
    <div class="flow" class:gone={filesOpen} class:follows={place.end} bind:this={box}><div>
      {#if live.error}<p class="muted">{live.error}</p>{/if}
      {#if !live.known}<p class="muted">{t(nav.offline ? "agent.offline" : "loading")}</p>
      {:else if !live.machines.length}
        <div class="hint"><p>{t("agent.noMachines")}</p><pre>brain feature on agent
brain connect {location.origin}
brain device add</pre><p>{t("agent.noMachinesMore")}</p></div>
      {:else if !id}
        {#if !approved}{#each live.machines as m (m.id)}<div class="hint"><p>{t("agent.notApproved", { name: m.name })} <button class="btn small ghost" onclick={toDevices}>{t("agent.toDevices")}</button></p></div>{/each}
        {:else}<p class="big muted">{t("agent.empty")}</p><Past onOpen={pick} {nameOf} />{/if}
      {:else}
        {#if open.loading && one}<p class="muted small">{t("agent.loading")}</p>{/if}
        {#if one}<Items items={open.items} machine={one.machine} session={one.session} />
        {:else if missing}<p class="muted">{t("agent.gone")} <button class="btn small ghost" onclick={() => pick("")}>{t("agent.new")}</button></p>
        {:else if !first}<p class="muted small">{t("agent.loading")}</p>{/if}
        {#each waits as w (w.id)}
          <div class="mine waits">{#if w.with?.length}<Pictures files={w.with} />{/if}{#if w.text}<div class="text">{w.auto ? t("agent.auto") : w.text}{!w.auto && w.text.length === 300 ? "…" : ""}</div>{/if}
            <div class="small muted">{w.refused ? t("agent.failed", { e: t("error." + w.refused) }) : w.from && !w.held ? t("agent.waits.from", { at: when(w.from) }) : t(w.held ? "agent.waits.held" : "agent.waits." + w.where)}
              {#if canNow && w.where === "machine" && !w.refused}<button class="btn small ghost" disabled={going("now", w.id)} onclick={() => say("now", { order: w.id })}>{t("agent.now")}</button>{/if}
              {#if w.refused || w.where !== "server" || !w.given || !machine?.online}<button class="link" onclick={() => (w.refused ? again(w) : takeBack(id, w))}>{t(w.refused ? "agent.again" : "agent.takeBack")}</button>{/if}</div></div>
        {/each}
        {#if held && !works && one?.machine.approved}<p class="held small" role="status">{t("agent.held", { n: held })} <button class="btn small" disabled={going("goOn")} onclick={() => say("goOn", { orders: waits.filter((w) => w.held).map((w) => w.id) })}>{t("agent.goOn")}</button></p>{/if}
      {/if}
    </div></div>
    <div class="edge">{#if !place.end && open.items.length}<button class="toEnd" aria-label={t("agent.toEnd")} title={t("agent.toEnd")} onpointerdown={(e) => e.preventDefault()} onmousedown={(e) => e.preventDefault()} onclick={() => place.toEnd()}>
      <svg viewBox="0 0 24 24" width="18" height="18"><path d="M12 5v14M6 13l6 6 6-6" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>{/if}</div>
    {#if live.known && (one ? one.machine.approved : approved && (!id || first))}
      {#key id}<Composer session={one?.session} machine={machine} place={one ? undefined : first?.new} id={id} {works} {turn} bind:put {nameOf} onSent={() => { filesOpen = false; place.toEnd(); }} />{/key}
    {:else if one && !one.machine.approved}
      <p class="hint small">{t("agent.notApproved", { name: one.machine.name })} <button class="btn small ghost" onclick={toDevices}>{t("agent.toDevices")}</button></p>
    {/if}
  </section>
</div>

<style>
  .agent { position: relative; display: grid; grid-template-columns: minmax(0, 1fr) var(--listW); height: calc(var(--viewH, 100dvh) - var(--top, 57px)); min-height: 320px; }
  aside { grid-area: 1 / 2; overflow-y: auto; border-left: 1px solid var(--c-divider); padding: 1rem 0.7rem; }
  .edgeOf { position: absolute; z-index: 2; top: 0; bottom: 0; right: calc(var(--listW) - 5px); width: 9px; cursor: col-resize; touch-action: none; }
  .edgeOf::after { content: ""; position: absolute; inset: 0 4px 0 3px; transition: background 0.15s; } .edgeOf:hover::after, .edgeOf:focus-visible::after, .pulls .edgeOf::after { background: var(--c-primary); }
  .edgeOf:focus-visible { outline: none; } .pulls { cursor: col-resize; user-select: none; }
  .chat { grid-area: 1 / 1; display: flex; flex-direction: column; min-height: 0; min-width: 0; position: relative; width: 100%; max-width: calc(62rem + 2 * var(--gap)); margin-inline: auto;
    --gap: clamp(1rem, 3vw, 2.4rem); padding: 0.9rem var(--gap) 1rem; }
  header { display: flex; align-items: center; gap: 0.5rem; min-height: 40px; padding-bottom: 0.15rem; border-bottom: 1px solid var(--c-divider); }
  header h1 button { background: none; border: none; padding: 0; font: inherit; color: inherit; cursor: pointer; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; display: block; text-align: left; }
  .name { width: 100%; padding: 0.25rem 0.5rem; font-weight: 600; }
  header h1 { font-size: 1.02rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .grow { min-width: 0; }
  .noList { grid-template-columns: minmax(0, 1fr); } .noList aside { display: none; }
  .dot { flex: 0 0 auto; width: 0.55rem; height: 0.55rem; border-radius: 50%; background: var(--c-textMuted); } .dot.up { background: var(--c-success); }
  .flow { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0.8rem 0.2rem; }
  .allFiles { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0.8rem 0.2rem; } .allFiles h2 { font-size: 1rem; margin: 0 0 0.2rem; }
  .flow.gone { display: none; }
  .count { display: inline-flex; align-items: center; gap: 0.3rem; } .count.active { color: var(--c-primaryText); border-color: currentColor; }
  .big { font-size: 1.25rem; text-align: center; margin: 12vh 0 1.5rem; }
  .hint { border: 1px solid var(--c-divider); border-radius: var(--cornerL); padding: 0.6rem 0.9rem; margin: 0.5rem 0; background: var(--c-bgAlt); }
  .hint pre { overflow-x: auto; }
  .waits { opacity: 0.75; }
  .mine { margin: 0.8rem 0 0.8rem auto; max-width: 85%; width: fit-content; }
  .mine .text { background: var(--c-primarySoft); border-radius: var(--cornerXL); padding: 0.55rem 0.85rem; white-space: pre-wrap; overflow-wrap: anywhere; }
  .link { background: none; border: none; color: var(--c-primaryText); cursor: pointer; padding: 0.2rem 0.3rem; text-decoration: underline; }
  .follows { overflow-anchor: none; }
  .edge { position: relative; height: 0; }  /* right above the text box, however high that is */
  .toEnd { position: absolute; right: 0.4rem; bottom: 0.5rem; width: 38px; height: 38px; display: grid; place-items: center; padding: 0; border-radius: var(--corner); cursor: pointer; color: var(--c-textMuted);
    border: 1px solid var(--c-divider); background: color-mix(in srgb, var(--c-bgAlt) 55%, transparent); backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px); transition: color 0.15s, background 0.15s; }
  .toEnd:hover, .toEnd:active { color: var(--c-text); background: color-mix(in srgb, var(--c-bgAlt) 85%, transparent); }
  .held { display: flex; align-items: center; justify-content: flex-end; gap: 0.6rem; margin: 0.4rem 0; }
  .shade { display: none; }
  @media (max-width: 860px) {
    .chat { padding: 0; }
    .agent { grid-template-columns: minmax(0, 1fr); height: calc(var(--viewH, 100dvh) - var(--top, 67px) - var(--bottomH, 0px) - 0.4rem); }
    .noList aside { display: block; }
    aside.pulled { transition: none; visibility: visible; box-shadow: 4px 0 24px var(--c-shadow); }
    aside { border: none; border-right: 1px solid var(--c-divider); position: fixed; top: var(--headH, 57px); left: 0; bottom: 0; width: min(300px, 86vw); z-index: 31; background: var(--c-bg); padding: 0.8rem 0.7rem 5rem; overscroll-behavior: contain; touch-action: pan-y pinch-zoom; transform: translateX(-105%); transition: transform 0.2s; visibility: hidden; }
    aside.open { transform: none; visibility: visible; box-shadow: 4px 0 24px var(--c-shadow); }
    .shade { display: block; position: fixed; inset: var(--headH, 57px) 0 0; z-index: 29; background: rgba(0, 0, 0, 0.3); border: none; }
    .mine { max-width: 92%; }
  }
</style>
