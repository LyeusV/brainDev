// One device for tests/fuzz/webFuzz.py: the page's own code (src/lib) without its screens, in a made-up browser. A command a
// line on stdin ({do, n: number 0..1 to choose with, word}), an answer a line on stdout. What a screen would do is done here
// the same way: data as view() and overlay() show it, changes through change(), texts through drafts.ts and saver.ts.
import { registerHooks } from "node:module";
import { createInterface } from "node:readline";
import { local } from "./fakeBrowser.mts";

const [base, phone] = process.argv.slice(2);
let gen = 0;  // the page loaded again: all its code anew, what the browser keeps stays
const SVELTE = { url: "data:text/javascript,export const untrack = (f) => f();", shortCircuit: true };  // runs without npm's packages
registerHooks({ resolve: (name, context, next) => { if (name === "svelte") return SVELTE; const r = next(name, context); return r.url.includes("/src/lib/") ? { ...r, url: r.url.split("?")[0] + "?" + gen } : r; } });
Object.assign(globalThis, { $state: Object.assign((x: any) => x, { raw: (x: any) => x }), $effect: () => {}, $derived: (x: any) => x,
  window: Object.assign(new EventTarget(), { setTimeout, clearTimeout, matchMedia: () => ({ matches: true }) }), location: { hash: "" } });
const held = navigator.locks;  // a page that is gone lets its locks go
Object.defineProperty(globalThis, "navigator", { value: { language: "en", locks: held && { query: () => held.query(), request: (name: string, ...rest: any[]) => (held.request as any)(`${gen} ${name}`, ...rest) } } });
const real = globalThis.fetch;
globalThis.fetch = (async (path: string, init: any = {}) => {
  const mine = gen, headers = { ...init.headers, "X-Phone": phone, Cookie: "CF_Authorization=good", ...(init.method === "POST" ? { Origin: base.replace("http:", "https:") } : {}) };
  const over = <T,>(x: T): T | Promise<T> => (mine === gen ? x : new Promise<T>(() => {}));  // the page that asked is gone
  try { const r = await real(base + path, { ...init, headers }); const text = await r.arrayBuffer(); return await over(new Response(text, { status: r.status, headers: r.headers })); }
  catch (e) { await over(0); throw e; }
}) as any;

let lib: any;
async function load() {
  gen++;
  const names = ["api", "browser", "drafts", "queue", "resend", "saver", "offline", "asked", "view", "overlay", "load.svelte", "nav.svelte", "pictures", "follow"];
  lib = Object.fromEntries(await Promise.all(names.map(async (n) => [n.split(".")[0], await import(`../src/lib/${n}.ts`)])));
  lib.follow.follow();
}

/** App.svelte's connect and sendWaiting. */
async function connect(): Promise<boolean> {
  const { api, browser, queue, resend, offline, asked, nav } = lib;
  try {
    const status = await api.api.get("/api/status");
    browser.setBrain(status.brainId); api.setCsrf(status.csrf);
    local.set("knownBrain", status.brainId);
    nav.nav.offline = false; nav.nav.kept = 0; queue.hold(false); offline.letGo();
  } catch {
    browser.setBrain(local.get("knownBrain") ?? "");
    if (await offline.load()) nav.nav.kept = offline.keptAt();
    nav.nav.offline = true; queue.hold(true);
    return false;
  }
  if (!offline.wanted()) await offline.switchOn(asked.asked).catch(() => {});
  await queue.flush();
  await resend.resend();
  await offline.refresh(asked.asked, true).catch(() => {});
  return true;
}
const data = async (panel: string, query = {}) => lib.overlay.overlay(panel, await lib.view.view(panel, query), lib.view.ops());
const pick = <T,>(all: T[], n: number): T | undefined => all[Math.floor(n * all.length)];
const about = (day: any, i: any) => ({ day: day.day, line: i.line, text: i.text, ...(i.op ? { of: i.op } : {}) });
const shift = (d: string, n: number) => new Date(Date.parse(d) + n * 86400_000).toISOString().slice(0, 10);

