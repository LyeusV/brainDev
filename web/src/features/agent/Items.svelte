<script lang="ts">
  // What happened in a session: messages, answers as they come, tools folded, questions with their buttons.
  import { t, when } from "../../lib/i18n";
  import { render } from "../../lib/markdown";
  import Ask from "./Ask.svelte";
  import type { Item } from "./chat";
  import type { Machine, Session } from "./live.svelte";
  let { items, machine, session }: { items: Item[]; machine: Machine; session: Session } = $props();
  let works = $derived(["running", "asks"].includes(session.state));
  /** Links to files of that computer lead nowhere here. */
  const click = (e: MouseEvent) => { if ((e.target as HTMLElement).matches?.('input[type="checkbox"]') && !(e.target as HTMLElement).closest(".ask")) e.preventDefault(); const a = (e.target as HTMLElement).closest?.("a"); if (a && !/^https?:/i.test(a.getAttribute("href") ?? "")) e.preventDefault(); };
  const failed = (code = "") => { const say = t("agent.error." + code); return say.startsWith("agent.error.") ? code : say; };
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div onclick={click}>
  {#each items as x (x.key)}
    {#if x.k === "user"}
      <div class="mine"><div class="text">{x.text}</div><div class="muted small">{[x.files?.join(", "), x.by, when(x.at)].filter(Boolean).join(" · ")}</div></div>
    {:else if x.k === "text"}<div class="md">{@html render(x.text ?? "", "", false)}</div>
    {:else if x.k === "think"}<details class="tool"><summary class="muted small">{t("agent.think")}</summary><div class="muted small pre">{x.text}</div></details>
    {:else if x.k === "tool"}
      <details class="tool"><summary class="small"><span class="mark {x.ok === undefined ? (works ? 'runs' : '') : x.ok ? 'ok' : 'bad'}" role="img" aria-label={x.ok === undefined ? "" : t(x.ok ? "agent.ok" : "agent.bad")}></span><b>{x.name}</b> <span class="mono">{x.title}</span></summary>
        {#if x.input}<div class="label">{t("agent.input")}</div><pre class="note">{x.input}</pre>{/if}
        {#if x.ok === undefined}<p class="muted small">{works ? t("agent.runs") : ""}</p>{:else if x.out}<div class="label">{t("agent.output")}</div><pre class="note">{x.out}</pre>{/if}</details>
    {:else if x.k === "ask"}<Ask {x} {machine} {session} />
    {:else if x.k === "note"}<p class="muted small">{x.text}</p>
    {:else if x.how === "failed"}<p class="failed" role="status">{t("agent.failed", { e: failed(x.error) })}</p>
    {:else if x.how === "stopped"}<p class="muted small">{t("agent.stopped")}</p>{/if}
  {/each}
  {#if session.state === "running"}<p class="muted small works" role="status"><span class="mark runs"></span>{t("agent.state.running")}</p>{/if}
</div>

<style>
  .mine { margin: 0.8rem 0 0.8rem auto; max-width: 85%; width: fit-content; }
  .mine .text { background: var(--c-primarySoft); border-radius: 14px; padding: 0.55rem 0.85rem; white-space: pre-wrap; overflow-wrap: anywhere; }
  .mine .small { text-align: right; font-size: 0.75rem; overflow-wrap: anywhere; }
  .md { margin: 0.6rem 0; }
  .tool { margin: 0.3rem 0; } .tool summary { color: var(--c-text); overflow-wrap: anywhere; } .tool .mono { color: var(--c-textMuted); }
  .tool[open] { border-left: 2px solid var(--c-divider); padding-left: 0.7rem; }
  .pre { white-space: pre-wrap; }
  .label { margin-top: 0.4rem; }
  .mark { display: inline-block; width: 0.55rem; height: 0.55rem; border-radius: 50%; margin: 0 0.45rem 0 0; background: var(--c-textMuted); }
  .mark.ok { background: var(--c-success, #3a9d5d); } .mark.bad { background: var(--c-danger); }
  .mark.runs { background: var(--c-primary); animation: beat 1.2s infinite; }
  .failed { color: var(--c-danger); white-space: pre-wrap; }
  @keyframes beat { 50% { opacity: 0.25; } }
  @media (prefers-reduced-motion: reduce) { .mark.runs { animation: none; } }
  @media (max-width: 860px) { .mine { max-width: 92%; } }
</style>
