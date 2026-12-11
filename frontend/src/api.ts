// Thin client for the local StickFrame backend. Secrets never pass through here except as
// write-only form input sent to POST /api/secrets; the backend only ever returns masked status.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Any = any;

async function request<T = Any>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  const headers: Record<string, string> = { "X-StickFrame": "1" };
  let payload: BodyInit | undefined;
  if (form) payload = form;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const res = await fetch(`/api${path}`, { method, headers, body: payload });
  const ct = res.headers.get("content-type") || "";
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    if (ct.includes("json")) {
      const j = await res.json().catch(() => null);
      if (j?.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    }
    throw new ApiError(res.status, msg);
  }
  if (ct.includes("json")) return res.json();
  return (await res.text()) as unknown as T;
}

export const api = {
  get: <T = Any>(p: string) => request<T>("GET", p),
  post: <T = Any>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  put: <T = Any>(p: string, b?: unknown) => request<T>("PUT", p, b ?? {}),
  patch: <T = Any>(p: string, b?: unknown) => request<T>("PATCH", p, b ?? {}),
  del: <T = Any>(p: string) => request<T>("DELETE", p),
  upload: <T = Any>(p: string, form: FormData) => request<T>("POST", p, undefined, form),
};

export const fileUrl = (path: string, download = false) =>
  `/api/files?path=${encodeURIComponent(path)}${download ? "&download=true" : ""}`;

export const qs = (o: Record<string, string | number | boolean | undefined | null>) =>
  Object.entries(o)
    .filter(([, v]) => v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
    .join("&");

export const TERMINAL = ["COMPLETED", "FAILED", "CANCELLED"];

export function fmtTime(s: number | null | undefined): string {
  if (s === null || s === undefined || isNaN(s)) return "–";
  const m = Math.floor(s / 60);
  const r = s - m * 60;
  return m ? `${m}:${r.toFixed(1).padStart(4, "0")}` : `${r.toFixed(1)}s`;
}

export function fmtBytes(b: number): string {
  if (b > 1e9) return `${(b / 1e9).toFixed(1)} GB`;
  if (b > 1e6) return `${(b / 1e6).toFixed(1)} MB`;
  if (b > 1e3) return `${(b / 1e3).toFixed(0)} KB`;
  return `${b} B`;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
