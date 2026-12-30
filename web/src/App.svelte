<script lang="ts">
  import { onMount } from "svelte";
  import { api, onNoAnswer, onOther, setCsrf, uploading } from "./lib/api";
  import { isOther, onlyHere, setBrain } from "./lib/browser";
  import { t, errorText, when } from "./lib/i18n";
  import { remember, recall, settings } from "./lib/settings.svelte";
  import { nav, go, fromHash, firstStep, backCloses } from "./lib/nav.svelte";
  import { backPressed } from "./lib/layers";
  import { landed } from "./lib/steps";
  import { keyboard, watchKeyboard } from "./lib/keyboard.svelte";
  import { aside } from "./lib/aside.svelte";
  import { clicked, unplayed } from "./lib/picture.svelte";
  import Picture from "./components/Picture.svelte";
  import { toast, show, act } from "./lib/toast.svelte";
  import { ApiError } from "./lib/api";
  import { flush, capture, hold, pending, sweepLine } from "./lib/queue";
  import { allKept, forgetEntry, free, keep, lookAround, tabLives } from "./lib/drafts";
  import { onStuck, resend, stuck } from "./lib/resend";
  import { SHOWN } from "./lib/load.svelte";
  import * as offline from "./lib/offline";
  import { asked } from "./lib/asked";
  import { follow } from "./lib/follow";
  import { hand } from "./lib/hand.svelte";
  import { takeShared } from "./lib/share";
  import { FEATURES, startFeatures } from "./lib/features";
  import Overview from "./views/Overview.svelte";
  import Plans from "./views/Plans.svelte";
  import Tasks from "./views/Tasks.svelte";
  import Notes from "./views/Notes.svelte";
  import Capture from "./views/Capture.svelte";
  import Review from "./views/Review.svelte";
  import Search from "./views/Search.svelte";
  import Sessions from "./views/Sessions.svelte";
  import Sync from "./views/Sync.svelte";
  import Usage from "./views/Usage.svelte";
  import Files from "./views/Files.svelte";
  import Memory from "./views/Memory.svelte";
  import Graph from "./views/Graph.svelte";
  import Settings from "./views/Settings.svelte";
  import Trash from "./views/Trash.svelte";
  import Off from "./views/Off.svelte";
  import { swipe } from "./lib/swipe";
  import { head, toTop, watchHead } from "./lib/head.svelte";
  import { aloud, hush } from "./lib/aloud.svelte";

  const VIEWS: Record<string, any> = { overview: Overview, plans: Plans, tasks: Tasks, notes: Notes, capture: Capture, review: Review,
    search: Search, sessions: Sessions, sync: Sync, usage: Usage, files: Files, memory: Memory, graph: Graph,
    trash: Trash, settings: Settings, ...Object.fromEntries(FEATURES.filter((f) => f.view).map((f) => [f.panel, f.view])) };
  const ICONS: Record<string, string> = { overview: "M3 12l9-8 9 8M5 10v10h14V10", plans: "M5 6h14v14H5zM5 10h14M9 3v4M15 3v4",
    tasks: "M4 6h2M9 6h11M4 12h2M9 12h11M4 18h2M9 18h11",
    notes: "M6 3h9l4 4v14H6zM14 3v5h5", capture: "M12 5v14M5 12h14", review: "M4 4h16v12H8l-4 4z",
    search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5", sessions: "M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z",
    sync: "M4 12a8 8 0 0 1 14-5l2 2M20 12a8 8 0 0 1-14 5l-2-2M18 4v5h-5M6 20v-5h5", usage: "M4 20V10M10 20V4M16 20v-7M22 20H2",
    files: "M3 7h6l2 2h10v11H3z", memory: "M12 3a6 6 0 0 0-6 6c0 2 1 3 2 4v4h8v-4c1-1 2-2 2-4a6 6 0 0 0-6-6zM9 21h6",
    graph: "M6 6a2 2 0 1 0 0 .01M18 8a2 2 0 1 0 0 .01M12 18a2 2 0 1 0 0 .01M7.6 7l8.6 1.4M7 7.8l4 8.4M17.2 9.8l-4.2 6.6",
    trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10 11v6M14 11v6",
    settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19 12a7 7 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7 7 0 0 0-2-1.2L14 3h-4l-.5 2.6a7 7 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6a7 7 0 0 0 0 2.4l-2 1.6 2 3.4 2.4-1a7 7 0 0 0 2 1.2L10 21h4l.5-2.6a7 7 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2z", ...Object.fromEntries(FEATURES.filter((f) => f.icon).map((f) => [f.panel, f.icon!])) };
  const MOBILE = ["agent", "plans", "tasks", "notes", "capture"];

  let error = $state("");
  let stopped = $state(false);
  let started = $state(false);  // the screen to begin with is chosen: from now on the open one is remembered
  let moreOpen = $state(false);
  // The real height of the header (it grows with large fonts) and of the menu at the bottom of a phone (none while the keyboard is open):
  // every sticky bar uses --headH, what fills the screen leaves room for both, so a page scrolls only when its content is longer.
  let headH = $state(0), bottomH = $state(0);
  $effect(() => { if (headH) document.documentElement.style.setProperty("--headH", `${head.hidden ? 0 : headH}px`); });
  // The menu on the left: on a wide screen it can be closed, this device remembers it.
  let side = $state(recall("side") !== "0");
  const wide = window.matchMedia("(min-width: 861px)");
  let wideNow = $state(wide.matches), floats = $derived(settings.floats && !wideNow);
  function menu() {
    if (!wide.matches) { moreOpen = !moreOpen; return; }
    side = !side;
    remember("side", side ? "1" : "0");
  }
  // On a phone a swipe to the right brings it too, following the finger.
  let sideEl: HTMLElement | undefined = $state(), pulled = $state<number | null>(null);
  const pull = { open: () => moreOpen, usable: () => !wide.matches && !settings.floats, pull: (part: number | null) => { pulled = part; }, done: (now: boolean) => { moreOpen = now; }, width: () => sideEl?.offsetWidth ?? 260 };
  $effect(() => { document.documentElement.style.setProperty("--bottomH", `${bottomH}px`); });
  const OWN = FEATURES.filter((f) => f.view).map((f) => f.panel);  // the switched-on parts come right after Overview
  let off = $derived((nav.status?.off ?? []).filter((p) => VIEWS[p]));  // they stay in the menu, pale; their screen says how they go on
  let panels = $derived([...(nav.status?.panels ?? []), ...off].filter((p) => VIEWS[p]).sort((a, b) => place(a) - place(b)));
  const place = (p: string) => (p === "overview" ? 0 : OWN.includes(p) ? 1 : 2);
  let View = $derived(off.includes(nav.panel) ? Off : VIEWS[nav.panel] ?? Overview);
  let brainTitle = $derived(nav.status?.title || "Brain");

  /** What this device keeps to read without a connection, when that is switched on (Settings). */
  function keepForLater() {
    if (nav.status?.mode === "server" && !nav.offline) offline.refresh(asked).catch(() => {});
  }

  // What waits in this browser goes out: at start, when the connection or the tab comes back, and every half minute.
  let stuckOnes = $state.raw(stuck());
  $effect(() => onStuck(() => { stuckOnes = stuck(); }));
  async function sendWaiting() {
    if (nav.offline && !(await connect())) return;
    await lookAround();
    for (const entry of allKept("quick:").filter(free)) {  // a quick note whose tab was closed too early
      const { name, draft } = entry;
      forgetEntry(entry);
      try { await capture({ id: draft.id, kind: "note", text: draft.text, note: "", target: draft.folder ?? "notes" }); }
      catch { keep(name, draft); }
    }
    const refused = () => pending().filter((x) => x.refused).length, before = refused();
    const n = await flush(), saved = await resend();
    keepForLater();  // after it: with what was just sent
    if (refused() > before) show(t("queue.refused"), "error");
    else if (n) show(t("capture.sent", { n }), "ok");
    else if (saved) show(t("drafts.sent", { n: saved }), "ok");
  }

  let triedAt = 0;
  async function connect(): Promise<boolean> {
    triedAt = Date.now();
    try {
      const status = await api.get("/api/status");
      if (isOther(status.brainId)) { location.reload(); return false; }
      setBrain(status.brainId);
      setCsrf(status.csrf);
      const { csrf: _csrf, user: _user, ...known } = status;
      remember("status", JSON.stringify(known));
      const was = nav.offline;
      nav.status = status; nav.offline = false; nav.kept = 0; error = ""; hold(false);
      offline.letGo();
      if (status.mode === "server") { offline.sweep(); startFeatures(status.panels, status.csrf); }
      if (was) window.dispatchEvent(new Event(SHOWN));
      return true;
    } catch (e) {
      let known = null;
      try { known = JSON.parse(recall("status") ?? "null"); } catch { /* old value */ }
      if (e instanceof ApiError && e.code === "network" && known?.mode === "server") {
        setBrain(known.brainId ?? "");
        if (!nav.offline) {
          if (await offline.load()) nav.kept = offline.keptAt();
          nav.offline = true;
          hold(true, () => { if (Date.now() - triedAt > 5000) sendWaiting(); });
          if (nav.status && nav.kept) window.dispatchEvent(new Event(SHOWN));  // a screen that got no answer shows what is kept
        }
        if (!nav.status) nav.status = { ...known, user: "", csrf: "" };
      } else if (!nav.status) error = errorText(e);
      return false;
    }
  }

  let looking = false;
  async function look() {  // is the server gone, or did only this request fail? The offline line offers Reload: also the way to the login page
    if (looking || nav.offline || nav.status?.mode !== "server") return;
    looking = true;
    await connect();
    looking = false;
  }

  onMount(() => swipe(document.body, pull));  // not the shell: below a short page there is only the body
  onMount(() => {
    tabLives();
    follow();
    const noKeyboard = watchKeyboard(), noHead = watchHead(() => moreOpen || nav.panel === "agent" || !!document.activeElement?.closest(".top"));
    onNoAnswer(look);
    onOther(() => location.reload());  // what is typed here is kept for its own brain
    (async () => {
      await Promise.all([connect(), lookAround()]);
      if (!nav.status) return;
      if (!location.hash) {
        const before = recall("panel");
        const last = !nav.offline ? before : !nav.kept ? "capture" : before ?? "plans";
        if (last && VIEWS[last]) history.replaceState(null, "", "#" + last);
      }
      const shared = nav.status.mode === "server" ? await takeShared().catch(() => null) : null;
      if (location.hash === "#share") history.replaceState(null, "", "#capture");
      firstStep();
      fromHash();
      started = true;
      if (shared) { hand.capture = shared; if (shared.fresh) go("capture"); }
      if (nav.status.mode === "server" && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
      sweepLine();
      sendWaiting();
    })();
    let hiddenAt = 0, day = new Date().toDateString();
    const onShow = () => {
      if (document.visibilityState === "hidden") { hiddenAt = Date.now(); return; }
      if (hiddenAt && Date.now() - hiddenAt > 60000 && !nav.offline) window.dispatchEvent(new Event(SHOWN));
      hiddenAt = 0;
      if (Date.now() - triedAt > 3600_000 && !nav.offline) connect();  // a new version, the server's settings
      sendWaiting();
    };
    const tick = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      const now = new Date().toDateString();
      if (now !== day) { day = now; window.dispatchEvent(new Event(SHOWN)); }  // the plan page goes on to the new day
      sendWaiting();
    }, 30000);
    wide.addEventListener("change", () => { wideNow = wide.matches; });
    document.addEventListener("error", unplayed, true);  // it does not bubble
    document.addEventListener("visibilitychange", onShow);
    const onHash = () => { fromHash(); moreOpen = false; };
    const onPop = () => { if (!backPressed() && !landed()) onHash(); };
    window.addEventListener("hashchange", onHash);
    window.addEventListener("popstate", onPop);
    window.addEventListener("online", sendWaiting);
    const onSwitch = (e: StorageEvent) => { if (offline.isSwitch(e.key) && !offline.wanted() && nav.kept) location.reload(); };  // switched off in another tab: nothing of it stays on this screen
    window.addEventListener("storage", onSwitch);
    const again = (e: PageTransitionEvent) => { if (e.persisted) tabLives(); };  // back from the browser's own page cache
    window.addEventListener("pageshow", again);
    // A file dropped beside the editor or the file button would open in place of the page.
    const isTarget = (e: DragEvent) => !!(e.target as HTMLElement).closest?.("input[type=file], .cm-editor");
    const noDrop = (e: DragEvent) => { if (!e.defaultPrevented && !isTarget(e) && e.dataTransfer?.types.includes("Files")) { e.preventDefault(); e.dataTransfer.dropEffect = "none"; } };
    window.addEventListener("dragover", noDrop);
    window.addEventListener("drop", noDrop);
    const leaving = (e: BeforeUnloadEvent) => { if (uploading() || onlyHere()) e.preventDefault(); };  // a file on its way, a text the browser has no room for: only in this page, the browser asks
    window.addEventListener("beforeunload", leaving);
    const ping = window.setInterval(() => {
      if (document.visibilityState === "visible" && nav.status?.mode === "local") api.post("/api/ping").catch(() => {});
    }, 5 * 60 * 1000);
    return () => { noKeyboard(); noHead(); window.removeEventListener("hashchange", onHash); window.removeEventListener("popstate", onPop);
      window.removeEventListener("online", sendWaiting); window.removeEventListener("storage", onSwitch); window.removeEventListener("pageshow", again); window.removeEventListener("beforeunload", leaving);
      window.removeEventListener("dragover", noDrop); window.removeEventListener("drop", noDrop); clearInterval(ping); clearInterval(tick);
      document.removeEventListener("visibilitychange", onShow); };
  });

  $effect(() => { if (started) remember("panel", nav.panel); });  // not before: opened without an address (an installed app) it goes on where it was
  backCloses(() => moreOpen, () => { moreOpen = false; });

  async function stop() {
    if (!confirm(t("stop.confirm"))) return;
    try { await api.post("/api/stop"); } catch { /* it may not answer */ }
    stopped = true;
  }
