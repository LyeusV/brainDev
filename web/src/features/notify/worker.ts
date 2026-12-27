// The part of the service worker (src/sw.ts) for notifications: a push has no text, it is fetched here from the user's own server. When
// that cannot be (the login ran out, no answer), a general line is shown: a push without a notification costs the permission.
import { change, me } from "../devices/device";
import { words, type Notice } from "./words";

const sw = self as any;

async function told(): Promise<void> {
  const device = await me(), lang = /^tr/.test(navigator.language) ? "tr" : "en";
  let answer: { seq: number; lang: string; items: Notice[] } | null = null;
  if (device) try {
    const after = device.seq ?? 0, stop = new AbortController(), timer = setTimeout(() => stop.abort(), 15_000);
    const ask = async (n: number) => {
      const r = await fetch("/api/notify?" + new URLSearchParams({ device: device.id, after: String(n) }), { credentials: "same-origin", redirect: "manual", signal: stop.signal });
      return r.ok ? r.json() : null;
    };
    answer = await ask(after);
    if (answer && !answer.items.length && answer.seq > 0) answer = await ask(answer.seq - 1);  // an earlier push has shown it: the same one again, silent
    clearTimeout(timer);
    if (answer) await change({ seq: answer.seq });
  } catch { /* no answer: the general line */ }
  const items = answer?.items.length ? answer.items : [{ seq: 0, kind: "", at: 0 } as Notice], seen = device?.seq ?? 0;
  for (const n of items) {
    const { title, body, to } = words(n, answer?.lang ?? lang), again = n.seq !== 0 && n.seq <= seen;
    await sw.registration.showNotification(title, { body, tag: "brain-" + n.seq, silent: again, icon: "/icon-192.png", timestamp: n.at ? n.at * 1000 : Date.now(), data: { to } });
  }
}
sw.addEventListener("push", (e: any) => e.waitUntil(told()));

sw.addEventListener("notificationclick", (e: any) => {
  e.notification.close();
  const to = e.notification.data?.to ?? "/";
  e.waitUntil((async () => {
    const page = (await sw.clients.matchAll({ type: "window", includeUncontrolled: true }))[0];
    if (!page) return sw.clients.openWindow(to);
    await page.focus();
    if (to !== "/") await page.navigate(to).catch(() => {});
  })());
});
