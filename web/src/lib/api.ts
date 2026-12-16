// The only way to the server: JSON in, JSON out, the CSRF token on every POST.
export class ApiError extends Error {
  constructor(public code: string, public detail = "", public status = 0, public data: any = null) { super(code); }
}

let csrf = "";
export function setCsrf(token: string): void { csrf = token; }

async function call<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: method === "POST" ? { "Content-Type": "application/json", "X-Brain-CSRF": csrf } : {},
      body: method === "POST" ? JSON.stringify(body ?? {}) : undefined,
    });
  } catch {
    throw new ApiError("network");
  }
  let data: any = null;
  try { data = await response.json(); } catch { data = null; }
  if (!response.ok) throw new ApiError(data?.error ?? "other", data?.detail ?? "", response.status, data);
  return data as T;
}

export const api = {
  get: <T = any>(path: string) => call<T>("GET", path),
  post: <T = any>(path: string, body?: unknown) => call<T>("POST", path, body),
  panel: <T = any>(name: string, query: Record<string, string> = {}) =>
    call<T>("GET", `/api/${name}` + (Object.keys(query).length ? "?" + new URLSearchParams(query) : "")),
  act: <T = any>(panel: string, action: string, body: unknown = {}) => call<T>("POST", `/api/${panel}/${action}`, body),
};
