<script lang="ts">
  // Graph of the notes and their links (like Obsidian's graph view). force-graph (canvas + d3-force) loads only here.
  import { onDestroy } from "svelte";
  import Head from "../components/Head.svelte";
  import { panel } from "../lib/load.svelte";
  import { ApiError } from "../lib/api";
  import { t, errorText } from "../lib/i18n";
  import { show } from "../lib/toast.svelte";
  import { go, backCloses } from "../lib/nav.svelte";
  import { graphColors } from "../lib/colors";
  import { settings, effectiveTheme, remember, recall } from "../lib/settings.svelte";
  import { watchTop } from "../lib/top";

  type Node = { id: string; name: string; folder: string; private: boolean; links: number; ghost?: boolean;
    x?: number; y?: number; degree?: number };
  type Edge = { source: string | Node; target: string | Node };
  const p = panel<{ nodes: Node[]; edges: { source: string; target: string }[] }>("graph", undefined, false);

  const DEFAULTS = { search: "", orphans: true, ghosts: false, private: true, byFolder: true, nodeSize: 1,
    linkWidth: 1, labels: 0.8, center: 0.1, repel: 10, linkForce: 1, distance: 70 };
  type Options = typeof DEFAULTS;
  function load(): Options {
    try { return { ...DEFAULTS, ...JSON.parse(recall("graph") || "{}"), search: "" }; } catch { return { ...DEFAULTS }; }
  }
  const o = $state<Options>(load());
  $effect(() => { const { search, ...keep } = o; remember("graph", JSON.stringify(keep)); });

  let root: HTMLDivElement | undefined = $state(), box: HTMLDivElement | undefined = $state(), top = $state(0);
  $effect(() => { if (root) return watchTop(root, (y) => { top = y; }); });
  let width = $state(0), height = $state(0);
  let showSettings = $state(false);
  backCloses(() => showSettings && window.innerWidth <= 760, () => { showSettings = false; });
  let graph: any = null;
  let hover: Node | null = null;
  let near = new Set<string>();
  let fitted = false;

  const id = (x: string | Node) => (typeof x === "string" ? x : x.id);
  const colors = $derived.by(() => { settings.theme; return graphColors(settings.colors, effectiveTheme()); });
  const folders = $derived([...new Set((p.data?.nodes ?? []).filter((n) => !n.ghost).map((n) => n.folder))].sort());
  const folderColor = (f: string) => (f ? colors.folders[folders.indexOf(f) % colors.folders.length] : colors.node);

  // The graph after the filters: private, ghosts, search, then orphans (counted on what is left).
  const view = $derived.by(() => {
    const d = p.data;
    if (!d) return { nodes: [] as Node[], links: [] as Edge[] };
    const q = o.search.trim().toLowerCase();
    let nodes = d.nodes.filter((n) => (o.private || !n.private) && (o.ghosts || !n.ghost)
      && (!q || n.name.toLowerCase().includes(q) || n.id.toLowerCase().includes(q)));
    let keep = new Set(nodes.map((n) => n.id));
    const links = d.edges.filter((e) => keep.has(e.source) && keep.has(e.target));
    const degree = new Map<string, number>();
    for (const e of links) for (const k of [e.source, e.target]) degree.set(k, (degree.get(k) ?? 0) + 1);
    if (!o.orphans) nodes = nodes.filter((n) => degree.has(n.id));
    return { nodes: nodes.map((n) => ({ ...n, degree: degree.get(n.id) ?? 0 })), links: links.map((e) => ({ ...e })) };
  });

  const radius = (n: Node) => o.nodeSize * (3 + Math.sqrt(n.degree ?? 0) * 1.6);

  function alpha(hex: string, a: number): string {
    const v = parseInt(hex.slice(1), 16);
    return `rgba(${(v >> 16) & 255}, ${(v >> 8) & 255}, ${v & 255}, ${a})`;
  }

  function drawNode(n: Node, ctx: CanvasRenderingContext2D, scale: number) {
    const dim = hover !== null && !near.has(n.id);
    const base = n.ghost ? colors.ghost : o.byFolder ? folderColor(n.folder) : colors.node;
    const r = radius(n);
    ctx.beginPath();
    ctx.arc(n.x!, n.y!, r, 0, 2 * Math.PI);
    ctx.fillStyle = alpha(n === hover ? colors.linkActive : base, dim ? 0.18 : 1);
    ctx.fill();
    // Names fade in with zoom (as in Obsidian); the hovered note and its neighbours always show theirs.
    const show = hover ? (near.has(n.id) ? 1 : 0) : Math.max(0, Math.min(1, (scale - o.labels) / 0.6));
    if (show > 0) {
      const size = 12 / scale;
      ctx.font = `${n === hover ? 600 : 400} ${size}px Poppins, sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillStyle = alpha(colors.label, show * (n.ghost ? 0.6 : 1));
      ctx.fillText(n.name, n.x!, n.y! + r + 2 / scale);
    }
  }

  function paintArea(n: Node, color: string, ctx: CanvasRenderingContext2D) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(n.x!, n.y!, radius(n) + 2, 0, 2 * Math.PI);
    ctx.fill();
  }

  const touches = (l: Edge) => hover !== null && (id(l.source) === hover.id || id(l.target) === hover.id);
  const redraw = () => graph?.nodeCanvasObject(drawNode);

  function setHover(n: Node | null) {
    hover = n;
    near = new Set(n ? [n.id] : []);
    if (n) for (const l of view.links) {
      if (id(l.source) === n.id) near.add(id(l.target));
      if (id(l.target) === n.id) near.add(id(l.source));
    }
    if (box) box.style.cursor = n && !n.ghost ? "pointer" : "";
    redraw();
  }

  // Obsidian's center force pulls every note toward the middle (d3's "center" only moves the whole graph).
  function pull() {
    let nodes: Node[] = [];
    const force = (a: number) => { for (const n of nodes as any[]) { n.vx -= n.x * o.center * a; n.vy -= n.y * o.center * a; } };
    force.initialize = (ns: Node[]) => { nodes = ns; };
    return force;
  }

  function applyForces(reheat = true) {
    if (!graph) return;
    graph.d3Force("charge")?.strength(-o.repel * 12);
    graph.d3Force("link")?.distance(o.distance).strength(o.linkForce);
    graph.d3Force("pull", pull());
    if (reheat) graph.d3ReheatSimulation();
  }

  async function start(el: HTMLDivElement) {
    let ForceGraph: any;
    try { ({ default: ForceGraph } = await import("force-graph")); } catch { show(errorText(new ApiError("network")), "error"); return; }
    if (!el.isConnected || graph) return;
    graph = new ForceGraph(el)
      .backgroundColor("rgba(0,0,0,0)")
      .nodeId("id")
      .nodeLabel(() => "")  // no HTML tooltip: names are drawn on the canvas
      .nodeCanvasObject(drawNode)
      .nodePointerAreaPaint(paintArea)
      .linkColor((l: Edge) => (touches(l) ? colors.linkActive : alpha(colors.link, hover ? 0.35 : 1)))
      .linkWidth((l: Edge) => o.linkWidth * (touches(l) ? 2 : 1))
      .onNodeHover((n: Node | null) => setHover(n))
      .onNodeClick((n: Node) => { if (!n.ghost) go("notes", n.id); })
      .onNodeDragEnd((n: any) => { n.fx = undefined; n.fy = undefined; })
      .onEngineStop(fitOnce)
      .warmupTicks(120)  // lay out before the first frame, so the graph opens settled
      .cooldownTime(8000);
    applyForces(false);
    graph.width(width).height(height).graphData(view);
    setTimeout(fitOnce, 120);
  }

  function fitOnce() {
    if (fitted || !graph || !view.nodes.length) return;
    fitted = true;
    graph.zoomToFit(0, 40);
  }

  $effect(() => { if (box && !graph) start(box); });
  $effect(() => { graph?.width(width).height(height); });
  $effect(() => {
    const v = view;
    if (!graph) return;
    // Keep where the notes already are: a filter change should not shuffle the whole graph.
    const was = new Map((graph.graphData().nodes as Node[]).map((n) => [n.id, n]));
    for (const n of v.nodes as any[]) { const w: any = was.get(n.id); if (w) { n.x = w.x; n.y = w.y; n.vx = w.vx; n.vy = w.vy; } }
    setHover(null);
    graph.graphData(v);
    if (!fitted) setTimeout(fitOnce, 120);
  });
  $effect(() => { o.center; o.repel; o.linkForce; o.distance; applyForces(); });
  $effect(() => { colors; o.byFolder; o.nodeSize; o.linkWidth; o.labels; if (graph) { graph.linkWidth(graph.linkWidth()); redraw(); } });
  onDestroy(() => { graph?._destructor?.(); graph = null; });

  function fit() { graph?.zoomToFit(400, 40); }
  function reset() { Object.assign(o, DEFAULTS); }
</script>

<div class="graph" bind:this={root} style={top ? `--top: ${top}px` : ""}>
<Head title={t("panel.graph")} onRefresh={() => { fitted = false; if (box && !graph) start(box); p.reload(); }}>
  <button class="btn ghost small" onclick={fit}>{t("graph.fit")}</button>
  <button class="btn ghost small" class:on={showSettings} onclick={() => (showSettings = !showSettings)} aria-label={t("graph.settings")}>
    <svg viewBox="0 0 24 24" width="16" height="16"><path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M16 4v4M10 10v4M18 16v4" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round"/></svg>
  </button>
</Head>

{#if p.error}<div class="card">{p.error}</div>{/if}
{#if p.data || !p.error}  <!-- a failed refresh keeps the drawing -->
  <div class="stage" bind:this={box} bind:clientWidth={width} bind:clientHeight={height}>
    {#if !p.data}<p class="muted center">{t("loading")}</p>{/if}
  </div>
  {#if p.data}<p class="muted small count">{t("graph.count", { nodes: view.nodes.length, links: view.links.length })}</p>{/if}

  {#if showSettings}
    <aside class="settings card">
      <details open>
        <summary>{t("graph.filters")}</summary>
        <input type="search" placeholder={t("graph.search")} bind:value={o.search} />
        <label class="switch"><input type="checkbox" bind:checked={o.orphans} />{t("graph.orphans")}</label>
        <label class="switch"><input type="checkbox" bind:checked={o.ghosts} />{t("graph.ghosts")}</label>
        <label class="switch"><input type="checkbox" bind:checked={o.private} />{t("graph.private")}</label>
      </details>
      <details>
        <summary>{t("graph.groups")}</summary>
        <label class="switch"><input type="checkbox" bind:checked={o.byFolder} />{t("graph.byFolder")}</label>
        {#if o.byFolder}
          <ul class="legend">
            {#each folders as f}<li><span class="dot" style:background={folderColor(f)}></span>{f || t("graph.root")}</li>{/each}
            {#if o.ghosts}<li><span class="dot" style:background={colors.ghost}></span>{t("graph.ghost")}</li>{/if}
          </ul>
        {/if}
      </details>
      <details>
        <summary>{t("graph.display")}</summary>
        <label>{t("graph.nodeSize")}<input type="range" min="0.4" max="3" step="0.1" bind:value={o.nodeSize} /></label>
        <label>{t("graph.linkWidth")}<input type="range" min="0.2" max="4" step="0.1" bind:value={o.linkWidth} /></label>
        <label>{t("graph.labels")}<input type="range" min="0.2" max="4" step="0.1" bind:value={o.labels} /></label>
      </details>
      <details>
        <summary>{t("graph.forces")}</summary>
        <label>{t("graph.center")}<input type="range" min="0" max="1" step="0.01" bind:value={o.center} /></label>
        <label>{t("graph.repel")}<input type="range" min="0" max="20" step="0.5" bind:value={o.repel} /></label>
        <label>{t("graph.linkForce")}<input type="range" min="0" max="1" step="0.01" bind:value={o.linkForce} /></label>
        <label>{t("graph.distance")}<input type="range" min="10" max="300" step="5" bind:value={o.distance} /></label>
      </details>
      <button class="btn ghost small" onclick={reset}>{t("graph.reset")}</button>
    </aside>
  {/if}
{/if}
</div>

<style>
  /* down to the space below main (App.svelte), so the page itself never scrolls */
  .graph { display: flex; flex-direction: column; height: calc(100dvh - var(--top, 81px) - 1.5rem); }
  .stage {
    position: relative; flex: 1; min-height: 220px; border: 1px solid var(--c-border);
    border-radius: var(--cornerXL); background: var(--c-bgAlt); overflow: hidden; touch-action: none;
  }
  .center { position: absolute; inset: 0; display: grid; place-items: center; margin: 0; }
  .count { margin: 0.4rem 0 0; }
  .on { background: var(--c-primarySoft); }
  .settings {
    position: fixed; top: 120px; right: 1.6rem; width: 270px; max-height: calc(100dvh - 150px); overflow: auto;
    z-index: 15; box-shadow: 0 8px 28px var(--c-shadow); margin: 0; display: grid; gap: 0.3rem;
  }
  details { border-bottom: 1px solid var(--c-divider); padding: 0.35rem 0 0.5rem; }
  summary { cursor: pointer; font-weight: 600; font-size: 0.9rem; padding: 0.2rem 0; }
  details > :not(summary) { margin-top: 0.45rem; }
  details input[type="search"] { width: 100%; }
  label { display: grid; gap: 0.15rem; font-size: 0.82rem; color: var(--c-textMuted); }
  label.switch { display: flex; align-items: center; gap: 0.5rem; color: var(--c-text); cursor: pointer; }
  input[type="range"] { width: 100%; accent-color: var(--c-primary); }
  input[type="checkbox"] { accent-color: var(--c-primary); }
  .legend { list-style: none; margin: 0.4rem 0 0; padding: 0; display: grid; gap: 0.25rem; font-size: 0.82rem; }
  .legend li { display: flex; align-items: center; gap: 0.5rem; }
  .dot { width: 10px; height: 10px; border-radius: 50%; flex: none; }
  @media (max-width: 860px) { .graph { height: calc(100dvh - var(--top, 67px) - var(--bottomH, 58px) - 1rem); } }
  @media (max-width: 760px) {
    .settings { top: auto; bottom: calc(4.6rem + env(safe-area-inset-bottom)); left: 0.8rem; right: 0.8rem; width: auto; max-height: 55dvh; }
  }
</style>
