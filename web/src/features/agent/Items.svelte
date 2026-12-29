<script lang="ts">
  // What happened in a session: messages, answers as they come, tools folded, questions with their buttons.
  import { errorText, t, when } from "../../lib/i18n";
  import { render } from "../../lib/markdown";
  import Ask from "./Ask.svelte";
  import Changes from "./Changes.svelte";
  import { answers, brief, changedIn, counted, folded, type Item } from "./chat";
  import Pictures from "./Pictures.svelte";
  import Given from "./Given.svelte";
  import Say from "../../components/Say.svelte";
  import { live, order, type Machine, type Session } from "./live.svelte";
  import { show } from "../../lib/toast.svelte";
  let { items, machine, session }: { items: Item[]; machine: Machine; session: Session } = $props();
  let works = $derived(["running", "asks"].includes(session.state));
  /** Links to files of that computer lead nowhere here. */
  const click = (e: MouseEvent) => { if ((e.target as HTMLElement).matches?.('input[type="checkbox"]') && !(e.target as HTMLElement).closest(".ask")) e.preventDefault(); const a = (e.target as HTMLElement).closest?.("a"); if (a && !/^https?:/i.test(a.getAttribute("href") ?? "")) e.preventDefault(); };
  // The last message once more: when its agent failed or says nothing, and nothing came after it.
  let last = $derived([...items].reverse().find((x) => x.k === "user" && x.order && !x.now)), going = $derived([...machine.orders, ...live.out].some((o) => o.kind === "again" && o.session === session.id));
  const mayAgain = (x: Item) => x === items[items.length - 1] && !!last && machine.approved && !session.queue.length && (x.k === "end" ? !works : session.state === "running");
  async function again() { try { await order(machine.id, "again", { session: session.id, turn: last!.order, mode: last!.mode }); } catch (e) { show(errorText(e), "error"); } }
  let shown = $derived(folded(items)), said = $derived(answers(items, works));
  const steps = (all: Item[]) => counted(all).map(([kind, n]) => t("agent.steps." + kind, { n })).join(", ");
  const now = (all: Item[]) => (works ? [...all].reverse().find((x) => x.k === "tool" && x.ok === undefined) : undefined);
  const failed = (code = "") => { const say = t("agent.error." + code); return say.startsWith("agent.error.") ? code : say; };
</script>

