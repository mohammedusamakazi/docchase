// Thin typed client for the back-office API. Cookies carry the session; no tokens in the browser.
export type Proposal = {
  id: number; case_id: number | null; action_type: string; payload: Record<string, unknown>;
  summary: string; source: string; rationale: string; confidence: number | null;
  outcome: string; reasons: string[]; status: string; approver_role: string | null;
  short_code: string | null; staff_verdict: string | null; created_at: string | null;
};
export type DocumentRow = {
  id: number; case_id: number | null; filename: string; doc_type: string; status: string;
  fields: Record<string, string>; confidence: Record<string, number>;
  checks: { problems?: string[] }; route: string; media_type: string;
};
export type CaseItem = {
  code: string; label: string; status: string; kind: string;
  amount_due: string | null; amount_received: string; document_id: number | null;
};
export type CaseRow = {
  id: number; counterparty: string; kind: string; period: string; state: string;
  due_date: string; reminders_sent: number; promise_date: string | null;
  escalation_reason: string | null; items: CaseItem[];
};
export type CaseDetail = CaseRow & {
  messages: { id: number; direction: string; channel: string; body: string; at: string; document_id: number | null }[];
  proposals: Proposal[];
};
export type Me = { username: string; role: "owner" | "staff"; demo: boolean };
export type Review = { approvals: Proposal[]; shadow: Proposal[]; documents: DocumentRow[] };
export type Agreement = {
  action_type: string; decisions: number; agreed: number; critical: number; rate: number;
  ready_for_promotion: boolean;
};
export type Settings = {
  kill_switch: boolean; autonomy: Record<string, number>; model_provider: string;
  cloud_enabled: boolean; preset: string;
};
export type AuditEntry = {
  id: number; ts: string; actor: string; event: string; entity: string; entity_id: string;
  data: Record<string, unknown>; hash: string;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "same-origin",
    headers: init?.body ? { "Content-Type": "application/json" } : undefined,
    ...init,
  });
  if (!response.ok) {
    let detail = response.statusText;
    try { detail = (await response.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new ApiError(response.status, String(detail));
  }
  return response.json() as Promise<T>;
}

const post = <T,>(path: string, body: unknown) =>
  call<T>(path, { method: "POST", body: JSON.stringify(body) });

export const api = {
  me: () => call<Me>("/api/auth/me"),
  login: (username: string, password: string) => post<Me>("/api/auth/login", { username, password }),
  logout: () => post<{ ok: boolean }>("/api/auth/logout", {}),
  review: () => call<Review>("/api/review"),
  decide: (id: number, approve: boolean, payload?: Record<string, unknown>) =>
    post<Proposal>(`/api/proposals/${id}/decision`, { approve, payload }),
  verdict: (id: number, verdict: "agree" | "disagree" | "critical") =>
    post<Proposal>(`/api/proposals/${id}/verdict`, { verdict }),
  reviewDocument: (id: number, fields: Record<string, string>, accept: boolean, item_code?: string) =>
    post(`/api/documents/${id}/review`, { fields, accept, item_code }),
  cases: (state?: string) => call<CaseRow[]>(`/api/cases${state ? `?state=${state}` : ""}`),
  caseDetail: (id: number) => call<CaseDetail>(`/api/cases/${id}`),
  settings: () => call<Settings>("/api/settings"),
  killSwitch: (on: boolean) => post<{ on: boolean }>("/api/settings/kill-switch", { on }),
  setAutonomy: (action_type: string, level: number, reason: string) =>
    post("/api/settings/autonomy", { action_type, level, reason }),
  agreement: () => call<Agreement[]>("/api/reports/agreement"),
  summary: (days = 30) => call<Record<string, unknown>>(`/api/reports/summary?days=${days}`),
  audit: (limit = 200) => call<AuditEntry[]>(`/api/audit?limit=${limit}`),
  verifyAudit: () => call<{ ok: boolean; checked: number; first_bad_id: number | null; reason: string }>("/api/audit/verify"),
  advance: (hours: number) => post<{ now: string }>("/api/demo/advance", { hours }),
  runWorker: () => post<{ handled: number }>("/api/demo/run-worker", {}),
};
