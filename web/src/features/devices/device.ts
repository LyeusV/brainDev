// Who this device is: a key pair made here. The private key cannot be taken out of the browser, so nobody can copy it; with it the device
// signs what it says (runtime/devices/panel.py) and, once a computer has approved it, the work it gives (runtime/devices/codes.py). In a
// database of its own; also read by the service worker (features/notify/worker.ts), so no Svelte and no localStorage here.
export type Me = { id: string; pub: string; key: CryptoKey; name: string; push?: boolean; seq?: number };
const DB = "brainDevice", STORE = "me";

function within<T>(mode: IDBTransactionMode, step: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  return new Promise((resolve, reject) => {
    const opening = indexedDB.open(DB, 1);
    opening.onupgradeneeded = () => { opening.result.createObjectStore(STORE); };
    opening.onerror = () => reject(opening.error);
    opening.onsuccess = () => {
      const db = opening.result, tx = db.transaction(STORE, mode), asked = step(tx.objectStore(STORE));
      db.onversionchange = () => db.close();
      tx.oncomplete = () => { db.close(); resolve(asked.result as T); };
      tx.onabort = tx.onerror = () => { db.close(); reject(tx.error); };
    };
  });
}
export const possible = (): boolean => typeof indexedDB !== "undefined" && typeof crypto !== "undefined" && !!crypto.subtle;
export const b64 = (bytes: ArrayBuffer | Uint8Array): string => btoa(String.fromCharCode(...new Uint8Array(bytes as ArrayBuffer))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const utf8 = (text: string) => new TextEncoder().encode(text);

/** This device, or undefined when it has no key yet. */
export const me = async (): Promise<Me | undefined> => (possible() ? within<Me | undefined>("readonly", (s) => s.get("me")).catch(() => undefined) : undefined);
export async function change(now: Partial<Me>): Promise<void> {
  const was = await me();
  if (was) await within("readwrite", (s) => s.put({ ...was, ...now }, "me"));
}
export const forgetMe = (): Promise<void> => new Promise((done) => {
  if (!possible()) { done(); return; }
  const gone = indexedDB.deleteDatabase(DB);
  gone.onsuccess = gone.onerror = gone.onblocked = () => done();
});

async function made(): Promise<Me> {
  const there = await me();
  if (there) return there;
  const pair = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, false, ["sign", "verify"]);
  const raw = await crypto.subtle.exportKey("raw", pair.publicKey);
  const id = b64((await crypto.subtle.digest("SHA-256", raw)).slice(0, 16));
  await within("readwrite", (s) => s.add({ id, pub: b64(raw), key: pair.privateKey, name: nameOf(navigator.userAgent) }, "me")).catch(() => {});
  return (await me())!;  // another tab may have been first
}
export async function sign(text: string): Promise<string> {
  return b64(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, (await made()).key, utf8(text)));
}

/** "Chrome · Android": what the list calls it until the user names it. */
export function nameOf(agent: string): string {
  const pick = (all: [RegExp, string][]) => all.find(([re]) => re.test(agent))?.[1];
  const browser = pick([[/Edg/, "Edge"], [/OPR/, "Opera"], [/SamsungBrowser/, "Samsung Internet"], [/Firefox|FxiOS/, "Firefox"], [/Chrome|CriOS/, "Chrome"], [/Safari/, "Safari"]]) ?? "Browser";
  const system = pick([[/Android/, "Android"], [/iPhone/, "iPhone"], [/iPad/, "iPad"], [/Windows/, "Windows"], [/Mac OS/, "Mac"], [/CrOS/, "ChromeOS"], [/Linux/, "Linux"]]);
  return system ? `${browser} · ${system}` : browser;
}

/** What the page sends the server at its start: signed over the session's token, so it is worth nothing elsewhere. */
export async function greeting(csrf: string, lang: string): Promise<{ pub: string; name: string; lang: string; csrf: string; sig: string }> {
  const { pub, name } = await made();
  return { pub, name, lang, csrf, sig: await sign(`brain-hello|${csrf}`) };
}

/** What stands for the code that a computer shows; the code itself never leaves this device (the same as codes.proof). */
export async function proof(code: string, machine: string): Promise<string> {
  const plain = code.toUpperCase().replace(/[^0-9A-Z]/g, "");
  const base = await crypto.subtle.importKey("raw", utf8(plain), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: utf8(`brain-device|${machine}`), iterations: 200_000 }, base, 256);
  const key = await crypto.subtle.importKey("raw", bits, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const out = new Uint8Array(await crypto.subtle.sign("HMAC", key, utf8((await made()).pub)));
  return [...out].map((x) => x.toString(16).padStart(2, "0")).join("");
}
