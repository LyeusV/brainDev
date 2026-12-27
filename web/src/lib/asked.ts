// How the device's own copy (offline.ts) asks the server; its requests do not count as "the server is gone".
import { api, ApiError } from "./api";
import type { Ask } from "./offline";

export const asked: Ask = {
  panel: (name, query, limit) => api.panel(name, query, limit),
  texts: (paths, limit) => api.act("offline", "texts", { paths }, limit),
  raw: async (path) => {
    let r: Response;
    try { r = await fetch("/api/files/raw?" + new URLSearchParams({ path }), { credentials: "same-origin", redirect: "manual", signal: AbortSignal.timeout(180_000) }); }
    catch { throw new ApiError("network"); }
    if (r.type === "opaqueredirect" || r.status >= 500) throw new ApiError("network");  // the login ran out
    if (!r.ok || r.headers.get("X-Brain-Kept")) throw new ApiError("notFound");
    return new Uint8Array(await r.arrayBuffer());
  },
};
