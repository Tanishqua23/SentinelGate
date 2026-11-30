export const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export interface Summary {
  requests: number;
  latency_ms: { p50: number; p95: number; samples: number };
  cache: { hits: number; misses: number; hit_rate: number };
  tokens: number; blocked: number; rate_limited: number;
  recent_blocks: { ts: number; tenant: string; user: string; findings: { rule: string; category: string; severity: string }[] }[];
}
export interface Approval {
  id: number; tool: string; args: Record<string, unknown>; risk: string;
  status: string; requested_by: string; decided_by: string | null; created_at: string;
}

export async function login(email: string, password: string): Promise<string> {
  const r = await fetch(`${API}/v1/auth/token`, {
    method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username: email, password }),
  });
  if (!r.ok) throw new Error("Invalid email or password");
  return (await r.json()).access_token;
}

async function authed<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(`${API}${path}`, { ...init, headers: { ...init.headers, Authorization: `Bearer ${token}` } });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `HTTP ${r.status}`);
  return r.json();
}
export const getSummary = (t: string) => authed<Summary>(t, "/v1/metrics/summary");
export const getApprovals = (t: string) => authed<Approval[]>(t, "/v1/approvals?status_=pending");
export const decide = (t: string, id: number, action: "approve" | "reject") =>
  authed<Approval>(t, `/v1/approvals/${id}/${action}`, { method: "POST" });
