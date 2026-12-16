// Captures made while the server is unreachable (phone without signal) wait here and are sent later.
import { api, ApiError } from "./api";

type Item = { text: string; note: string; target: "inbox" | "private"; at: string };
const KEY = "brainWeb.captureQueue";

export function pending(): Item[] {
  try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; }
}
function save(items: Item[]): void {
  try { localStorage.setItem(KEY, JSON.stringify(items)); } catch { /* full or private mode */ }
}

export async function capture(item: Omit<Item, "at">): Promise<{ saved?: string; queued?: boolean }> {
  try {
    return await api.act("capture", "add", item);
  } catch (e) {
    if (e instanceof ApiError && e.code === "network") {
      save([...pending(), { ...item, at: new Date().toISOString() }]);
      return { queued: true };
    }
    throw e;
  }
}

export async function flush(): Promise<number> {
  let sent = 0;
  for (const item of pending()) {
    try {
      await api.act("capture", "add", { text: item.text, note: item.note, target: item.target });
      save(pending().filter((x) => x.at !== item.at));
      sent++;
    } catch (e) {
      if (e instanceof ApiError && e.code === "network") break;
      save(pending().filter((x) => x.at !== item.at)); // refused for good (too long ...): drop it
    }
  }
  return sent;
}
