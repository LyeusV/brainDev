// The only way to the server: JSON in (a file as it is), JSON out, the CSRF token on every POST.
import { isOther } from "./browser";

export class ApiError extends Error {
  code: string; detail: string; status: number; data: any;
  constructor(code: string, detail = "", status = 0, data: any = null) {
    super(code);
    this.code = code; this.detail = detail; this.status = status; this.data = data;
  }
}

/** The server cannot take it now (no answer, login ran out, restarting, busy): the same request may go later. Any other
 *  refusal is about the request itself. */
export function later(e: unknown): boolean {
  if (!(e instanceof ApiError)) return false;
  return e.code === "network" || [401, 408, 429, 502, 503, 504].includes(e.status) || e.status >= 520
    || (e.status === 403 && !["notAllowed", "fileReadOnly", "cannotTrash"].includes(e.code));
}

const READ_MS = 30_000, WRITE_MS = 60_000;  // no answer by then counts as no connection: a page never waits for ever
let csrf = "";
export function setCsrf(token: string): void { csrf = token; }
let toOther = (): void => {};
/** run: another brain answers at this address now. Nothing is sent to it. */
export function onOther(run: () => void): void { toOther = run; }
let noAnswer = (): void => {};
/** run: a request got no answer (no connection, or the login ran out: its page is on another address). */
export function onNoAnswer(run: () => void): void { noAnswer = run; }
let files = 0;
export const uploading = (): boolean => files > 0;

async function call<T>(method: "GET" | "POST", path: string, body?: unknown, limit = method === "GET" ? READ_MS : WRITE_MS, again = true): Promise<T> {
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), limit), isFile = body instanceof Blob;
  let response: Response, data: any = null;
  if (isFile) files++;
  try {
    response = await fetch(path, {
      method,
      credentials: "same-origin",
      signal: stop.signal,
      headers: method === "POST" ? { "Content-Type": isFile ? "application/octet-stream" : "application/json", "X-Brain-CSRF": csrf } : {},
      body: method === "POST" ? (isFile ? body : JSON.stringify(body ?? {})) : undefined,
    });
    try { data = await response.json(); } catch { data = null; }
  } catch {
    if (path !== "/api/status") noAnswer();
    throw new ApiError("network");
  } finally {
    clearTimeout(timer);
    if (isFile) files--;
  }
  if (response.ok && data === null) throw new ApiError("network");  // a login or error page in between, not our server
  if (response.status >= 500 && data === null) { if (path !== "/api/status") noAnswer(); throw new ApiError("network"); }  // our server always answers in JSON: this is the tunnel's page (server down)
  if (method === "POST" && again && data?.error === "badCsrf") {  // the server was restarted: it has a new token
    const now = await call<{ csrf: string; brainId?: string }>("GET", "/api/status");
    if (isOther(now.brainId)) { toOther(); throw new ApiError("network"); }
    csrf = now.csrf;
    return call<T>(method, path, body, limit, false);
  }
  if (!response.ok) throw new ApiError(data?.error ?? "other", data?.detail ?? "", response.status, data);
  return data as T;
}
const fileMs = (file: Blob) => WRITE_MS + file.size / 20;  // 20 KB a second is a bad connection, not none

export const api = {
  get: <T = any>(path: string) => call<T>("GET", path),
  post: <T = any>(path: string, body?: unknown) => call<T>("POST", path, body),
  panel: <T = any>(name: string, query: Record<string, string> = {}, limit?: number) =>
    call<T>("GET", `/api/${name}` + (Object.keys(query).length ? "?" + new URLSearchParams(query) : ""), undefined, limit),
  act: <T = any>(panel: string, action: string, body: unknown = {}, limit?: number) => call<T>("POST", `/api/${panel}/${action}`, body, limit),
  /** A picture for a note, under the name this page gave it (file.name). id: sent again, it is kept once. */
  attach: (file: File, isPrivate: boolean, id: string) =>
    call<{ name: string }>("POST", "/api/files/attach?" + new URLSearchParams({ name: file.name, as: file.name, id, private: isPrivate ? "1" : "" }), file, fileMs(file)),
  /** A piece of a file that is on its way (lib/pieces.ts); have: how much of it the server has now. */
  part: (id: string, at: number, size: number, data: Blob) =>
    call<{ have: number }>("POST", "/api/capture/part?" + new URLSearchParams({ id, at: String(at), size: String(size) }), data, fileMs(data)),
  /** A file as it is, to a part of its own (features/). */
  send: <T = any>(path: string, file: File) => call<T>("POST", path, file, fileMs(file)),
  upload: <T = any>(file: File, query: Record<string, string>) =>
    call<T>("POST", "/api/capture/upload?" + new URLSearchParams({ ...query, name: file.name }), file, fileMs(file)),
};