async function item(n: number): Promise<[any, any, any] | null> {
  const d = await data("plans"), all = [...d.days, ...d.older].flatMap((x: any) => x.items.filter((i: any) => !i.group).map((i: any) => [d, x, i]));
  return (pick(all, n) as any) ?? null;
}
const task = async (n: number) => pick((await data("tasks")).tasks as any[], n);
const { change, dropped } = { change: async (...a: any[]) => { const r = await lib.load.change(...a); if (r?.dropped) dropped.push(...r.dropped.map((x: any) => JSON.stringify(x))); return r === null ? "refused" : r.queued ? "waits" : r.dropped ? "dropped" : "sent"; }, dropped: [] as string[] };

const pictures = new Map<string, string>();  // id -> its content
const DO: Record<string, (n: number, word: string, m: number) => Promise<any>> = {
  connect: async () => connect(),
  reload: async () => { lib.queue.flush().catch(() => {}); await new Promise((r) => setTimeout(r, 5)); await load(); return connect(); },
  planAdd: async (n, w) => { const d = await data("plans"); return change("plans", "add", { text: w, day: shift(d.today, Math.floor(n * 3)), notes: n > 0.7 ? "note of it" : "" }, w); },
  planTick: async (n) => { const f = await item(n); return f && change("plans", "setDone", { ...about(f[1], f[2]), done: !f[2].done }, f[2].text); },
  planEdit: async (n, w, m) => { const f = await item(n); if (!f) return null;
    const body: any = about(f[1], f[2]);
    if (m < 0.6) body.newText = `${f[2].text} ${w}`; else Object.assign(body, { notes: (f[2].notes ? f[2].notes + "\n" : "") + w, wasNotes: f[2].notes });
    if (m > 0.4 && m < 0.8) body.newDay = shift(f[0].today, 1);
    return change("plans", "editItem", body, f[2].text); },
  planDelete: async (n) => { const f = await item(n); return f && change("plans", "deleteItem", { ...about(f[1], f[2]), wasNotes: f[2].notes }, f[2].text); },
  planMove: async () => { const d = await data("plans"); return change("plans", "moveOpen", { day: d.today, newDay: shift(d.today, 1) }, "move"); },
  promote: async (n) => { const f = await item(n); if (!f) return null; const { of, ...where } = about(f[1], f[2]) as any;
    return change("plans", "promote", { ...where, ...(of ? { itemId: of } : {}), title: f[2].text, notes: f[2].notes, wasNotes: f[2].notes }, f[2].text); },
  taskAdd: async (_, w) => change("tasks", "addTask", { title: w }, w),
  taskEdit: async (n, w, m) => { const x = await task(n); return x && change("tasks", "editTask", { path: x.path, hash: x.hash, ...(m < 0.5 ? { title: `${x.title} ${w}` } : { notes: (x.description ? x.description + "\n" : "") + w }),
    ...(m > 0.7 ? { project: "app" } : {}) }, x.title); },
  taskMove: async (n, _, m) => { const x = await task(n); return x && change("tasks", "moveTask", { path: x.path, hash: x.hash, status: pick(["active", "waiting", "done"], m) }, x.title); },
  taskTrash: async (n) => { const x = await task(n); return x && change("tasks", "trashTask", { path: x.path, hash: x.hash }, x.title); },
  noteNew: async (n, w) => { const r = await lib.queue.capture({ kind: "note", text: `${w}\n`, note: "", target: n < 0.3 ? "private" : "notes" }); return r.queued ? "waits" : r.refused ?? "sent"; },
  noteEdit: async (n, w, m) => {  // Notes.svelte: open, type, save (or leave it in this browser)
    const e: any = pick((await data("notes")).notes.filter((x: any) => /^(notes|private|knowledge)\//.test(x.path)), n);
    if (!e) return null;
    let note: any;
    try { note = await lib.view.view("notes", { path: e.path }); } catch { return "cannot open"; }
    const name = "notes:" + note.path, old = lib.drafts.adopt(name), what = lib.drafts.compare(old, note.text, note.hash);
    if (what === "ask") { if (lib.nav.nav.offline) return "asks"; await lib.saver.put("notes", note.path, old.text, note.hash, true).then(() => lib.drafts.forget(name), () => {}); return "mine"; }
    const text = (what === "none" ? note.text : old.text) + w + "\n";
    lib.drafts.keep(name, { text, hash: what === "none" ? note.hash : old.hash });
    if (lib.nav.nav.offline || lib.queue.isWaiting(note.path) || m < 0.3) return "kept";
    try { await lib.saver.put("notes", note.path, text, lib.drafts.kept(name).hash); lib.drafts.forget(name); return "sent"; } catch (x: any) { return x.code; } },
  noteTrash: async (n) => { const e: any = pick((await data("notes")).notes.filter((x: any) => /^(notes|private)\//.test(x.path)), n);
    if (!e || lib.drafts.allKept("notes:" + e.path).length) return null;
    let note: any;
    try { note = await lib.view.view("notes", { path: e.path }); } catch { return "cannot open"; }
    return change("notes", "trash", { path: note.path, hash: note.hash }, note.path); },
  restore: async (n) => { const x: any = pick((await data("trash")).items, n); return x && change("trash", "restore", { id: x.id }, x.path); },
  capture: async (n, w, m) => {  // half of them with files; a film says whose it is, now and then it goes in pieces
    const files = m < 0.5 ? [] : [new File([`film of #${w.slice(1)}#`, m > 0.9 ? "x".repeat(2_500_000) : ""], "film.mp4"), new File([`list of #${w.slice(1)}#`], "a.txt")];
    const about = files.map((f, i) => ({ id: `${w}-file-${i}`, name: f.name, size: f.size }));
    const r = await lib.queue.capture({ kind: "capture", text: w, note: "", target: n < 0.3 ? "private" : "inbox", ...(files.length ? { files: about } : {}) }, undefined, files);
    return r.queued ? "waits" : r.refused ?? "sent"; },
  picture: async (_, w) => { const text = await lib.pictures.sendPicture(new File([w], "a.png", { type: "image/png" }), false);
    pictures.set(text.slice(3, -6), w);
    const r = await lib.queue.capture({ kind: "note", text: `${text}\n`, note: "", target: "notes" }); return r.queued ? "waits" : r.refused ?? "sent"; },
  takeBack: async (n) => { const x: any = pick(lib.queue.pending(), n); if (!x) return null; const all = lib.queue.chain(x.id).map((y: any) => JSON.stringify(y)); const got = await lib.queue.take(x.id); if (got) dropped.push(...all, pictures.get(x.id) ?? ""); return got ? "taken" : "gone"; },
  state: async () => ({ line: lib.queue.pending(), drafts: lib.drafts.allKept("").map((d: any) => [d.name, d.draft.text]) }),
  /** What the user sees with the server there, and without it. */
  shown: async () => { const out: any = {}, { nav, offline } = lib; for (const p of ["plans", "tasks", "notes"]) out[p] = await data(p);
    if (!(await offline.load())) return { ...out, kept: null };
    const kept: any = {}; for (const p of ["plans", "tasks", "notes"]) kept[p] = await offline.answer(p);
    kept.texts = {}; for (const x of kept.notes.notes) kept.texts[x.path] = (await offline.answer("notes", { path: x.path }))?.text ?? null;
    offline.letGo(); nav.nav.kept = 0; return { ...out, kept }; },
};

await load();
for await (const line of createInterface({ input: process.stdin })) {
  const { do: what, n = 0, word = "", m = 0 } = JSON.parse(line);
  dropped.length = 0;
  let said: any;
  try { said = await DO[what](n, word, m); } catch (e: any) { said = { failed: e?.code ?? String(e?.stack ?? e) }; }
  process.stdout.write(JSON.stringify({ said: said ?? null, dropped }) + "\n");
}
