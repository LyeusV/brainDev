// Edited notes and files whose save did not arrive (drafts.ts): sent again when the server is there. Never over a newer
// text: a note that changed meanwhile keeps its draft, and the page asks when it is opened.
import { later } from "./api";
import { allKept, forgetEntry, free, lookAround } from "./drafts";
import { put, settled } from "./saver";

const refused = new Set<string>();  // not asked again until the text changes

export async function resend(): Promise<number> {
  await lookAround();
  let sent = 0;
  for (const panel of ["notes", "files"] as const) {
    for (const entry of allKept(panel + ":")) {
      const { name, draft, key } = entry, mark = key + draft.at;
      if (refused.has(mark)) continue;
      await settled(name);
      if (!free(entry)) continue;  // looked at now: opened meanwhile, it is its screen's
      try {
        await put(panel, name.slice(panel.length + 1), draft.text, draft.hash ?? "");
        forgetEntry(entry);
        sent++;
      } catch (e) {
        if (later(e)) return sent;
        refused.add(mark);
      }
    }
  }
  return sent;
}
