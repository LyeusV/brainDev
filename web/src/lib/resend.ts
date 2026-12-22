// Edited notes and files whose save did not arrive (drafts.ts): sent again when the server is there. Never over a newer
// text: a note that changed meanwhile keeps its draft, and the page asks when it is opened.
import { api } from "./api";
import { allKept, forget, kept } from "./drafts";

const open = new Set<string>();  // a draft on the screen is saved by its own screen
export function onScreen(name: string, on: boolean): void { if (on) open.add(name); else open.delete(name); }

export async function resend(): Promise<number> {
  let sent = 0;
  for (const panel of ["notes", "files"]) {
    for (const { name, draft } of allKept(panel + ":")) {
      if (open.has(name)) continue;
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
