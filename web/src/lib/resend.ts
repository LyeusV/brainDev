// Edited notes and files whose save did not arrive (drafts.ts): sent again when the server is there. Never over a newer
// text: a note that changed meanwhile keeps its draft, and the page asks when it is opened.
import { api } from "./api";
import { allKept, forget, kept } from "./drafts";

// A draft on the screen is saved by its own screen. Other tabs know it by a lock that ends with the tab (navigator.locks;
// a browser without it knows only its own tab).
const OPEN = "brainWeb.open.";
const open = new Map<string, () => void>();
const locks = () => (typeof navigator !== "undefined" ? navigator.locks : undefined);
export function onScreen(name: string, on: boolean): void {
  open.get(name)?.();
  open.delete(name);
  if (!on) return;
  let end = () => {};
  const closed = new Promise<void>((done) => { end = done; });
  open.set(name, end);
  locks()?.request(OPEN + name, { mode: "shared" }, () => closed).catch(() => {});
}
export async function openNow(): Promise<Set<string>> {
  const held = (await locks()?.query().catch(() => null))?.held ?? [];
  return new Set([...open.keys(), ...held.filter((x) => x.name?.startsWith(OPEN)).map((x) => x.name!.slice(OPEN.length))]);
}

export async function resend(): Promise<number> {
  let sent = 0;
  for (const panel of ["notes", "files"]) {
    for (const { name, draft } of allKept(panel + ":")) {
      if ((await openNow()).has(name)) continue;
      const path = name.slice(panel.length + 1);
      try {
        await api.act(panel, "save", { path, text: draft.text, hash: draft.hash });
        if (kept(name)?.at === draft.at) forget(name);
        sent++;
      } catch (e: any) {
        if (e?.code === "network") return sent;
      }
    }
  }
  return sent;
}
