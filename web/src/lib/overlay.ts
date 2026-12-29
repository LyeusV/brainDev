// The changes that wait in the line (queue.ts), shown as if they were done: each is put on the data the server gave, or
// that this device keeps. A row a change made or touched has `op` (that change: the next one on it stands on it), `waits`
// (it is not sent yet, for the user to see) and `refused`. Pure: data in, data out; putting one on twice changes nothing more.
import { folderOf, isStillThere, waitingPath, type Item } from "./queue";
import { isPrivate, lateOn, plansOn } from "./kept";
import { shift, type Repeat } from "./repeats";

export type Op = Item & { fresh?: boolean };  // fresh: on its way for a moment only
// group: it cannot be changed before it is sent (moved with others; too long for the line, so only a part of it is here).
const mark = (x: Op) => ({ op: x.id, waits: !x.fresh, ...(x.refused ? { refused: x.refused } : {}), ...(x.big && x.kind !== "note" ? { group: true } : {}) });
const isAct = (x: Op, panel: string, ...actions: string[]) => x.kind === "act" && x.panel === panel && actions.includes(x.action!);

function plans(data: any, ops: Op[]): any {
  const d = { ...data, days: data.days.map((x: any) => ({ ...x, items: x.items.map((i: any) => ({ ...i })) })),
    older: (data.older ?? []).map((x: any) => ({ ...x, items: x.items.map((i: any) => ({ ...i })) })) };
  const day = (name: string) => {
    let found = d.days.find((x: any) => x.day === name);
    if (!found) d.days.push(found = { day: name, path: `plans/plan-${name}.md`, items: [] });
    return found;
  };
  const place = (b: any): [any, any] | null => {
    const all = [...d.days, ...d.older], own = b.of ?? b.itemId;
    for (const x of all) { const i = x.items.find((y: any) => own && y.op === own); if (i) return [x, i]; }
    const x = all.find((y: any) => y.day === b.day), same = x?.items.filter((y: any) => y.text === b.text) ?? [];
    const i = same.find((y: any) => y.line === b.line) ?? (same.length === 1 ? same[0] : undefined);
    return i ? [x, i] : null;
  };
  const out = ([x, i]: [any, any]) => { x.items = x.items.filter((y: any) => y !== i); };
  for (const x of ops) {
    const b = x.body ?? {};
    if (x.kind === "plan" || isAct(x, "plans", "add")) {
      const to = day(x.kind === "plan" ? x.target : b.day || d.today);
      to.items.push({ line: -1, text: x.kind === "plan" ? x.text : b.text, done: !!b.done, notes: b.notes ?? "", ...mark(x) });
    } else if (isAct(x, "plans", "setDone", "editItem")) {
      const at = place(b);
      if (!at) continue;
      const i = at[1];
      Object.assign(i, mark(x), { text: b.newText ?? i.text, done: b.done ?? i.done, notes: b.notes ?? i.notes });
      if (b.newDay && b.newDay !== at[0].day) { out(at); day(b.newDay).items.push({ ...i, line: -1 }); }
    } else if (isAct(x, "plans", "deleteItem", "promote")) {
      const at = place(b);
      if (at) out(at);
    } else if (isAct(x, "plans", "moveOpen")) {
      const from = [...d.days, ...d.older].find((y: any) => y.day === b.day), open = from?.items.filter((i: any) => !i.done) ?? [];
      if (!open.length) continue;
      from.items = from.items.filter((i: any) => i.done);
      day(b.newDay).items.push(...open.map((i: any) => ({ ...i, line: -1, ...mark(x), group: true })));
    }
  }
  d.repeats = repeats(d.repeats ?? [], d.today, ops);
  d.older = d.older.filter((x: any) => x.items.length);
  for (const x of d.days) { x.open = x.items.filter((i: any) => !i.done).length; x.rest = x.open > 0; }
  d.openCount = [...d.days, ...d.older].reduce((n: number, x: any) => n + x.items.filter((i: any) => !i.done).length, 0);
  return plansOn(d, d.today);
}

