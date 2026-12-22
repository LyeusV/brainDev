// A picture pasted into a note is sent first, then its text (![[name]]) goes where it was pasted. The editor may be
// closed by then, or another note open: the text still goes into the note it was pasted into.
import { api, later } from "./api";
import { capture } from "./queue";
import { keep, kept, newId } from "./drafts";
import { settled, type Panel, type Version } from "./saver";

/** Sent again by itself on a weak connection; throws when it cannot be sent. */
export async function sendPicture(file: File, isPrivate: boolean, waits = [2000, 6000]): Promise<string> {
  const id = newId();
  for (const wait of waits) {
    try { return await api.attach(file, isPrivate, id); } catch (e) { if (!later(e)) throw e; }
    await new Promise((r) => setTimeout(r, wait));
  }
  return api.attach(file, isPrivate, id);
}

/** insert into text at the place `at` of the text it was pasted into (was); that text is another one now: at its end. */
export function putIn(text: string, was: string, at: number, insert: string): string {
  if (text === was) return text.slice(0, at) + insert + text.slice(at);
  return text + (text && !text.endsWith("\n") ? "\n" : "") + insert;
}

/** A note that is on no screen: change its kept text, else the note itself, never over a version that came in between.
 *  When neither can be reached, a waiting quick note holds the picture and names the note. */
export async function addLater(panel: Panel, path: string, insert: string, change: (text: string) => string): Promise<void> {
  const name = `${panel}:${path}`;
  await settled(name);
  const d = kept(name);
  if (d && keep(name, { ...d, text: change(d.text) })) return;
  for (let n = 0; n < 5; n++) {
    try {
      const now = await api.panel<Version>(panel, { path });
      await api.act(panel, "save", { path, text: change(now.text ?? ""), hash: now.hash });
      return;
    } catch (e: any) { if (e?.code !== "changedMeanwhile") break; }
  }
  const isPrivate = path.toLowerCase().split("/").includes("private"), note = path.slice(path.lastIndexOf("/") + 1).replace(/\.md$/, "");
  await capture({ kind: "note", text: `${insert.trim()}\n[[${note}]]\n`, note: "", target: isPrivate ? "private" : "notes" });
}
