const BASE = "/api/v1";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getToken(): string | null {
  return sessionStorage.getItem("credexis.token");
}
export function setToken(token: string | null) {
  if (token) sessionStorage.setItem("credexis.token", token);
  else sessionStorage.removeItem("credexis.token");
}

function detail(body: unknown): string {
  if (!body || typeof body !== "object") return "Request failed";
  const d = (body as { detail?: unknown }).detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d))
    return d.map((e: { loc?: string[]; msg?: string }) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
  return "Request failed";
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  const res = await fetch(BASE + path, { method: opts.method || (body ? "POST" : "GET"), headers, body });
  if (res.status === 401 && !path.startsWith("/auth/login")) {
    setToken(null);
    window.location.href = "/login";
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, detail(data));
  return data as T;
}

/** Fetch a protected file with the session token and open it in a new tab (no tokens in URLs). */
export async function openFile(path: string, download?: string) {
  const res = await fetch(BASE + path, { headers: { Authorization: `Bearer ${getToken() || ""}` } });
  if (!res.ok) throw new ApiError(res.status, "Could not open the file");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  if (download) a.download = download;
  else a.target = "_blank";
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