function repeats(all: Repeat[], today: string, ops: Op[]): Repeat[] {
  for (const x of ops) {
    const b = x.body ?? {}, now = (do_: (r: Repeat) => Partial<Repeat>) => { all = all.map((r) => (r.key === b.key ? { ...r, ...do_(r), ...mark(x) } : r)); };
    const { text, every, day, remind } = b;
    if (isAct(x, "plans", "addRepeat") && !all.some((r) => r.key === b.key)) all = [...all, { key: b.key, text, every, day, remind, skip: [], checked: shift(today, -1), notes: "", ...mark(x) }];
    else if (isAct(x, "plans", "editRepeat")) now((r) => ({ text, every, day, remind, skip: r.every === every && r.day === day ? r.skip : [] }));
    else if (isAct(x, "plans", "skipRepeat")) now((r) => ({ skip: [...r.skip.filter((d) => d !== day), ...(b.on === false ? [] : [day])] }));
    else if (isAct(x, "plans", "deleteRepeat")) all = all.filter((r) => r.key !== b.key);
  }
  return all;
}

function tasks(data: any, ops: Op[]): any {
  let all = data.tasks.map((x: any) => ({ ...x }));
  for (const x of ops) {
    const b = x.body ?? {}, i = all.find((y: any) => y.path === b.path);
    if (x.kind === "task" || isAct(x, "tasks", "addTask") || isAct(x, "plans", "promote"))
      all.push({ path: waitingPath(folderOf(x), x.id), title: b.title ?? x.text, status: !b.status || b.status === "open" ? "inbox" : b.status, due: b.due ?? "",
        owner: "", doneWhen: b.doneWhen ?? "", project: b.project ?? "", done: "", description: b.notes ?? "", hash: "", ...mark(x) });
    else if (i && isAct(x, "tasks", "editTask", "moveTask")) {
      for (const k of ["title", "due", "status", "project", "doneWhen"]) if (b[k] !== undefined) i[k] = b[k];
      Object.assign(i, mark(x), b.notes === undefined ? {} : { description: b.notes });
    } else if (i && isGone(x, b.path)) all = all.filter((y: any) => y !== i);
  }
  all.forEach((x: any) => { if (x.op) x.late = lateOn(x, data.today); });
  return { ...data, tasks: all, openCount: all.filter((x: any) => !["done", "cancelled"].includes(x.status)).length };
}

/** The change takes this file away. */
export const isGone = (x: Op, path: string): boolean => x.body?.path === path && (isAct(x, "notes", "trash") || isAct(x, "files", "trash") || isAct(x, "tasks", "trashTask"));

function notes(data: any, ops: Op[]): any {
  const all = data.notes.filter((n: any) => !ops.some((x) => isGone(x, n.path)));
  for (const x of ops) if (x.kind === "note" && !ops.some((y) => isGone(y, waitingPath(x.target, x.id)))) all.push(entry(x));
  let pinned: string[] = data.pinned ?? [];
  for (const x of ops) if (isAct(x, "notes", "pin")) pinned = [...(x.body.on ? [x.body.path] : []), ...pinned.filter((p) => p !== x.body.path)];
  return { ...data, notes: all, pinned };
}
function entry(x: Op): any {
  const lines = x.text.split("\n").map((y) => y.trim()).filter(Boolean), title = (lines[0] ?? "...").replace(/^#+\s*/, "").slice(0, 60);
  return { path: waitingPath(x.target, x.id), folder: x.target, name: title, title, preview: lines.slice(1, 3).join(" ").slice(0, 160), modified: Date.parse(x.at) / 1000,
    private: isPrivate(x.target + "/x"), ...mark(x) };
}
/** A quick note that waits, as the Notes screen opens it. */
export const waitingNote = (x: Op): any => ({ ...entry(x), text: x.text, hash: "" });

const more: Record<string, (data: any, ops: Op[]) => any> = {};
export function addOverlay(panel: string, run: (data: any, ops: Op[]) => any): void { more[panel] = run; }

/** query: what the panel was asked for. */
export function overlay(panel: string, data: any, ops: Op[]): any {
  ops = ops.filter((x) => !isStillThere(x) && !(x.refused && (panel === "plans" && isAct(x, "plans", "promote", "moveOpen") || isAct(x, "trash", "restore"))));
  if (!data || !ops.length) return data;
  if (more[panel]) return more[panel](data, ops.filter((x) => x.panel === panel));
  if (panel === "plans") return plans(data, ops);
  if (panel === "tasks") return tasks(data, ops);
  if (panel === "notes" && data.notes) return notes(data, ops);
  if (panel === "files" && data.kind === "dir") return { ...data, entries: data.entries.filter((e: any) => !ops.some((x) => isGone(x, e.path))) };
  if (panel === "trash" && data.items) {
    const back = ops.filter((x) => isAct(x, "trash", "restore")).map((x) => x.body.id), items = data.items.filter((x: any) => !back.includes(x.id));
    return { ...data, items, count: items.length };
  }
  return data;
}
