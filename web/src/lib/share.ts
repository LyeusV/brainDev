// The phone's Share menu (manifest: share_target). The phone posts to /share; the service worker (sw.ts) keeps what came on this device and
// opens the page, which shows it in a form. Files stay kept until the form lets them go: a second share loads the page anew. Nothing is sent
// before the user presses the button there, and the page says where it came from: any other site could post to /share too.
const BOX = "brainShare", LIST = "/share/list", LIFE = 600_000, MAX = 95 * 1024 * 1024, MOST = 20;
/** left: names of files that were not taken. fresh: it came just now, not before the page was loaded anew. */
export type Shared = { text: string; files: File[]; left?: string[]; fresh?: boolean };
type Row = { id: string; name: string; type: string; ms: number };
type List = { at: number; text: string; left: string[]; fresh: boolean; files: Row[] };

/** One text of the three a phone sends; many apps put the address into the text already. */
export function sharedText(title: string, text: string, url: string): string {
  const out: string[] = [];
  for (const x of [title, text, url].map((s) => s.trim())) if (x && !out.some((y) => y.includes(x))) out.push(x);
  return out.filter((x, n) => !out.some((y, m) => m !== n && y.includes(x))).join("\n");
}
async function read(): Promise<List | null> {
  if (!("caches" in globalThis) || !(await caches.has(BOX))) return null;
  const list = await (await (await caches.open(BOX)).match(LIST))?.json().catch(() => null);
  if (list && Date.now() - list.at < LIFE) return list;
  await caches.delete(BOX);
  return null;
}
async function write(list: List): Promise<void> {
  if (!list.files.length && !list.text && !list.left.length) await caches.delete(BOX);
  else await (await caches.open(BOX)).put(LIST, new Response(JSON.stringify(list)));
}
/** In the service worker. */
export async function keepShared(form: FormData): Promise<void> {
  const word = (key: string) => { const v = form.get(key); return typeof v === "string" ? v.slice(0, 100_000) : ""; };
  const was = await read(), before = was?.files ?? [], came = form.getAll("files").filter((f): f is File => f instanceof File && !!(f.name || f.size));
  const files: Row[] = [], left: string[] = [], box = await caches.open(BOX);
  for (const f of came) {
    if (!f.size || f.size > MAX || before.length + files.length >= MOST) { left.push(f.name || "?"); continue; }
    const id = crypto.randomUUID();
    await box.put(`/share/${id}`, new Response(f));
    files.push({ id, name: f.name, type: f.type, ms: f.lastModified });
  }
  await write({ at: Date.now(), text: [was?.text, sharedText(word("title"), word("text"), word("url"))].filter(Boolean).join("\n\n"), left: [...(was?.left ?? []), ...left], fresh: true, files: [...before, ...files] });
}
const ids = new Map<File, string>();
/** In the page: what came; null: nothing, or it is old. The text comes once: the form keeps it itself. */
export async function takeShared(): Promise<Shared | null> {
  const list = await read(), files: File[] = [];
  if (!list) return null;
  const box = await caches.open(BOX);
  for (const f of list.files) {
    const blob = await (await box.match(`/share/${f.id}`))?.blob();
    if (!blob) continue;
    const file = new File([blob], f.name || "file", { type: f.type, lastModified: f.ms });
    ids.set(file, f.id);
    files.push(file);
  }
  await write({ ...list, text: "", left: [], fresh: false });
  return list.text || files.length || list.left.length ? { text: list.text, files, left: list.left, fresh: list.fresh } : null;
}
let last: Promise<void> = Promise.resolve();
/** The form has only these files left: the others are sent, handed on or taken off. */
export function releaseShared(kept: File[]): Promise<void> {
  const stay = kept.map((f) => ids.get(f)), gone = [...ids].filter(([, id]) => !stay.includes(id));
  for (const [f] of gone) ids.delete(f);
  if (!gone.length) return last;
  return (last = last.then(async () => {
    const list = await read(), away = gone.map(([, id]) => id);
    if (!list) return;
    const box = await caches.open(BOX);
    for (const id of away) await box.delete(`/share/${id}`);
    await write({ ...list, files: list.files.filter((f) => !away.includes(f.id)) });
  }).catch(() => {}));
}