</script>

<svelte:head><title>{nav.status ? `${t("panel." + nav.panel)} · ${brainTitle}` : brainTitle}</title></svelte:head>

<svelte:window onclick={clicked} />
<Picture />
<div class="shell" class:noSide={!side} class:floats>
  <header class="top" class:hidden={head.hidden} bind:offsetHeight={headH}>
    {#if !floats}<button class="iconBtn menuBtn" aria-label={t("menu")} title={t("menu")} aria-expanded={wideNow ? side : moreOpen} onclick={menu}>
      <svg viewBox="0 0 24 24" width="22" height="22"><path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg></button>{/if}
    <a class="brand" href="#overview" onclick={(e) => { e.preventDefault(); go("overview"); }}>
      <span class="logo" aria-hidden="true"></span><b class="name">{brainTitle}</b>
    </a>
    <span class="meta muted small">
      {#if nav.status}{nav.status.brain} · v{nav.status.version}{nav.status.readOnly ? ` · ${t("readOnly")}` : ""}{nav.status.mode === "server" && nav.status.user ? ` · ${nav.status.user}` : ""}{/if}
    </span>
    <span class="grow"></span>
    {#if aloud.key}<button class="btn small" title={t("aloud.now", { name: aloud.title })} onclick={hush}>{t("aloud.stop")}</button>
    {:else}<a class="signature" href="https://lyeusv.com" target="_blank" rel="noopener noreferrer">{t("signature")}</a>{/if}
    {#if nav.status?.mode === "local"}
      <button class="btn ghost small" onclick={stop}>{t("stop")}</button>
    {/if}
    {#if aside.now}<button class="iconBtn menuBtn" aria-expanded={aside.now.open} aria-label={aside.now.name} title={aside.now.name} onclick={aside.now.turn}>
      <svg viewBox="0 0 24 24" width="22" height="22"><path d="M4 5h16v14H4zM14.5 5v14" stroke="currentColor" stroke-width="2" fill="none" stroke-linejoin="round"/></svg></button>{/if}
  </header>

  <nav class="side" class:open={moreOpen} class:pulled={pulled !== null} bind:this={sideEl} style={pulled === null ? "" : `transform: translateX(${(pulled - 1) * 100}%)`}>
    {#each panels as p}
      <a href={"#" + p} class:active={nav.panel === p} class:off={off.includes(p)} onclick={(e) => { e.preventDefault(); go(p); moreOpen = false; }}>
        <svg viewBox="0 0 24 24" width="19" height="19"><path d={ICONS[p]} stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
        <span>{t("panel." + p)}</span>{#if off.includes(p)}<span class="small state">{t("part.off")}</span>{/if}
      </a>
    {/each}
    {#if nav.status?.newer}<p class="small idle newer" title={t("newer.how")}>{t("newer", { v: nav.status.newer })}</p>{/if}
    {#if nav.status?.mode === "local" && nav.status.idleMinutes}
      <p class="muted small idle">{t("idle", { n: nav.status.idleMinutes })}</p>
    {/if}
  </nav>
  {#if moreOpen || pulled !== null}<button class="scrim" aria-label={t("close")} onclick={() => (moreOpen = false)}></button>{/if}

  <div class="content">
  <main class:fills={nav.panel === "agent"}>
    {#if stopped}
      <div class="card"><p>{t("stopped")}</p></div>
    {:else if error}
      <div class="card"><p>{error}</p></div>
    {:else if nav.status}
      {#if nav.offline}<div class="card offline" role="status"><span class="grow">{nav.kept ? t("offline.kept", { d: when(nav.kept) }) : t("offline")}</span><button class="btn small" onclick={() => location.reload()}>{t("offline.reload")}</button></div>{/if}
      {#if stuckOnes.length}<div class="card offline" role="status"><span class="grow">{t("drafts.stuck", { n: stuckOnes.length })}</span>
        {#each stuckOnes as s (s.panel + s.path)}<button class="btn small stuckOne" onclick={() => go(s.panel, s.path)}>{s.path.slice(s.path.lastIndexOf("/") + 1)}</button>{/each}</div>{/if}
      {#key nav.panel}<View />{/key}
    {:else}
      <p class="muted">{t("loading")}</p>
    {/if}
  </main>
  </div>

  {#if head.high && !keyboard.open && nav.panel !== "agent"}<button class="up" class:over={nav.panel === "notes"} aria-label={t("up")} title={t("up")} onclick={toTop}>
    <svg viewBox="0 0 24 24" width="22" height="22"><path d="M12 19V5M6 11l6-6 6 6" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>{/if}
  <nav class="bottom" class:away={keyboard.open} bind:offsetHeight={bottomH}><div class="barOf">
    {#if floats}<button aria-label={t("menu")} aria-expanded={moreOpen} onclick={menu}><svg viewBox="0 0 24 24" width="22" height="22"><path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg><span>{t("menu")}</span></button>{/if}
    {#each MOBILE.filter((p) => panels.includes(p)) as p}
      <a href={"#" + p} class:active={nav.panel === p} class:off={off.includes(p)} onclick={(e) => { e.preventDefault(); go(p); }} aria-label={t("panel." + p)}>
        <svg viewBox="0 0 24 24" width="22" height="22"><path d={ICONS[p]} stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
        <span>{t("panel." + p)}</span>
      </a>
    {/each}
  </div></nav>

  {#if toast.message}
    <div class="toast {toast.kind}" role="status">{toast.message}{#if toast.action}<button class="undo" onclick={act}>{toast.action.label}</button>{/if}</div>
  {/if}
</div>

<style>
  .stuckOne { max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
  .offline { display: flex; flex-wrap: wrap; align-items: center; gap: 0.6rem; border-color: var(--c-warning); }
  .shell { min-height: 100%; display: grid; grid-template-columns: 232px minmax(0, 1fr); grid-template-rows: auto 1fr; }
  .top {
    grid-column: 1 / -1; position: sticky; top: 0; z-index: 20; display: flex; align-items: center; gap: 0.5rem;
    padding: 0.15rem 1rem; background: color-mix(in srgb, var(--c-bg) 88%, transparent); backdrop-filter: blur(10px);
    border-bottom: 1px solid var(--c-divider); transition: transform 0.2s;
  }
  .top.hidden { transform: translateY(-100%); }
  .off { opacity: 0.5; } .side .state { margin-left: auto; font-weight: 400; }
  .up { position: fixed; right: 1.1rem; bottom: calc(var(--bottomH, 0px) + 1rem); z-index: 16; width: 46px; height: 46px; display: grid; place-items: center; border-radius: var(--cornerL); cursor: pointer;
    background: var(--c-bgAlt); color: var(--c-text); border: 1px solid var(--c-border); box-shadow: 0 4px 16px var(--c-shadow); }
  .brand { display: flex; align-items: center; gap: 0.55rem; color: var(--c-text); font-size: 1.02rem; }
  .brand b { font-weight: 600; }
  .name { max-width: 18rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .signature { font-size: 0.74rem; color: var(--c-textMuted); letter-spacing: 0.02em; white-space: nowrap; padding: 0.35rem 0.2rem; }
  .signature:hover { color: var(--c-primaryText); }
  .logo { flex-shrink: 0; width: 26px; height: 26px; border-radius: var(--cornerS); background: var(--c-surfaceStrong); position: relative; }
  .logo::after { content: ""; position: absolute; inset: 6px; border-radius: 50%; border: 2.5px solid var(--c-accent); }
  .meta { margin-left: 0.6rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .menuBtn { display: inline-flex; align-items: center; justify-content: center; min-width: 44px; min-height: 42px; }
  .side { padding: 1rem 0.7rem; border-right: 1px solid var(--c-divider); position: sticky; top: var(--headH, 57px); height: calc(100vh - var(--headH, 57px)); overflow-y: auto; }
  .side a {
    display: flex; align-items: center; gap: 0.7rem; padding: 0.55rem 0.75rem; border-radius: var(--corner); color: var(--c-textMuted);
    font-weight: 500; margin-bottom: 2px; transition: background 0.15s, color 0.15s;
  }
  .side a:hover { background: var(--c-primarySoft); color: var(--c-text); }
  .side a.active { background: var(--c-primarySoft); color: var(--c-primaryText); }
  .idle { padding: 0.8rem 0.75rem; }
  .newer { color: var(--c-primaryText); }
  .content { min-width: 0; }
  main { overflow-wrap: anywhere; padding: 1.5rem clamp(1rem, 3vw, 2.4rem); min-width: 0; max-width: 1240px; width: 100%; }
  main.fills { max-width: none; padding: 0; }  /* the agents: the chat in the middle of what is left, the list of sessions along the right edge (Agent.svelte) */
  main.fills > .offline { margin: 0.8rem 1rem 0; }
  .bottom { display: none; } .barOf { display: contents; }
  .scrim { display: none; }
  .toast {
    position: fixed; left: 50%; bottom: 1.4rem; transform: translateX(-50%); z-index: 70; width: max-content; max-width: min(92vw, 560px);
    background: var(--c-surfaceStrong); color: var(--c-textOnStrong); padding: 0.7rem 1.1rem; border-radius: var(--cornerL);
    box-shadow: 0 8px 28px var(--c-shadow); font-size: 0.92rem;
  }
  .toast.error { border-left: 4px solid var(--c-danger); }
  .toast { display: flex; align-items: center; gap: 0.9rem; }
  .undo { background: none; border: none; color: var(--c-accent); font: inherit; font-weight: 600; cursor: pointer; padding: 0.1rem 0.2rem; white-space: nowrap; }
  .toast.ok { border-left: 4px solid var(--c-accent); }

  @media (min-width: 861px) { .noSide { grid-template-columns: minmax(0, 1fr); } .noSide .side { display: none; } }
  @media (prefers-reduced-motion: reduce) { .top { transition: none; } }
  @media (max-width: 860px) {
    .shell { grid-template-columns: minmax(0, 1fr); touch-action: pan-y pinch-zoom; }  /* sideways: the drawers (lib/swipe.ts) */
    .up.over { bottom: calc(var(--bottomH, 0px) + 1.6rem + 56px); right: 1.3rem; }
    .meta { display: none; }
    .side {
      position: fixed; top: var(--headH, 57px); left: 0; bottom: 0; width: 260px; z-index: 33; background: var(--c-bg);
      transform: translateX(-105%); transition: transform 0.2s; height: auto; overscroll-behavior: contain; touch-action: pan-y pinch-zoom;  /* else a swipe in it is the browser's Back */
    }
    .side.open { transform: none; box-shadow: 4px 0 24px var(--c-shadow); }
    .side.pulled { transition: none; box-shadow: 4px 0 24px var(--c-shadow); }
    .scrim { display: block; position: fixed; inset: var(--headH, 57px) 0 0; z-index: 32; background: rgba(0, 0, 0, 0.3); border: none; }
    main { padding: 1rem 0.9rem calc(var(--bottomH, 0px) + 1rem); }  /* the menu at the bottom lies over nothing */
    main.fills > .offline { margin: 0 0 1rem; }
    main.fills { padding: 0.15rem 0.7rem calc(var(--bottomH, 0px) + 0.4rem); }
    .bottom {
      display: flex; position: fixed; bottom: 0; left: 0; right: 0; z-index: 20; justify-content: space-around;
      background: color-mix(in srgb, var(--c-bg) 94%, transparent); backdrop-filter: blur(10px);
      border-top: 1px solid var(--c-divider);
      padding: 0.3rem 0 calc(0.25rem + min(env(safe-area-inset-bottom, 0px), 0.75rem));  /* where the page reaches under the phone's own line: just off it, no empty strip */
    }
    .bottom.away { display: none; }
    /* equal shares of the width; at a very large font the labels stop growing instead of pushing each other out */
    .bottom a, .bottom button { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: 2px; font-size: min(0.68rem, 3.1vw);
      color: var(--c-textMuted); padding: 0.2rem 0.1rem; }
    .bottom button { background: none; border: none; cursor: pointer; font-family: inherit; }
    .bottom span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .bottom a.active { color: var(--c-primaryText); }
    .toast { bottom: calc(var(--bottomH, 58px) + 1rem); }
    /* the floating menu (Settings, a trial): a frosted bar off the edges, the whole menu opens right above it */
    .floats .bottom { background: none; backdrop-filter: none; border: none; pointer-events: none; padding: 0 0.7rem calc(0.5rem + env(safe-area-inset-bottom, 0px)); }
    .floats .bottom.away { display: none; }
    .floats .barOf { display: flex; flex: 1; min-width: 0; pointer-events: auto; padding: 0.3rem 0.2rem 0.25rem; }
    .floats .barOf, .floats .side { border: 1px solid var(--c-divider); border-radius: var(--cornerXL); box-shadow: 0 6px 24px var(--c-shadow);
      background: color-mix(in srgb, var(--c-bgAlt) 78%, transparent); backdrop-filter: blur(16px); }
    .floats .side { top: auto; left: 0.7rem; right: 0.7rem; bottom: calc(var(--bottomH, 0px) + 0.5rem); width: auto; max-height: 62dvh; padding: 0.6rem; display: grid; grid-template-columns: repeat(auto-fill, minmax(5.4rem, 1fr)); gap: 0.2rem;
      background: color-mix(in srgb, var(--c-bgAlt) 92%, transparent); transform: translateY(0.8rem); opacity: 0; visibility: hidden; transition: transform 0.16s, opacity 0.16s, visibility 0.16s; }
    .floats .side.open { transform: none; opacity: 1; visibility: visible; }
    .floats .side a { flex-direction: column; justify-content: center; gap: 0.25rem; min-width: 0; min-height: 3.6rem; margin: 0; padding: 0.4rem 0.2rem; font-size: 0.78rem; text-align: center; }
    .floats .side a span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .floats .side .state { margin: 0; font-size: 0.68rem; }
    .floats .idle { grid-column: 1 / -1; margin: 0; padding: 0.3rem 0.5rem; }
    /* large fonts: the title shrinks (ellipsis), the buttons keep their size and stay on screen */
    .top { gap: 0.3rem; padding: 0 0.6rem 0 0.4rem; }
    .brand { min-width: 0; flex: 0 1 auto; overflow: hidden; }
    .top > :not(.brand):not(.grow) { flex-shrink: 0; }
    .name { max-width: none; min-width: 1.8em; }
    .signature { font-size: 0.68rem; }
  }
</style>
