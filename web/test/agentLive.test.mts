// The orders of the Agent screen without a browser: what was taken back without a connection is taken back on the server too.
import { test } from "node:test";
import assert from "node:assert/strict";
import { local } from "./fakeBrowser.mts";

const g = globalThis as any;
g.$state = Object.assign((x: any) => x, { raw: (x: any) => x });
g.document ??= { visibilityState: "visible", documentElement: { classList: { toggle() {}, add() {}, remove() {} }, dataset: {}, style: { setProperty() {} } }, addEventListener() {} };
g.window ??= Object.assign(new EventTarget(), { matchMedia: () => new EventTarget(), location: { hash: "" } });
g.matchMedia ??= g.window.matchMedia;
const { api, ApiError } = await import("../src/lib/api.ts");
const { ours } = await import("../src/lib/browser.ts");

test("taken back while the connection was gone: the server hears it when it is there again", async () => {
  const asked: string[] = [];
  let down = true;
  (api as any).panel = async (_: string, q: any) => { if (down) throw new ApiError("network"); if (q.wait) await new Promise((r) => setTimeout(r, 20)); return { rev: "1", last: 0, machines: [] }; };
  (api as any).act = async (_: string, what: string, body: any) => { if (down) throw new ApiError("network"); asked.push(`${what} ${body.id ?? ""}`); return { ok: true }; };
  local.set(ours("agentOut.one"), JSON.stringify({ id: "one", machine: "m", kind: "send", session: "s", text: "x", at: Date.now(), body: {}, tried: true }));
  const { live, takeBack, follow, leave } = await import("../src/features/agent/live.svelte.ts");
  live.device = "d";
  await takeBack("s", { id: "one", where: "here" });
  assert.equal(JSON.parse(local.get(ours("agentOut.one"))!).gone, true);
  down = false;
  follow("");
  await new Promise((r) => setTimeout(r, 200));
  leave();
  assert.deepEqual(asked.filter((x) => !x.startsWith("away")), ["drop one"]);
  assert.equal(local.has(ours("agentOut.one")), false);
});
