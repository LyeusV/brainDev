// What this device has just changed on the server is put into its own copy (offline.ts) at once: when the connection goes
// again before the next look, the screens show it as it is now, and a change made then stands on that.
import { alsoScreen, keepAnswer, patch } from "./offline";
import { onArrived } from "./queue";
import { onSaved } from "./saver";

const SCREEN = { plans: "days", tasks: "tasks", trash: "items" } as Record<string, string>;
/** A screen of a switched-on part (features.ts) is kept too. list: the name of the list in its answers. */
export function keepScreen(panel: string, list: string): void { SCREEN[panel] = list; alsoScreen(panel); }

export function follow(): void {
  onSaved((v) => { if (typeof v.text === "string") patch(v.path, { text: v.text, hash: v.hash }).catch(() => {}); });
  onArrived((x, out, made) => {
    const panel = x.kind === "plan" ? "plans" : x.kind === "task" ? "tasks" : x.panel ?? "";
    if (SCREEN[panel] && Array.isArray(out?.[SCREEN[panel]])) keepAnswer(panel, out).catch(() => {});
    if (x.kind === "note" && made) patch(made.path, { text: x.text, hash: made.hash }).catch(() => {});
    if (x.kind === "act" && ["trash", "trashTask"].includes(x.action!)) patch(x.body.path, null).catch(() => {});
  });
}
