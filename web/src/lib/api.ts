// The only way to the server: JSON in (a file as it is), JSON out, the CSRF token on every POST.
export class ApiError extends Error {
  code: string; detail: string; status: number; data: any;
  constructor(code: string, detail = "", status = 0, data: any = null) {
    super(code);
    this.code = code; this.detail = detail; this.status = status; this.data = data;
  }
}

let csrf = "";
export function setCsrf(token: string): void { csrf = token; }

async function call<T>(method: "GET" | "POST", path: string, body?: unknown, again = true): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: method === "POST" ? { "Content-Type": body instanceof Blob ? "application/octet-stream" : "application/json", "X-Brain-CSRF": csrf } : {},
      body: method === "POST" ? (body instanceof Blob ? body : JSON.stringify(body ?? {})) : undefined,
    });
  } catch {
    throw new ApiError("network");
  }
  let data: any = null;
  try { data = await response.json(); } catch { data = null; }
  if (response.ok && data === null) throw new ApiError("network");  // a login or error page in between, not our server
  if (method === "POST" && again && data?.error === "badCsrf") {  // the server was restarted: it has a new token
    csrf = (await call<{ csrf: string }>("GET", "/api/status")).csrf;
    return call<T>(method, path, body, false);
  }
  if (!response.ok) throw new ApiError(data?.error ?? "other", data?.detail ?? "", response.status, data);
  return data as T;
}

export const api = {
  get: <T = any>(path: string) => call<T>("GET", path),
  post: <T = any>(path: string, body?: unknown) => call<T>("POST", path, body),
  panel: <T = any>(name: string, query: Record<string, string> = {}) =>
    call<T>("GET", `/api/${name}` + (Object.keys(query).length ? "?" + new URLSearchParams(query) : "")),
  act: <T = any>(panel: string, action: string, body: unknown = {}) => call<T>("POST", `/api/${panel}/${action}`, body),
  /** A picture for a note; the answer is the text that shows it there. */
  attach: async (file: File, isPrivate: boolean): Promise<string> => {
    const type = file.type.split("/")[1]?.replace("jpeg", "jpg") || "png";
    const name = /\.\w+$/.test(file.name) ? file.name : `image.${type}`;
    const out = await call<{ name: string }>("POST", "/api/files/attach?" + new URLSearchParams({ name, private: isPrivate ? "1" : "" }), file);
    return `![[${out.name}]]`;
  },
  upload: <T = any>(file: File, query: Record<string, string>) =>
    call<T>("POST", "/api/capture/upload?" + new URLSearchParams({ ...query, name: file.name }), file),
};
