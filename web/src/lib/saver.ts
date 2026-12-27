// Saving an edited note or file. One save at a time per note; the next one is written on the version the last one made.
// A save whose answer was lost may have arrived: its text on the server is ours, no conflict with oneself.
import { api, ApiError, later } from "./api";

export type Panel = "notes" | "files";
export type Version = { path: string; text: string | null; hash: string };
const lines = new Map<string, Promise<unknown>>();
const unsure = new Map<string, Set<string>>();  // texts sent without an answer

/** After the saves of this note that are running now, but not for ever. */
export async function settled(name: string): Promise<void> {
  const line = lines.get(name);
  if (!line) return;
  let timer: ReturnType<typeof setTimeout>;
  await Promise.race([line, new Promise((r) => { timer = setTimeout(r, 8000); })]);
  clearTimeout(timer!);
}
/** The text on the server is one this page sent (its answer was lost). */
export const isOurs = (name: string, text: string | null): boolean => text !== null && !!unsure.get(name)?.has(text);

let onDone = (_: Version): void => {};
/** run: a save arrived (lib/follow.ts). */
export function onSaved(run: (v: Version) => void): void { onDone = run; }

/** Save text over the version hash. ApiError changedMeanwhile: another version is there; nothing was written. */
export async function put<V extends Version>(panel: Panel, path: string, text: string, hash: string, keepOther = false): Promise<V> {
  const name = `${panel}:${path}`, send = (base: string) => api.act<V>(panel, "save", { path, text, hash: base, keepOther });
  const done = (v: V) => { unsure.delete(name); onDone(v); return v; };
  try {
    return done(await send(hash));
  } catch (e) {
    if (later(e)) unsure.set(name, (unsure.get(name) ?? new Set()).add(text));
    if (!(e instanceof ApiError && e.code === "changedMeanwhile" && unsure.has(name))) throw e;
    const now = await api.panel<V>(panel, { path });
    if (!isOurs(name, now.text)) throw e;
    return done(await send(now.hash));
  }
}

/** The saves of one opened note, from the version it was opened at. */
export class Writer<V extends Version> {
  readonly panel: Panel; readonly path: string; hash: string;
  constructor(panel: Panel, path: string, hash: string) { this.panel = panel; this.path = path; this.hash = hash; }
  save(text: string, keepOther = false): Promise<V> {
    const name = `${this.panel}:${this.path}`;
    const job = Promise.resolve(lines.get(name)).then(() => put<V>(this.panel, this.path, text, this.hash, keepOther))
      .then((v) => { this.hash = v.hash; return v; });
    const line = job.then(() => {}, () => {}).then(() => { if (lines.get(name) === line) lines.delete(name); });
    lines.set(name, line);
    return job;
  }
}
