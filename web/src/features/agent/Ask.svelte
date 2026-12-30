<script lang="ts" module>
  // What was typed or chosen and not sent yet, by question: it is there again after another screen.
  const kept = new Map<string, { why: string; picked: Record<string, string[]>; other: Record<string, string> }>();
</script>
<script lang="ts">
  import { tick } from "svelte";
  // One question of the agent: a permission, a plan, questions with choices. It waits until somebody answers.
  import { errorText, t } from "../../lib/i18n";
  import { show } from "../../lib/toast.svelte";
  import { render } from "../../lib/markdown";
  import { plainly, type Item } from "./chat";
  import { live, order, takeBack, type Machine, type Session } from "./live.svelte";
  let { x, machine, session }: { x: Item; machine: Machine; session: Session } = $props();
  // svelte-ignore state_referenced_locally
  const was = kept.get(x.id!);
  let why = $state(was?.why ?? ""), sent = $state(false), picked = $state<Record<string, string[]>>(was?.picked ?? {}), other = $state<Record<string, string>>(was?.other ?? {});
  $effect(() => { if (x.answered) kept.delete(x.id!); else kept.set(x.id!, $state.snapshot({ why, picked, other })); });
  // An answer on its way: a second one would come too late or against it, so there is none until it is taken back.
  let going = $derived(x.answered ? undefined : [...machine.orders, ...live.out].find((o) => o.kind === "answer" && o.ask === x.id));
  let open = $derived(!x.answered && session.state === "asks" && machine.approved);
  const NAMES: Record<string, string> = { allow: "agent.allow", always: "agent.always", deny: "agent.deny" };
  const label = (o: any) => (x.what === "elsewhere" ? t(o.id === "go" ? "agent.goOn" : "agent.cancel") : (o.name && !/^(allow|yes|deny|no|reject)( once)?$/i.test(o.name) ? o.name : t(NAMES[o.kind] ?? o.kind)));
  const all = (id: string) => [...(picked[id] ?? []), ...(other[id]?.trim() ? [other[id].trim()] : [])];
  async function say(more: Record<string, any>) {
    sent = true;
    try { await order(machine.id, "answer", { session: session.id, ask: x.id, ...more }); } catch (e) { sent = false; show(errorText(e), "error"); }
    setTimeout(() => { sent = false; }, 15_000);  // no answer came back: it can be given again
  }
  const toggle = (q: any, name: string) => {
    const now = picked[q.id] ?? [];
    if (!q.multi) other[q.id] = "";
    picked[q.id] = q.multi ? (now.includes(name) ? now.filter((n) => n !== name) : [...now, name]) : [name];
  };
  let ready = $derived((x.questions ?? []).every((q) => all(q.id).length));
  const answer = () => { if (ready && !halted) say({ answers: Object.fromEntries((x.questions ?? []).map((q) => [q.id, all(q.id)])) }); };
  const back = async () => { const o = going; if (o) { sent = true; await takeBack(session.id, { id: o.id, where: machine.orders.includes(o) ? "server" : "here" }); sent = false; } };
  let halted = $derived(sent || !!going), words = $derived(!!why.trim());
  let command: HTMLElement | undefined = $state(), below = $state(false);
  const measure = () => { below = !!command && command.scrollHeight - command.scrollTop - command.clientHeight > 4; };
  $effect(() => { x.title; tick().then(measure); });
  let lines = $derived((x.title ?? "").split("\n").length);
  let chosen = $derived((x.options ?? []).find((o) => o.id === x.answered?.say));
  let said = $derived(x.answered && !chosen ? (({ allow: "agent.allow", accept: "agent.allow", always: "agent.always", acceptForSession: "agent.always", deny: "agent.deny", decline: "agent.deny", go: "agent.goOn", no: "agent.cancel" } as Record<string, string>)[x.answered.say]) : "");
</script>

