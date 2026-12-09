// Portail client : gestion par l'équipe (accès invités, documents) et appels de la page client.
import { ApiError, call, csrfToken } from "./api";
import { lang } from "./i18n";

export interface PortalAccess {
  id: string; name: string; email: string | null; company: string | null; can_sign: boolean; show_phases: boolean;
  has_password: boolean; expires_at: string; revoked_at: string | null; created_at: string | null;
  last_seen_at: string | null; active: boolean;
}
export interface PortalDocument {
  id: string; title: string; filename: string; mime: string; size: number; published: boolean; created_at: string | null;
}
export interface PortalTeamView { accesses: PortalAccess[]; documents: PortalDocument[]; base_url: string }
export interface AccessIn {
  name: string; email?: string | null; company?: string | null; can_sign: boolean; show_phases: boolean; days: number;
  password?: string | null;
}

async function upload(pid: string, file: File, title?: string): Promise<PortalDocument> {
  const q = new URLSearchParams({ filename: file.name });
  if (title) q.set("title", title);
  const res = await fetch(`/api/projects/${pid}/portal/documents?${q}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": csrfToken(), "Accept-Language": lang() },
    credentials: "same-origin",
    body: file,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data;
}

export const portalTeam = {
  get: (pid: string) => call<PortalTeamView>("GET", `/projects/${pid}/portal`),
  create: (pid: string, body: AccessIn) => call<PortalAccess & { link: string }>("POST", `/projects/${pid}/portal/accesses`, body),
  patch: (pid: string, id: string, body: Partial<AccessIn>) =>
    call<PortalAccess>("PATCH", `/projects/${pid}/portal/accesses/${id}`, body),
  newLink: (pid: string, id: string) => call<PortalAccess & { link: string }>("POST", `/projects/${pid}/portal/accesses/${id}/link`),
  revoke: (pid: string, id: string) => call<PortalAccess>("POST", `/projects/${pid}/portal/accesses/${id}/revoke`),
  upload,
  patchDocument: (pid: string, id: string, body: { title?: string; published?: boolean }) =>
    call<PortalDocument>("PATCH", `/projects/${pid}/portal/documents/${id}`, body),
  deleteDocument: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/portal/documents/${id}`),
};

// --- Page client ---------------------------------------------------------------------------

export interface PortalMe {
  name: string; company: string | null; can_sign: boolean; expires_at: string; project_code: string; project_title: string;
}
export interface PortalPhase {
  id: string; title: string; kind: string; status: "a_faire" | "en_cours" | "termine" | "bloque"; pct: number;
  start_at: string | null; end_at: string | null; color: string | null;
}
export interface PortalAcceptance {
  id: string; scope: string | null; kind: string; state: "a_recetter" | "valide" | "reserves" | "refuse"; round: number;
  requested_at: string | null; request_note: string | null; decided_at: string | null; decided_by: string | null;
  decision_comment: string | null; reserves: { label: string; severity: string; due_at: string | null; lifted: boolean }[];
  can_sign: boolean;
}
export interface PortalOverview {
  me: PortalMe; status: string; pct: number; window_start: string | null; window_end: string | null;
  phases: PortalPhase[]; milestones: PortalPhase[]; acceptances: PortalAcceptance[]; documents: PortalDocument[];
  counts: { total: number; termine: number; bloque: number };
}
export interface SignIn {
  decision: "valide" | "reserves" | "refuse"; signed_name: string; comment?: string | null;
  reserves: { label: string; severity: "mineure" | "majeure"; due_at?: string | null }[]; confirm: boolean;
}

/** Appels du client : pas de jeton CSRF (pas de compte), un en-tête X-Portal que seul ce script pose. */
async function guestCall<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Accept-Language": lang() };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-Portal"] = "1";
  const res = await fetch(`/api/portal${path}`, {
    method, headers, credentials: "same-origin", body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data as T;
}

async function guestDownload(path: string, fallback: string) {
  const res = await fetch(`/api/portal${path}`, { credentials: "same-origin", headers: { "Accept-Language": lang() } });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, data?.detail ?? data);
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? fallback;
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const portalGuest = {
  open: (token: string, password?: string) => guestCall<PortalMe>("POST", "/session", { token, password: password || null }),
  logout: () => guestCall<void>("POST", "/logout"),
  overview: () => guestCall<PortalOverview>("GET", "/overview"),
  sign: (id: string, body: SignIn) => guestCall<PortalAcceptance>("POST", `/acceptances/${id}/decision`, body),
  document: (d: PortalDocument) => guestDownload(`/documents/${d.id}`, d.filename),
  pv: () => guestDownload(`/acceptance.pdf?lang=${lang()}&tz=${encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone)}`, "pv-recette.pdf"),
};
