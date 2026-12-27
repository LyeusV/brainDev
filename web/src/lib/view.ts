// What a screen shows: the server's answer, or while it does not answer what this device keeps (offline.ts), marked `kept`
// (when it was fetched). What waits to be sent is put on it by the screens (overlay.ts).
import { api, ApiError } from "./api";
import { answer } from "./offline";
import { nav } from "./nav.svelte";
import { isFresh, isWaiting, landedAt, pending, waitingPath, whole } from "./queue";
import { waitingNote, type Op } from "./overlay";

/** The line, for overlay(). */
export const ops = (): Op[] => pending().map((x) => (isFresh(x.id) ? { ...x, fresh: true } : x));

export async function view<T = any>(name: string, query: Record<string, string> = {}, limit?: number): Promise<T & { kept?: number }> {
  if (name === "notes" && isWaiting(query.path ?? "")) {
    const x = ops().find((y) => y.kind === "note" && waitingPath(y.target, y.id) === query.path);
    if (x) {
      const all = await whole(x);  // a long one: the line holds only its beginning
      if (!all) throw new ApiError("lostHere");
      return waitingNote({ ...x, ...all.item });
    }
    const now = landedAt(query.path);
    if (!now) throw new ApiError("notFound");
    query = { ...query, path: now.path };
  }
  if (nav.offline && nav.kept) {
    const kept = await answer(name, query);
    if (kept) { nav.kept = kept.kept; return kept; }  // the line on top says how old this screen is
    if (name === "notes" || name === "files") throw new ApiError("notKept");
  }
  return api.panel(name, query, limit);
}
