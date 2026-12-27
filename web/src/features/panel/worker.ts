// The part of the service worker (src/sw.ts) for free windows: without a connection the window comes from the copy on this device
// (lib/offline.ts keeps the Panel screen's last answer), with the same closed headers the server gives it (runtime/panel/window.py).
import { Box } from "../../lib/box";

const sw = self as any;
async function kept(path: string): Promise<Response | null> {
  const all = await indexedDB.databases?.();
  if (all && !all.some((d) => d.name === "brainOffline")) return null;
  const row = await new Box("brainOffline", () => "").text("screen:panel"), found = row ? JSON.parse(row).data.panels.find((p: any) => p.path === path)?.window : null;
  return found ? new Response(found.page, { headers: { "Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": found.csp, "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff", "X-DNS-Prefetch-Control": "off", "Connection-Allowlist": "()", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store" } }) : null;
}
sw.addEventListener("fetch", (e: any) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname !== "/api/panel/window") return;
  e.respondWith((async () => {
    const net = fetch(url.href, { credentials: "same-origin", redirect: "manual" });
    net.catch(() => {});
    const r = await Promise.race([net, new Promise<undefined>((done) => setTimeout(done, 6000))]).catch(() => undefined);
    if (r && r.type !== "opaqueredirect" && r.status < 500) return r;
    return (await kept(url.searchParams.get("path") ?? "").catch(() => null)) ?? r ?? net;
  })());
});
