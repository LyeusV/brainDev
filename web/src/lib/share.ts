// The phone's Share menu (manifest: share_target). The phone posts to /share; the service worker (sw.ts) keeps what came on this device and
// opens the page, which takes it once and shows it in a form. Nothing is sent before the user presses the button there: any other site could post to /share too.
const BOX = "brainShare", LIFE = 600_000, MAX = 20 * 1024 * 1024, MOST = 20;
export type Shared = { text: string; files: File[] };

/** One text of the three a phone sends; many apps put the address into the text already. */
export function sharedText(title: string, text: string, url: string): string {
  const out: string[] = [];
  for (const x of [title, text, url].map((s) => s.trim())) if (x && !out.some((y) => y.includes(x))) out.push(x);
  return out.filter((x, n) => !out.some((y, m) => m !== n && y.includes(x))).join("\n");
}
/** In the service worker. */
export async function keepShared(form: FormData): Promise<void> {
  const word = (key: string) => { const v = form.get(key); return typeof v === "string" ? v.slice(0, 100_000) : ""; };
  const files = form.getAll("files").filter((f): f is File => f instanceof File && f.size > 0 && f.size <= MAX).slice(0, MOST);
  await caches.delete(BOX);
  const box = await caches.open(BOX);
  await Promise.all(files.map((f, n) => box.put(`/share/${n}`, new Response(f))));
  await box.put("/share/list", new Response(JSON.stringify({ at: Date.now(), text: sharedText(word("title"), word("text"), word("url")), files: files.map((f) => ({ name: f.name, type: f.type, ms: f.lastModified })) })));
}
/** In the page: what came, once; null: nothing, or it is old. */
export async function takeShared(): Promise<Shared | null> {
  if (!("caches" in globalThis) || !(await caches.has(BOX))) return null;
  const box = await caches.open(BOX), list = await (await box.match("/share/list"))?.json().catch(() => null), files: File[] = [];
  if (list && Date.now() - list.at < LIFE) for (const [n, f] of list.files.entries()) {
    const blob = await (await box.match(`/share/${n}`))?.blob();
    if (blob) files.push(new File([blob], f.name || "file", { type: f.type, lastModified: f.ms }));
  }
  await caches.delete(BOX);
  return list && Date.now() - list.at < LIFE && (list.text || files.length) ? { text: list.text, files } : null;
}
