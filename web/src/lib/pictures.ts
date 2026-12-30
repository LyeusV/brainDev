// A picture, video or sound put into a note is sent first, then its text (![[name]]) goes where it was pasted. The editor may be
// closed by then, or another note open: the text still goes into the note it was pasted into.
import { api } from "./api";
import { capture, drop } from "./queue";
import { keep, kept, newId } from "./drafts";
import { kindOf } from "./kept";
import { settled, type Panel, type Version } from "./saver";

export const MOST = 20 * 1024 * 1024;  // bytes of one (runtime/web/app.py MAX_UPLOAD)

/** The text that shows it in the note. Its name is made here: without a connection the picture waits in the line (queue.ts)
 *  and the note already names it. Throws when it is refused, or can be neither sent nor kept. */
export async function sendPicture(file: File, isPrivate: boolean): Promise<string> {
  const now = new Date(), two = (n: number) => String(n).padStart(2, "0");
  const { kind, end } = kindOf(file) ?? { kind: "image", end: ".png" };
  if (file.size > MOST) throw { code: "over20" };
  const id = `${kind}-${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}-${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}-${newId().replace(/[^0-9a-z]/g, "").slice(-6)}`;
  const name = id + end, r = await capture({ id, kind: "file", panel: "files", text: name, note: "", target: isPrivate ? "private" : "attachments" }, file);
  if (r.refused) { drop(id); throw { code: r.refused }; }
  return `![[${r.out?.name ?? name}]]`;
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
