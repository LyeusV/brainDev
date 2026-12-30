// What a device keeps, as the server would answer it: the list of all files (runtime/web/panels/offline.py) and their
// contents by hash. No browser storage here: the page (offline.ts) and the service worker (sw.ts, pictures) both use it.
export type FileRow = [path: string, size: number, modified: number, content: string, first: string];
export type Copy = { digest: string; files: FileRow[]; folders: string[]; pinned?: string[] };
export type Text = { text: string; hash: string; content: string; exact?: false };

const TEXT = [".md", ".txt", ".json", ".csv", ".yml", ".yaml", ".log", ".ini", ".toml"];  // runtime/web/panels/files.py
const MAX_TEXT = 1_000_000;
export const SHOWN: Record<string, string> = { ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
  ".bmp": "image/bmp", ".avif": "image/avif", ".pdf": "application/pdf" };
export const MEDIA: Record<string, string> = { ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm", ".3gp": "video/3gpp",
  ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".flac": "audio/flac" };

const ENDS = Object.entries({ ...SHOWN, ...MEDIA });

/** The kind of file and its ending, by its name, else by what the device says it is; null: a note cannot show it. */
export function kindOf(file: { name: string; type: string }): { kind: string; end: string } | null {
  const end = /\.\w{2,4}$/.exec(file.name)?.[0].toLowerCase(), type = file.type.split(";")[0].replace("audio/x-m4a", "audio/mp4").replace("audio/mp3", "audio/mpeg");
  const found = ENDS.find(([e]) => e === end) ?? ENDS.find(([, x]) => x === type);
  const kind = found?.[1].split("/")[0] ?? "";
  return found && kind !== "application" ? { kind, end: found[0] } : null;
}

/** The first and the last byte of a Range header; null: the whole file. */
export function partOf(range: string | null, size: number): [number, number] | null {
  const m = /^bytes=(\d+)-(\d*)$/.exec(range ?? "");
  return m && +m[1] < size && (!m[2] || +m[2] >= +m[1]) ? [+m[1], Math.min(m[2] ? +m[2] : size - 1, size - 1)] : null;
}
export const suffix = (path: string): string => /\.[^./]*$/.exec(path)?.[0].toLowerCase() ?? "";
export const isText = (path: string): boolean => TEXT.includes(suffix(path));
const name = (path: string) => path.slice(path.lastIndexOf("/") + 1);
const parent = (path: string) => (path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "");
export const isPrivate = (path: string): boolean => path.toLowerCase().split("/").includes("private");
export const TEXT_ROW = "text:", FILE_ROW = "file:";
/** Where the content of a file is kept (box.ts): by its hash, so a renamed file is not fetched again. */
export const rowOf = (f: FileRow): string => (isText(f[0]) ? TEXT_ROW : FILE_ROW) + f[3];
export const fileAt = (k: Copy, path: string): FileRow | undefined => k.files.find((f) => f[0] === path);

export function tree(k: Copy): any {
  return { folders: k.folders, pinned: k.pinned ?? [], notes: k.files.filter(([path]) => suffix(path) === ".md").map(([path, , modified, , first]) =>
    ({ path, folder: parent(path), name: name(path).slice(0, -3), title: name(path).slice(0, -3), preview: first, modified, private: isPrivate(path) })) };
}

export function note([path, , modified]: FileRow, t: Text): any {
  return { path, title: name(path).replace(/\.md$/i, ""), text: t.text, hash: t.hash, modified, private: isPrivate(path) };
}

const shownAs = ([path, , , content]: FileRow): string => (!content || !SHOWN[suffix(path)] ? "" : suffix(path) === ".pdf" ? "pdf" : "image");

/** A folder as the Files screen shows it; undefined: there is none. */
export function folder(k: Copy, path: string): any {
  if (path && !k.folders.includes(path)) return undefined;
  const inside = (p: string) => parent(p) === path;
  const dirs = k.folders.filter(inside).map((d) => {
    const under = k.files.filter((f) => f[0].startsWith(d + "/"));
    return { name: name(d), path: d, dir: true, size: 0, modified: Math.max(0, ...under.map((f) => f[2])), text: false, shown: "",
      count: under.filter((f) => parent(f[0]) === d).length + k.folders.filter((x) => parent(x) === d).length };
  });
  const files = k.files.filter((f) => inside(f[0])).map((f) => ({ name: name(f[0]), path: f[0], dir: false, size: f[1], modified: f[2],
    text: isText(f[0]), shown: shownAs(f), count: 0, content: f[3] }));
  const order = (a: any, b: any) => (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : 1);
  return { kind: "dir", path, entries: [...dirs.sort(order), ...files.sort(order)], tree: k.folders };
}

