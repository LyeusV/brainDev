// What the server has of the user's computers, always fresh: one question that waits for news, again and again. A cut connection only
// makes it later: each question says the last number this page has.
import { ApiError, api, later } from "../../lib/api";
import { get, keys, ours, remove, set } from "../../lib/browser";
import { newId } from "../../lib/drafts";
import { errorText, t } from "../../lib/i18n";
import { nav } from "../../lib/nav.svelte";
import { show } from "../../lib/toast.svelte";
import { me, sign } from "../devices/device";
import { grown, type Item } from "./chat";

export type Agent = { id: string; name: string; now?: boolean; limits?: boolean; models?: { id: string; name: string; efforts?: string[] }[]; efforts?: string[]; own?: string; modes?: { id: string; name: string; danger?: boolean }[] };
export type Session = { id: string; agent: string; cwd: string; title: string; model: string; effort: string; mode: string; state: string; at: number; made: number; queue: any[]; handed?: string[]; real?: string; realEffort?: string; named?: string; routine?: string };
export type Machine = { id: string; name: string; os: string; seen: number; online: boolean; approved: boolean; folders: { path: string; name: string }[]; agents: Agent[]; sessions: Session[]; orders: any[]; since: string };
/** An order on its way: signed, with an id of its own, so it may be sent again until the server has it. */
type Out = { id: string; machine: string; kind: string; session: string; text: string; new?: any; mode?: string; order?: string; ask?: string; say?: string; with?: { name: string; sha: string }[]; at: number; body: any; refused?: string; sent?: number;
  tried?: boolean;  // it may be on the server, also when no answer came
  gone?: boolean };  // taken back: the server has to hear it before anything else goes

class Live { machines = $state.raw<Machine[]>([]); known = $state(false); error = $state(""); device = ""; out = $state.raw<Out[]>([]);
  ready = $state.raw<string[]>([]);  // ready messages, of the brain
  expects = $state("");  // a session that was opened a moment ago: its computer has yet to tell of it
}
export const live = new Live();
/** The open session: its entries as items. */
class Open { id = $state(""); loading = $state(false); items = $state.raw<Item[]>([]); }
export const open = new Open();
const had = new Map<string, { last: number; items: Item[] }>();  // the ones looked at before: going back shows them at once
let run = 0, rev = "", wake = (): void => {};

const visible = (): boolean => document.visibilityState === "visible" && !nav.offline;
const pause = (ms: number) => new Promise<void>((done) => { const timer = setTimeout(done, ms); wake = () => { clearTimeout(timer); done(); }; });

/** Shows this session ("" none) and follows it until leave(). */
export function follow(id: string): void {
  if (run) away();  // the question that waits for the session before
  const mine = ++run, was = had.get(id);
  open.id = id; open.items = was?.items ?? []; open.loading = !!id && !was;
  wake();
  loop(mine, id);
}
export function leave(): void { run++; wake(); away(); }
/** This page does not look any more: the server ends its question and may send this device notifications. */
function away(): void { if (live.device && !nav.offline) api.act("agent", "away", { device: live.device }).catch(() => {}); }
export function onVisible(): void { if (visible()) wake(); else away(); }

async function loop(mine: number, id: string): Promise<void> {
  live.device ||= (await me())?.id ?? "";
  load();
  for (let tries = 0, first = true; mine === run;) {
    if (!visible()) { await pause(60_000); first = true; continue; }
    const last = had.get(id)?.last ?? 0;
    try {
      const out = await api.panel("agent", { device: live.device, rev, ...(id ? { session: id, after: String(last) } : {}), ...(first ? {} : { wait: "1" }) }, 40_000);
      if (mine !== run) return;
      if (out.machines) live.machines = out.machines;
      if (out.ready) live.ready = out.ready;
      rev = out.rev; live.known = true; live.error = ""; tries = 0; first = false;
      if (id) {
        const now = had.get(id) ?? { last: 0, items: [] };
        if (out.entries?.length) had.set(id, { last: out.entries.at(-1).n, items: grown(now.items, out.entries.filter((e: any) => e.n > now.last)) });
        else if (!had.has(id) && known(id)) had.set(id, now);
        open.items = had.get(id)?.items ?? [];
        open.loading = (had.get(id)?.last ?? 0) < out.last;
      }
      if (read().some((x) => x.gone || !x.refused && !x.sent)) sendAll();
    } catch (e) {
      if (mine !== run) return;
      if (!later(e)) live.error = errorText(e);
      await pause(Math.min(15_000, 1000 * 2 ** tries++));
      first = true;
    }
  }
}
export const known = (id: string): { machine: Machine; session: Session } | undefined => {
  for (const machine of live.machines) { const session = machine.sessions.find((s) => s.id === id); if (session) return { machine, session }; }
};

