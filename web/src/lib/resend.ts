// Edited notes and files whose save did not arrive (drafts.ts): sent again when the server is there. Never over a newer
// text: a note that changed meanwhile keeps its draft, and the page asks when it is opened. The text of a file that is gone
// becomes a note (a note that is gone: the Notes screen asks).
import { later } from "./api";
import { allKept, forgetEntry, free, lookAround, onDrafts } from "./drafts";
import { put, settled } from "./saver";
import { capture, isWaiting, settleNames } from "./queue";

const refused = new Set<string>();  // not asked again until the text changes
let watchers: (() => void)[] = [];
/** Texts the server did not take because their note or file changed elsewhere (or is gone): only the user can say what becomes of
 *  them, on the screen of that note. */
export function stuck(): { panel: "notes" | "files"; path: string }[] {
  const names = [...allKept("notes:"), ...allKept("files:")].filter((e) => refused.has(e.key + e.draft.at)).map((e) => e.name);
  return [...new Set(names)].map((n) => ({ panel: n.slice(0, 5) as "notes" | "files", path: n.slice(6) }));
}
export function onStuck(run: () => void): () => void {
  const off = onDrafts(run);
  watchers.push(run);
  return () => { off(); watchers = watchers.filter((w) => w !== run); };
}

export async function resend(): Promise<number> {
  await lookAround();
  settleNames();
  let sent = 0;
  for (const panel of ["notes", "files"] as const) {
    for (const entry of allKept(panel + ":")) {
      const { name, draft, key } = entry, mark = key + draft.at;
      if (refused.has(mark) || isWaiting(name)) continue;  // its note is in the line first
      await settled(name);
      if (!free(entry)) continue;  // looked at now: opened meanwhile, it is its screen's
      try {
        await put(panel, name.slice(panel.length + 1), draft.text, draft.hash ?? "");
        forgetEntry(entry);
        sent++;
      } catch (e) {
        if (later(e)) return sent;
        if (panel === "files" && (e as { code?: string }).code === "notFound") {
          const secret = name.toLowerCase().slice(6).split("/").includes("private");
          try { await capture({ kind: "note", text: draft.text, note: "", target: secret ? "private" : "notes" }); }
          catch { return sent; }
          forgetEntry(entry);
          sent++;
          continue;
        }
        refused.add(mark);
        watchers.forEach((w) => w());
      }
    }
  }
  return sent;
}