{#snippet retry()}<button class="btn small ghost" disabled={going} onclick={again}>{t(going ? "agent.retrying" : "agent.retry")}</button>{/snippet}
{#snippet step(x: Item, whole: boolean)}
  {#if x.k === "think"}<details class="tool"><summary class="muted small">{t("agent.think")}</summary><div class="muted small pre">{x.text}</div></details>
  {:else}
    <details class="tool"><summary class="small"><span class="mark {x.ok === undefined ? (works ? 'runs' : '') : x.ok ? 'ok' : 'bad'}" role="img" aria-label={x.ok === undefined ? "" : t(x.ok ? "agent.ok" : "agent.bad")}></span><b>{x.name}</b> <span class="mono">{whole ? x.title : brief(x.title ?? "")}</span></summary>
      {#if !whole && x.title && brief(x.title) !== x.title}<p class="mono small">{x.title}</p>{/if}
      {#if x.input}<div class="label">{t("agent.input")}</div><pre class="note">{x.input}</pre>{/if}
      {#if x.ok === undefined}<p class="muted small">{works ? t("agent.runs") : ""}</p>{:else if x.out}<div class="label">{t("agent.output")}</div><pre class="note">{x.out}</pre>{/if}</details>
  {/if}
{/snippet}
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div onclick={click}>
  {#each shown as x (x.key)}<div data-key={x.key}>
    {#if x.k === "steps"}
      {@const at = now(x.items)}{@const bad = x.items.filter((y) => y.ok === false).length}
      <details class="tool"><summary class="small"><span class="mark {at ? 'runs' : ''}"></span>{steps(x.items)}{#if bad}<span class="muted"> · {t("agent.steps.bad", { n: bad })}</span>{/if}{#if at}<span class="muted"> · </span><span class="mono">{at.name} {brief(at.title ?? "")}</span>{/if}</summary>
        {#each x.items as y (y.key)}{@render step(y, true)}{/each}</details>
    {:else if x.k === "tool" || x.k === "think"}{@render step(x, false)}
    {:else if x.k === "user"}
      <div class="mine">{#if x.with?.length}<Pictures files={x.with} />{/if}{#if x.text}<div class="text">{x.auto ? t("agent.auto") : x.text}</div>{/if}<div class="muted small">{[x.with?.length ? "" : x.files?.join(", "), x.by, x.there ? t("agent.there") : "", when(x.at), x.now ? t(session.handed?.includes(x.order ?? "") ? "agent.getsNow" : "agent.gotNow") : ""].filter(Boolean).join(" · ")}</div></div>
    {:else if x.k === "text"}<div class="md">{@html render(x.text ?? "", "", false)}</div>{#if said.has(x.key)}<Say id={`${session.id}.${x.key}`} title={session.title} text={() => x.text ?? ""} />{/if}
    {:else if x.k === "ask"}<Ask {x} {machine} {session} />
    {:else if x.k === "file"}<Given {x} />
    {:else if x.k === "note"}<p class="muted small">{x.text}</p>
    {:else if x.k === "quiet"}{#if mayAgain(x)}<p class="quiet small" role="status">{t("agent.quiet", { n: x.seconds ?? 60 })} {@render retry()}</p>{/if}
    {:else if x.k === "changed"}{@const files = changedIn([x])}
      <details class="tool"><summary class="small">{t("agent.changed", { n: x.all ?? files.length })}</summary><Changes {files} />{#if x.all}<p class="muted small">{t("agent.file.more", { n: x.all - files.length })}</p>{/if}</details>
    {:else if x.how === "failed"}<p class="failed" role="status">{t("agent.failed", { e: failed(x.error) })} {#if mayAgain(x)}{@render retry()}{/if}</p>
    {:else if x.how === "stopped"}<p class="muted small">{t("agent.stopped")}</p>{/if}
  </div>{/each}
  {#if session.state === "running"}<p class="muted small works" role="status"><span class="mark runs"></span>{t("agent.state.running")}</p>{/if}
</div>

<style>
  .mine { margin: 0.8rem 0 0.8rem auto; max-width: 85%; width: fit-content; }
  .mine :global(.files) { justify-content: flex-end; margin-bottom: 0.3rem; }
  .mine .text { background: var(--c-primarySoft); border-radius: 14px; padding: 0.55rem 0.85rem; white-space: pre-wrap; overflow-wrap: anywhere; }
  .mine .small { text-align: right; font-size: 0.75rem; overflow-wrap: anywhere; }
  .md { margin: 0.6rem 0; }
  .tool { margin: 0.3rem 0; } .tool summary { color: var(--c-text); overflow-wrap: anywhere; }
  .tool:not([open]) > summary { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }  /* one line: a long command that comes and goes does not move the chat */
  .tool .mono { color: var(--c-textMuted); }
  .tool[open] { border-left: 2px solid var(--c-divider); padding-left: 0.7rem; }
  .pre { white-space: pre-wrap; }
  .label { margin-top: 0.4rem; }
  .mark { display: inline-block; width: 0.55rem; height: 0.55rem; border-radius: 50%; margin: 0 0.45rem 0 0; background: var(--c-textMuted); }
  .mark.ok { background: var(--c-success); } .mark.bad { background: var(--c-danger); }
  .mark.runs { background: var(--c-primary); animation: beat 1.2s infinite; }
  .failed { color: var(--c-danger); white-space: pre-wrap; }
  .quiet { border-left: 3px solid var(--c-warning); padding: 0.2rem 0 0.2rem 0.7rem; }
  @keyframes beat { 50% { opacity: 0.25; } }
  @media (prefers-reduced-motion: reduce) { .mark.runs { animation: none; } }
  @media (max-width: 860px) { .mine { max-width: 92%; } }
</style>