// ---- orders ----
// Each in a place of its own in the browser: two tabs never write over each other's, and what one takes back is gone for both.
const KEY = (id = "") => ours("agentOut." + id);
let loaded = false;
function read(): Out[] {
  const all: Out[] = [];
  for (const key of keys()) if (key.startsWith(KEY())) try { all.push(JSON.parse(get(key)!)); } catch { /* not ours */ }
  return all.sort((a, b) => a.at - b.at);
}
function load(): void {
  for (const x of loaded ? [] : read()) if (x.sent && Date.now() - x.sent > 10_000) remove(KEY(x.id));
  loaded = true;
  live.out = read().filter((x) => !x.gone);
}
const stored = (id: string): Out | undefined => { try { return JSON.parse(get(KEY(id)) ?? "null") ?? undefined; } catch { return undefined; } };
function keep(x: Out): void { set(KEY(x.id), JSON.stringify(x)); load(); }
export function forgetOut(id: string): void { remove(KEY(id)); load(); }
window.addEventListener("storage", (e) => { if (loaded && (e.key === null || e.key.startsWith(KEY()))) load(); });
export function forgetAll(): void { for (const key of keys()) if (key.startsWith(ours("agent"))) remove(key); live.out = []; live.machines = []; live.ready = []; had.clear(); rev = ""; }

/** Signs an order and keeps it here until the server has it; it is sent right away when there is a connection. Returns its id, "" when this browser cannot sign. */
export async function order(machine: string, kind: string, more: Record<string, any>): Promise<string> {
  const id = newId(), device = live.device || ((await me())?.id ?? "");
  if (!device) { show(t("agent.noKey"), "error"); return ""; }
  const text = JSON.stringify({ id, machine, since: live.machines.find((m) => m.id === machine)?.since ?? "", at: Math.floor(Date.now() / 1000), kind, ...more });
  const body = { device, order: text, sig: await sign("brain-agent|" + text) };
  keep({ id, machine, kind, session: more.session ?? "", text: String(more.text ?? "").slice(0, 300), new: more.new, mode: more.mode, order: more.order, ask: more.ask, say: more.option, with: more.files?.map((f: any) => ({ name: f.name, sha: f.sha })), at: Date.now(), body });
  sendAll();
  return id;
}
/** A file for a message goes to the server; the name of this device and its signature go with it, others may put nothing there. */
export async function sendFile(f: File, sha: string): Promise<void> {
  const device = live.device || ((await me())?.id ?? "");
  await api.send("/api/agent/upload?" + new URLSearchParams({ device, sig: await sign("brain-file|" + sha) }), f);
  if (f.type.startsWith("image/")) shown.set(sha, URL.createObjectURL(f));
}
const shown = new Map<string, string>();  // pictures sent from here
export const pictureOf = (sha: string): string => shown.get(sha) ?? "/api/agent/file?" + new URLSearchParams({ sha });

