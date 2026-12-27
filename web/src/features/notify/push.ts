// Notifications on this device (Web Push): the browser's push service only wakes the service worker (worker.ts), which fetches the text
// from the user's own server.
import { api } from "../../lib/api";
import { change, me } from "../devices/device";

export const possible = (): boolean => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const bytes = (key: string) => Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));

async function subscribed(): Promise<PushSubscription> {
  const worker = await navigator.serviceWorker.ready, there = await worker.pushManager.getSubscription(), { key } = await api.panel("notify");
  const own = there?.options.applicationServerKey;
  if (there && own && new Uint8Array(own).join() === bytes(key).join()) return there;
  await there?.unsubscribe();  // made for a server key that is gone
  return worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(key) });
}
type Now = { on: boolean; detail: boolean; seq: number };
async function tell(): Promise<Now> {
  const device = await me();
  if (!device) throw new Error("no device");
  const now: Now = await api.act("notify", "on", { device: device.id, endpoint: (await subscribed()).endpoint });
  await change({ push: true, seq: device.push ? device.seq : now.seq });
  return now;
}

/** false: the user (or the browser) said no. */
export async function switchOn(): Promise<boolean> {
  if ((await Notification.requestPermission()) !== "granted") return false;
  await tell();
  return true;
}
export async function switchOff(): Promise<void> {
  const device = await me();
  if (device) { await change({ push: false }); await api.act("notify", "off", { device: device.id }); }
  await gone();
}
async function gone(): Promise<void> {
  if (!possible()) return;
  const worker = await navigator.serviceWorker.getRegistration();
  await (await worker?.pushManager.getSubscription())?.unsubscribe();
}
/** At the page's start: the browser may have changed the address, or the part was switched off. */
export async function follow(on: boolean): Promise<void> {
  if (!possible()) return;
  const device = await me();
  if (!on) { await gone(); if (device?.push) await change({ push: false }); }
  else if (!device?.push) await gone();
  else if (Notification.permission === "granted") await tell();
}