<div class="ask" class:open>
  <strong>{t(`agent.ask.${x.what}`)}</strong>
  {#if x.what === "permission"}
    <p><b>{x.tool}</b> {#if lines > 1}<span class="tag">{t("agent.lines", { n: lines })}</span>{/if}</p>
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <pre class="title" tabindex="0" bind:this={command} onscroll={measure}>{plainly(x.title ?? "")}</pre>
    {#if below}<p class="small below">↓ {t("agent.below")}</p>{/if}
    {#if x.text && x.text !== x.title}<details open={(x.title ?? "").includes(" more characters) ...") || (x.text ?? "").includes('"dangerously')}><summary class="small">{t("agent.input")}</summary><pre class="note">{plainly(x.text)}</pre></details>{/if}
  {:else if x.what === "plan"}<div class="md plan">{@html render(x.text ?? "", "", false)}</div>
  {:else if x.what === "questions"}
    {#each x.questions ?? [] as q (q.id)}
      <fieldset disabled={!open || halted}><legend>{q.question}</legend>
        {#each q.options as o}<label><input type={q.multi ? "checkbox" : "radio"} name={x.id + q.id} checked={(picked[q.id] ?? []).includes(o.label)} onchange={() => toggle(q, o.label)} /> <span>{o.label}{#if o.description}<span class="muted small"> · {o.description}</span>{/if}</span></label>{/each}
        {#if open}<input type="text" placeholder={t("agent.other")} bind:value={other[q.id]} onkeydown={(e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); answer(); } }} oninput={() => { if (!q.multi) picked[q.id] = []; }} />{/if}</fieldset>
    {/each}
  {/if}
  {#if x.answered}
    <p class="small muted">{x.answered.say === "stopped" && !x.answered.by ? t("agent.unanswered") : t(x.answered.by ? "agent.answeredBy" : "agent.answered", { say: chosen ? label(chosen) : said ? t(said) : x.answered.say, by: x.answered.by })}</p>
  {:else if open}
    {#if x.what === "permission" || x.what === "plan"}<input type="text" class="why" placeholder={t("agent.why")} bind:value={why} disabled={halted} />{/if}
    <div class="row wrap">
      {#if x.what === "questions"}<button class="btn" disabled={halted || !ready} onclick={answer}>{t("agent.answer")}</button>
      {:else if x.what === "plan"}
        <button class="btn" disabled={halted || words} onclick={() => say({ option: "allow" })}>{t("agent.approvePlan")}</button>
        <button class="btn ghost" disabled={halted} onclick={() => say({ option: "deny", message: why.trim() })}>{t("agent.keepPlanning")}</button>
      {:else}{#each x.options ?? [] as o (o.id)}<button class="btn" class:ghost={o.kind !== "allow"} disabled={halted || (words && o.kind !== "deny" && x.what === "permission")} onclick={() => say({ option: o.id, ...(o.kind === "deny" && why.trim() ? { message: why.trim() } : {}) })}>{label(o)}</button>{/each}{/if}
    </div>
    {#if going}<p class="small muted" role="status">{t("agent.sent")} {going.say ? `(${label((x.options ?? []).find((o) => o.id === going!.say) ?? { kind: going.say })})` : ""}
      {#if !going.given || !machine.online}<button class="btn small ghost" onclick={back}>{t("agent.takeBack")}</button>{/if}</p>{:else if sent}<p class="small muted" role="status">{t("agent.sent")}</p>{/if}
  {/if}
</div>

<style>
  .ask { border: 1px solid var(--c-divider); border-radius: var(--cornerL); padding: 0.7rem 0.9rem; margin: 0.7rem 0; background: var(--c-bgAlt); }
  .ask.open { border-color: var(--c-warning); }
  p { margin: 0.35rem 0; overflow-wrap: anywhere; }
  .title { white-space: pre-wrap; overflow-wrap: anywhere; margin: 0.35rem 0; max-height: 40vh; overflow-y: auto; }
  .below { color: var(--c-warning); font-weight: 600; }
  .why { margin: 0.5rem 0; }
  fieldset { border: none; padding: 0; margin: 0.6rem 0; } legend { font-weight: 500; margin-bottom: 0.3rem; }
  label { display: flex; gap: 0.5rem; align-items: baseline; padding: 0.25rem 0; cursor: pointer; }
  fieldset input[type="text"] { margin-top: 0.3rem; }
  .plan { max-height: 50vh; overflow-y: auto; }
</style>