/** Asks the computer something and waits for its answer; undefined: none came, or nobody waits any more. */
export async function lookup(machine: string, more: Record<string, any>, wanted: () => boolean): Promise<any> {
  const id = await order(machine, "look", more);
  for (let n = 0; id && n < 60 && wanted(); n++) {
    await new Promise((done) => setTimeout(done, n < 5 ? 500 : 1500));
    let out;
    try { out = (await api.act("agent", "look", { id })).look; } catch (e) { if (!later(e)) throw e; }
    if (out) return out;
  }
}
export type Command = { name: string; about: string };
const commands = new Map<string, Promise<Command[]>>();
/** What the agent knows after "/" in this folder: asked once while the page is open, shown at once from the last time (first). */
export function commandsOf(machine: string, agent: string, cwd: string, first: (known: Command[]) => void): Promise<Command[]> {
  const key = ours(`agentCommands.${machine}.${agent}.${cwd}`);
  try { first(JSON.parse(get(key) ?? "[]")); } catch { /* old value */ }
  if (!commands.has(key)) commands.set(key, lookup(machine, { agent, cwd, what: "commands" }, () => true).then((out) => {
    if (!out?.commands) throw new Error("none");
    set(key, JSON.stringify(out.commands));
    return out.commands as Command[];
  }).catch(() => { commands.delete(key); return []; }));
  return commands.get(key)!;
}
export type Limit = { of: "session" | "week"; model: string; used: number; resets: number };
const limits = new Map<string, { at: number; found: Promise<Limit[] | null> }>();
/** null: the agent or its computer did not answer. */
export function limitsOf(machine: string, agent: string, cwd: string): Promise<Limit[] | null> {
  const key = `${machine}.${agent}`, was = limits.get(key);
  if (was && Date.now() - was.at < 60_000) return was.found;
  const found = lookup(machine, { agent, cwd, what: "limits" }, () => true).then((out) => (Array.isArray(out?.limits) ? out.limits : null)).catch(() => null);
  found.then((x) => { if (!x) limits.delete(key); });
  limits.set(key, { at: Date.now(), found });
  return found;
}
/** The server drops an order that its computer has not got; signed, so that nobody else can take it back. */
async function drop(id: string): Promise<void> { await api.act("agent", "drop", { id, device: live.device || ((await me())?.id ?? ""), sig: await sign("brain-drop|" + id) }); }
let sending: Promise<void> | null = null;
/** One after the other, in their order. */
export function sendAll(): Promise<void> { return (sending ??= alone(go).finally(() => { sending = null; })); }
/** One tab at a time. */
const alone = (run: () => Promise<void>): Promise<void> => (navigator.locks ? navigator.locks.request(KEY(), run) as Promise<void> : run());
/** What is meant for this moment only: done much later it would surprise. Everything else goes when there is a connection again. */
const SOON = new Set(["stop", "answer", "look", "again", "now", "goOn", "open", "routineNow"]);
async function go(): Promise<void> {
  for (let x; (x = read().find((o) => o.gone || !o.refused && !o.sent));) {
    if (x.gone) {
      try { await drop(x.id); } catch (e) { if (later(e)) return; show(errorText(e), "error"); }
      forgetOut(x.id);
      continue;
    }
    if (SOON.has(x.kind) && Date.now() - x.at > 120_000) {
      forgetOut(x.id);
      if (x.kind !== "look") show(t("agent.notSent"), "error");
      continue;
    }
    const it = x;
    keep({ ...x, tried: true });
    try {
      await api.act("agent", "order", x.body);
      if (!stored(it.id) || stored(it.id)?.gone) continue;
      if (x.kind !== "send") { forgetOut(x.id); continue; }
      if (stored(it.id)) keep({ ...it, sent: Date.now() });  // it stays on the screen until the server's list has it
      setTimeout(() => forgetOut(it.id), 10_000);
    }
    catch (e) {
      if (!stored(it.id) || stored(it.id)?.gone) { if (later(e)) return; continue; }
      const code = e instanceof ApiError ? e.code : "other";
      if (code !== "notApproved" && later(e)) return;  // later, with the next answer of the server
      if (x.kind === "send") { if (stored(it.id)) keep({ ...it, refused: code }); }
      else { forgetOut(it.id); show(errorText(e), "error"); }
    }
  }
}

/** The whole message of a refused order: what is on the screen may be cut. */
export function wholeOf(id: string, fallback: string): { text: string; files: any[] } {
  const mine = live.out.find((x) => x.id === id), theirs = live.machines.flatMap((m) => m.orders).find((o) => o.id === id);
  try { const o = JSON.parse(mine!.body.order); return { text: o.text, files: o.files ?? [] }; } catch { return { text: theirs?.text ?? fallback, files: theirs?.files ?? [] }; }
}

/** Takes a waiting message away, wherever it is now. */
export async function takeBack(session: string, w: { id: string; where: string }): Promise<void> {
  try {
    if (w.where === "here") {
      const x = stored(w.id);
      if (!x?.tried || x.refused) return forgetOut(w.id);
      keep({ ...x, gone: true });  // on its way or there already: the server drops it, also when it arrives after this
      try { await drop(x.id); } catch (e) { if (later(e)) return; show(errorText(e), "error"); }
      return forgetOut(x.id);
    }
    if (w.where === "server") { await drop(w.id); return forgetOut(w.id); }
    const at = known(session);
    if (at) await order(at.machine.id, "unsend", { session, order: w.id });
  } catch (e) { show(errorText(e), "error"); }
}
