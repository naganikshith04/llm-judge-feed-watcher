import type {
  AlertRow,
  ChangeDetail,
  ChangeSummary,
  EvalResult,
  Health,
  Label,
  Rule,
  RuleInput,
  SeriesPoint,
  Source,
} from "./types.ts";

export const API_BASE: string =
  (typeof process !== "undefined" && process.env.NEXT_PUBLIC_API_URL) || "http://127.0.0.1:8000";

export type ErrorKind = "validation" | "blocked" | "not_found" | "server" | "network" | "unknown";

export class ApiError extends Error {
  kind: ErrorKind;
  status: number;
  constructor(kind: ErrorKind, status: number, message: string) {
    super(message);
    this.kind = kind;
    this.status = status;
  }
}

function detailText(body: string): string {
  try {
    const parsed = JSON.parse(body) as { detail?: unknown };
    const d = parsed.detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) {
      return d
        .map((e) => {
          const item = e as { loc?: unknown[]; msg?: string };
          const where = Array.isArray(item.loc) ? item.loc.filter((x) => x !== "body").join(".") : "";
          return where ? `${where}: ${item.msg ?? "invalid"}` : (item.msg ?? "invalid");
        })
        .join("; ");
    }
  } catch {
    /* not JSON */
  }
  return body.slice(0, 200);
}

/** Pure mapping from an HTTP failure to a typed error. */
export function errorFromResponse(status: number, body: string): ApiError {
  const text = detailText(body);
  if (status === 422) return new ApiError("validation", status, text || "The input was not valid.");
  if (status === 400) return new ApiError("blocked", status, text || "The request was refused.");
  if (status === 404) return new ApiError("not_found", status, text || "Not found.");
  if (status >= 500) return new ApiError("server", status, text || "The watcher API failed.");
  return new ApiError("unknown", status, text || `Unexpected status ${status}.`);
}

export function describeError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.kind === "network") {
      return `Cannot reach the watcher API at ${API_BASE}. Start it with make dev, then retry.`;
    }
    return err.message;
  }
  return err instanceof Error ? err.message : "Something went wrong.";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_BASE + path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError("network", 0, "network error");
  }
  const text = await res.text();
  if (!res.ok) throw errorFromResponse(res.status, text);
  return (text ? JSON.parse(text) : null) as T;
}

export interface ChangeQuery {
  source_id?: number;
  label?: Label | "unjudged";
  status?: string;
  alerted?: boolean;
  q?: string;
  limit?: number;
  offset?: number;
}

export function queryString(q: ChangeQuery): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q)) {
    if (v !== undefined && v !== "" && v !== null) p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

export const api = {
  health: () => request<Health>("/health"),
  sources: () => request<Source[]>("/sources"),
  createSource: (body: { kind: "feed" | "page"; url: string; goal: string; owned_ack: boolean; interval_s: number }) =>
    request<Source>("/sources", { method: "POST", body: JSON.stringify(body) }),
  runSource: (id: number) => request<{ outcome: string; detail: string }>(`/sources/${id}/run`, { method: "POST" }),
  series: (id: number) => request<{ points: SeriesPoint[] }>(`/series/${id}`),
  changes: (q: ChangeQuery) =>
    request<{ items: ChangeSummary[]; total: number; limit: number; offset: number }>(`/changes${queryString(q)}`),
  change: (id: number) => request<ChangeDetail>(`/changes/${id}`),
  correct: (id: number, user_label: Label | null) =>
    request<ChangeDetail>(`/changes/${id}/correct`, { method: "POST", body: JSON.stringify({ user_label }) }),
  rules: () => request<Rule[]>("/rules"),
  createRule: (body: Partial<RuleInput> & { name: string }) =>
    request<Rule>("/rules", { method: "POST", body: JSON.stringify(body) }),
  deleteRule: (id: number) => request<null>(`/rules/${id}`, { method: "DELETE" }),
  alerts: () => request<{ items: (AlertRow & { source_id: number; label: Label | null; confidence: number | null; entry_key: string })[]; total: number }>("/alerts"),
  evalResults: () => request<{ results: EvalResult[] }>("/eval/results"),
  exportUrl: () => `${API_BASE}/export/corrections`,
};
