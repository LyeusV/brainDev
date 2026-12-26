// What a screen shows: the server's answer, or while it does not answer what this device keeps (offline.ts), marked `kept`:
// that is to read only.
import { api, ApiError } from "./api";
import { answer } from "./offline";
import { nav } from "./nav.svelte";

export async function view<T = any>(name: string, query: Record<string, string> = {}): Promise<T & { kept?: number }> {
  const kept = nav.offline ? answer(name, query) : undefined;
  if (kept) return kept;
  if (nav.offline && nav.kept && name === "notes" && query.path) throw new ApiError("notKept");
  return api.panel(name, query);
}
