// Service worker (server mode only): the page itself opens without a connection. It keeps only the built page (html,
// scripts, styles, fonts), never a note or anything under /api/ (what a
// device keeps to read is the page's own matter: lib/offline.ts). The network goes first, so a new version and the
// login page are always seen; the kept page is used when there is no answer.
const CACHE = "brainPage-aadb513c2807";
const FILES = ["/assets/Editor-CZjs4_Qx.js","/assets/force-graph-CMVLQy3H.js","/assets/index-BRVWEDtx.js","/assets/poppins-latin-400-normal-cpxAROuN.woff2","/assets/poppins-latin-500-normal-C8OXljZJ.woff2","/assets/poppins-latin-600-normal-zEkxB9Mr.woff2","/assets/poppins-latin-ext-400-normal-by3JarPu.woff2","/assets/poppins-latin-ext-500-normal-CK-6C4Hw.woff2","/assets/poppins-latin-ext-600-normal-CAhIAdZj.woff2","/icon.svg"];

self.addEventListener("install", (e) => {
  e.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    const page = await fetch("/", { cache: "reload" });
    if (!page.ok || page.redirected) throw new Error("no page");
    await cache.put("/", page);
    await cache.addAll(FILES);
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    for (const name of await caches.keys()) if (name.startsWith("brainPage-") && name !== CACHE) await caches.delete(name);
    await self.clients.claim();
  })());
});

async function page(request) {
  const kept = await (await caches.open(CACHE)).match("/");
  const net = fetch(request);
  net.catch(() => {});
  const late = new Promise((done) => setTimeout(done, 6000));
  try {
    const r = await (kept ? Promise.race([net, late]) : net);
    if (r && r.status < 500) return r;  // also a redirect to the login page
    return kept ?? (await net);
  } catch (err) {
    if (kept) return kept;
    throw err;
  }
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (e.request.mode === "navigate" && url.pathname === "/") e.respondWith(page(e.request));
  else if (FILES.includes(url.pathname)) e.respondWith((async () => (await (await caches.open(CACHE)).match(url.pathname)) ?? fetch(e.request))());
});
