// Service worker (server mode only). The page itself opens without a connection: it keeps the built page (html, scripts,
// styles, fonts). The network goes first, so a new version and the login page are always seen; the kept page is used when
// there is no answer. Pictures and PDFs in notes: when the server does not answer they come from what this device keeps
// (lib/offline.ts, only when that is switched on; encrypted, lib/box.ts) or from those that wait to be sent (lib/queue.ts).
// Nothing else under /api/ goes through here. Built into one file by vite.config.ts.
import { Box } from "./lib/box";
import { keepShared } from "./lib/share";
import { embedded, fileAt, MEDIA, partOf, rowOf, SHOWN, suffix, type Copy } from "./lib/kept";

declare const VERSION: string, FILES: string[];  // put in by vite.config.ts
const sw = self as any;
const CACHE = "brainPage-" + VERSION;

sw.addEventListener("install", (e: any) => {
  e.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    const page = await fetch("/", { cache: "reload" });
    if (!page.ok || page.redirected) throw new Error("no page");
    await cache.put("/", page);
    await cache.addAll(FILES);
    await sw.skipWaiting();
  })());
});

sw.addEventListener("activate", (e: any) => {
  e.waitUntil((async () => {
    for (const name of await caches.keys()) if (name.startsWith("brainPage-") && name !== CACHE) await caches.delete(name);
    await sw.clients.claim();
  })());
});

const late = () => new Promise<undefined>((done) => setTimeout(done, 6000));

async function page(request: Request): Promise<Response> {
  const kept = await (await caches.open(CACHE)).match("/");
  const net = fetch(request);
  net.catch(() => {});
  try {
    const r = await (kept ? Promise.race([net, late()]) : net);
    if (r && r.status < 500) return r;  // also a redirect to the login page
    return kept ?? (await net);
  } catch (err) {
    if (kept) return kept;
    throw err;
  }
}

const there = async (name: string): Promise<boolean> => (await indexedDB.databases?.())?.some((d) => d.name === name) ?? true;  // do not make one by looking

/** gone: the server says it has none: only one that waits to be sent is meant. range: the part a player asks for. */
async function picture(url: URL, gone: boolean, range: string | null): Promise<Response | null> {
  const name = url.searchParams.get("name"), type = (path: string) => SHOWN[suffix(path)] ?? MEDIA[suffix(path)];
  const answer = (all: Uint8Array<ArrayBuffer> | undefined, path: string) => {
    const p = all && partOf(range, all.length);
    return all ? new Response(p ? all.subarray(p[0], p[1] + 1) : all, { status: p ? 206 : 200, headers: { ...(p ? { "Content-Range": `bytes ${p[0]}-${p[1]}/${all.length}` } : {}), "Accept-Ranges": "bytes", "Content-Type": type(path) ?? "application/octet-stream", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'", "Cross-Origin-Resource-Policy": "same-origin", "X-Brain-Kept": "1" } }) : null;
  };
  if (!gone && await there("brainOffline")) {
    const box = new Box("brainOffline", () => ""), text = await box.text("list"), list: Copy | null = text ? JSON.parse(text) : null;
    const f = list && (name ? embedded(list, name, url.searchParams.get("from") ?? "") : fileAt(list, url.searchParams.get("path") ?? ""));
    const found = f && SHOWN[suffix(f[0])] ? answer((await box.get([rowOf(f)])).get(rowOf(f)), f[0]) : null;
    if (found) return found;
  }
  const id = name && type(name) ? name.slice(0, name.lastIndexOf(".")) : "";
  if (id) for (const db of (await indexedDB.databases?.()) ?? []) {  // the line of each brain (queue.ts); the name is this page's own
    const row = db.name?.startsWith("brainLine@") ? (await new Box(db.name, () => "").get([id])).get(id) : undefined;
    if (row) return answer(row, name!);
  }
  return null;
}

async function raw(request: Request, url: URL): Promise<Response> {
  const net = fetch(request.mode === "navigate" ? request.url : request, { credentials: "same-origin", redirect: "manual" });
  net.catch(() => {});
  const r = await Promise.race([net, late()]).catch(() => undefined);
  if (r && r.type !== "opaqueredirect" && r.status < 500 && r.status !== 404) return r;
  return (await picture(url, r?.status === 404, request.headers.get("Range")).catch(() => null)) ?? r ?? net;
}

async function shared(request: Request): Promise<Response> {
  try { await keepShared(await request.formData()); } catch { /* no room, or no form: the page opens without it */ }
  return Response.redirect("/#share", 303);
}

sw.addEventListener("fetch", (e: any) => {
  const url = new URL(e.request.url);
  if (e.request.method === "POST" && url.origin === location.origin && url.pathname === "/share" && e.request.mode === "navigate") return e.respondWith(shared(e.request));
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (e.request.mode === "navigate" && url.pathname === "/") e.respondWith(page(e.request));
  else if (url.pathname === "/api/files/raw") e.respondWith(raw(e.request, url));
  else if (FILES.includes(url.pathname)) e.respondWith((async () => (await (await caches.open(CACHE)).match(url.pathname)) ?? fetch(e.request))());
});
