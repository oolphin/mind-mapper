// Client HTTP : cookie de session HttpOnly + jeton CSRF gardé en mémoire uniquement.
let csrf = "";

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : `Erreur ${status}`);
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrf;
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data as T;
}

export type Status = "a_faire" | "en_cours" | "termine" | "bloque";
export type Kind = "phase" | "jalon" | "tache";

export interface Me { id: string; email: string; display_name: string; is_admin: boolean }
export interface Project { id: string; code: string; title: string; status: Status; window_start: string | null }
export interface ChecklistItem { id: string; label: string; is_done: boolean; is_blocking: boolean }
export interface PlanNode {
  id: string; parent_id: string | null; position: number; kind: Kind; title: string; status: Status;
  due_at: string | null; is_key_point: boolean; version: number; checklist: ChecklistItem[];
  assignment: { team_id: string | null; user_id: string | null } | null;
}
export interface Mapping {
  id: string; hostname: string; kind: string; subnet: string; old_ip: string; new_ip: string;
  status: "a_faire" | "bascule" | "valide" | "rollback"; issues: string[];
}

export const api = {
  async login(email: string, password: string, otp?: string) {
    const r = await call<{ user: Me; csrf_token: string }>("POST", "/auth/login", { email, password, otp: otp || null });
    csrf = r.csrf_token;
    return r.user;
  },
  async me() {
    const r = await call<{ user: Me; csrf_token: string }>("GET", "/auth/me");
    csrf = r.csrf_token;
    return r.user;
  },
  logout: () => call<void>("POST", "/auth/logout"),
  projects: () => call<Project[]>("GET", "/projects"),
  nodes: (pid: string) => call<PlanNode[]>("GET", `/projects/${pid}/nodes`),
  addNode: (pid: string, body: { parent_id: string | null; kind: Kind; title: string }) =>
    call<PlanNode>("POST", `/projects/${pid}/nodes`, body),
  patchNode: (pid: string, id: string, body: Partial<PlanNode> & { version: number }) =>
    call<PlanNode>("PATCH", `/projects/${pid}/nodes/${id}`, body),
  toggle: (pid: string, itemId: string, is_done: boolean) =>
    call<PlanNode>("PUT", `/projects/${pid}/checklist/${itemId}`, { is_done }),
  mappings: (pid: string) => call<Mapping[]>("GET", `/projects/${pid}/addressing`),
  setIpStatus: (pid: string, id: string, status: Mapping["status"]) =>
    call<Mapping[]>("PATCH", `/projects/${pid}/addressing/${id}`, { status }),
};

export const STATUS_LABEL: Record<Status, string> = {
  a_faire: "À faire", en_cours: "En cours", termine: "Terminé", bloque: "Bloqué",
};