export function file(f: FileRow, t: Text | undefined): any {
  const open = t && t.exact !== false && f[1] <= MAX_TEXT;
  return { kind: "file", path: f[0], name: name(f[0]), size: f[1], modified: f[2], private: isPrivate(f[0]), text: open ? t.text : null,
    hash: open ? t.hash : "", shown: shownAs(f), content: f[3], ...(t && t.exact === false ? { notUtf8: true } : {}) };
}

function clean(path: string): string {
  const out: string[] = [];
  for (const p of path.split("/")) { if (p === "..") out.pop(); else if (p && p !== ".") out.push(p); }
  return out.join("/");
}
/** The file a note's ![[wanted]] or [[wanted.pdf]] means, as the server finds it (files.embedded): next to the note, from the
 *  brain's root, else the one of that name anywhere, attachments first, then the shortest path. */
export function embedded(k: Copy, wanted: string, from: string): FileRow | undefined {
  const asked = wanted.replace(/\\/g, "/").trim(), beside = fileAt(k, clean(parent(from) + "/" + asked)) ?? fileAt(k, clean(asked));
  if (beside) return beside;
  const end = "/" + clean(asked).toLowerCase();
  for (const top of ["attachments/", "private/attachments/", ""]) {
    const found = k.files.filter(([p]) => p.startsWith(top) && ("/" + p).toLowerCase().endsWith(end))
      .sort((a, b) => a[0].split("/").length - b[0].split("/").length || (a[0] < b[0] ? -1 : 1));
    if (found.length) return found[0];
  }
  return undefined;
}

const folded = (s: string) => s.toLocaleLowerCase("tr").replace(/[ıi̇]/g, "i").normalize("NFKD").replace(/\p{M}/gu, "");
/** All words must be there; the newest first. texts: path -> text, as they are kept. */
export function search(notes: { path: string; modified: number; text: string }[], q: string): any {
  const words = folded(q).split(/\s+/).filter(Boolean);
  if (q.trim().length < 2) return { q: q.trim(), results: [], more: false };
  const found = notes.filter((n) => { const hay = folded(n.path + "\n" + n.text); return words.every((w) => hay.includes(w)); })
    .sort((a, b) => b.modified - a.modified);
  return { q: q.trim(), more: found.length > 30, results: found.slice(0, 30).map((n) => {
    const at = folded(n.text).indexOf(words[0]), start = Math.max(0, at - 70);
    return { path: n.path, hits: 1, snippet: (start ? "..." : "") + n.text.slice(start, start + 220).split(/\s+/).join(" ") };
  }) };
}

/** The plans as the server would tell them on this day: they may have been kept yesterday. */
export function plansOn(plans: any, day: string): any {
  const all = new Map<string, any>(plans.days.map((d: any) => [d.day, d]));
  if (!all.has(day)) all.set(day, { day, path: `plans/plan-${day}.md`, items: [], open: 0 });
  const days = [...all.values()].map((d) => ({ ...d, today: d.day === day, later: d.day > day }));
  const up = (a: any, b: any) => (a.day < b.day ? -1 : 1);
  return { ...plans, today: day, days: [...days.filter((d) => d.today), ...days.filter((d) => d.later).sort(up),
    ...days.filter((d) => !d.today && !d.later).sort(up).reverse()] };
}
export const lateOn = (x: any, day: string): string => (!/^\d{4}-\d\d-\d\d$/.test(x.due ?? "") || x.status === "done" ? "" : x.due < day ? "late" : x.due === day ? "today" : "");
export const tasksOn = (tasks: any, day: string): any => ({ ...tasks, today: day, tasks: tasks.tasks.map((x: any) => ({ ...x, late: lateOn(x, day) })) });
