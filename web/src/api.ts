// Client HTTP : cookie de session HttpOnly + jeton CSRF gardé en mémoire uniquement.
import { type Lang, lang, t } from "./i18n";
import type { Source } from "./pasteList";
import type { TaskPaletteKey } from "./colors";
import type { CostState, PortfolioRow } from "./costs";
import type { ExportTheme, ExportThemes } from "./exportThemes";
import { DEFAULT_THEME, type ModePref, setSiteTheme, type Theme } from "./theme";
import type { ChangeCategory, ChangeOutcome, ChangeState, RiskLevel, WindowKind } from "./changes";
let csrf = "";

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : t("Erreur {status}", { status }));
  }
  get problems(): string[] {
    const d = this.detail as { problems?: string[]; issues?: string[] } | null;
    if (d && Array.isArray(d.problems)) return d.problems;
    if (d && Array.isArray(d.issues)) return d.issues;
    if (Array.isArray(this.detail)) return (this.detail as { msg?: string }[]).map((x) => x.msg ?? t("valeur refusée"));
    return [];
  }
}

/** Jeton CSRF de la session, pour les envois de fichiers faits hors de call(). */
export const csrfToken = () => csrf;

/** Mode administrateur renforcé : une modification sensible répond 403 « reauth_required » quand
 * la dernière authentification de la session date de plus de dix minutes. L'application
 * enregistre ici la fenêtre qui redemande le mot de passe (ou la clé d'accès) ; la requête est
 * ensuite rejouée une fois. Sans fenêtre, ou si la personne annule, l'erreur remonte telle quelle. */
type ReauthPrompt = () => Promise<boolean>;
let reauthPrompt: ReauthPrompt | null = null;
let pendingPrompt: Promise<boolean> | null = null;
export function setReauthPrompt(fn: ReauthPrompt | null) { reauthPrompt = fn; }
export const needsReauth = (e: unknown) => e instanceof ApiError && e.status === 403 && e.detail === "reauth_required";

/** Rejoue une action après la ressaisie demandée par l'API (une seule fenêtre à la fois). */
export async function withReauth<T>(run: () => Promise<T>): Promise<T> {
  try {
    return await run();
  } catch (e) {
    if (!needsReauth(e) || !reauthPrompt) throw e;
    pendingPrompt ??= reauthPrompt().finally(() => { pendingPrompt = null; });
    if (!(await pendingPrompt)) throw e;
    return run();
  }
}

async function rawCall<T>(method: string, path: string, body?: unknown): Promise<T> {
  // La langue choisie est envoyée à chaque appel : l'API répond dans la même langue.
  const headers: Record<string, string> = { "Accept-Language": lang() };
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

export function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (method === "GET" || path.startsWith("/auth/")) return rawCall<T>(method, path, body);
  return withReauth(() => rawCall<T>(method, path, body));
}

export type Status = "a_faire" | "en_cours" | "termine" | "bloque";
export type Kind = "phase" | "jalon" | "tache";

export interface Me {
  id: string; email: string; display_name: string; is_admin: boolean; must_change_password: boolean; mfa_enabled: boolean; mfa_required: boolean;
  theme_mode: ModePref | null; lang: Lang | null;
  /** Déplacement sur la carte choisi par l'utilisateur ; null : réglage de l'installation. */
  drag_mode?: DragMode | null;
  /** local, radius pour un compte du domaine (mot de passe géré dans l'annuaire), sso pour un compte OIDC/SAML. */
  auth_source?: "local" | "radius" | "sso";
}
/** bloc : la tâche emporte ses sous-tâches ; tuile : seule la tuile saisie bouge. */
export type DragMode = "bloc" | "tuile";
export interface MapMove { drag: DragMode; animation: boolean }
/** Code d'un type d'intervention : la liste est personnalisable par l'administrateur. */
export type ProjectKind = string;
// Valeurs d'origine, remplacées au chargement par la personnalisation (applySettings).
export const KIND_LABEL: Record<ProjectKind, string> = {
  societe: "Migration complète de société / SI",
  site: "Déménagement ou migration de site",
  serveurs: "Migration de serveurs",
  reseau: "Migration réseau (switchs, routeurs)",
  securite: "Firewalls et sécurité",
  wifi: "Wifi",
  postes: "Postes de travail",
  reip: "Re-IP / migration IP",
  mixte: "Autre ou mixte",
};
export interface Project {
  id: string; code: string; title: string; kind: ProjectKind; status: Status; window_start: string | null;
  can_edit: boolean; can_check?: boolean;
  /** Couleur de repérage de l'intervention (#rrggbb), vide s'il n'y en a pas. */
  color?: string | null;
}
export type CheckKind = "ping" | "tcp" | "http" | "dns";
/** Réglage d'une vérification automatique (port pour tcp, expect = IP attendue en dns, code(s) en http). */
export interface CheckConfig { kind: CheckKind; target: string; port?: number | null; expect?: string | null }
export interface CheckState extends CheckConfig { ok: boolean | null; at: string | null; detail: string | null }
export interface CheckResult { ok: boolean; detail: string; ms: number | null; address: string | null }
export interface ChecklistItem {
  id: string; label: string; is_done: boolean; is_blocking: boolean; check?: CheckState | null;
  /** Cellules du tableau collé, dans l'ordre de checklist_columns de la tâche. */
  cells?: string[] | null;
}
export interface PlanNode {
  id: string; parent_id: string | null; position: number; kind: Kind; title: string; status: Status;
  due_at: string | null; is_key_point: boolean; version: number; x: number | null; y: number | null;
  /** Poids dans l'avancement du parent, de 0 (ne compte pas) à 10. Absent sur une ancienne API. */
  weight?: number;
  /** Planning : début au plus tôt et durée prévue en minutes (vide : une heure pour une tâche, rien pour un jalon). */
  start_at: string | null; duration_min: number | null;
  /** Retour arrière : ce qu'on fait pour défaire la tâche, sa durée, et le point de non-retour. */
  rollback_plan: string | null; rollback_min: number | null; is_no_return: boolean;
  /** Priorité MoSCoW (must, should, could, wont), vide tant qu'elle n'est pas choisie. */
  moscow?: Moscow | null;
  /** Couleur de repérage (#rrggbb) ; vide = celle du parent le plus proche qui en a une, ou aucune. */
  color?: string | null;
  /** En-têtes du tableau collé dans la check-list ; vide = simple liste. */
  checklist_columns?: string[] | null;
  checklist: ChecklistItem[];
  assignment: { team_id: string | null; user_id: string | null } | null;
  assignees: { user_id: string; is_lead: boolean }[];
  /** Équipes à qui la tâche est confiée (absent sur une ancienne API). */
  teams?: { team_id: string }[];
  /** Où en est la recette de la tâche ou de la phase (absent : pas de recette). */
  acceptance?: AcceptanceBrief | null;
}
/** État d'une recette : à recetter, validé, validé avec réserves, refusé. */
export type AcceptanceState = "a_recetter" | "valide" | "reserves" | "refuse";
export interface AcceptanceBrief {
  id: string; state: AcceptanceState; round: number; reserves_open: number; reserves_total: number;
}
export interface AcceptancePerson { id: string; name: string }
export interface AcceptanceReserve {
  id: string; label: string; severity: "mineure" | "majeure"; due_at: string | null; created_by: string | null;
  created_at: string | null; lifted_by: string | null; lifted_at: string | null; lift_comment: string | null;
}
export interface AcceptanceStep {
  at: string; by: string | null; action: string; state: string | null; round: number; comment: string | null;
}
export interface Acceptance {
  id: string; node_id: string | null; scope: string | null; kind: "projet" | Kind; node_status: Status | null;
  state: AcceptanceState; round: number; requested_by: AcceptancePerson | null; requested_at: string | null;
  request_note: string | null; validators: AcceptancePerson[]; default_validators: AcceptancePerson[];
  decided_by: AcceptancePerson | null; decided_at: string | null; decision_comment: string | null;
  /** Nom saisi par le client qui a signé depuis le portail (absent sinon). */
  signed_by_client?: string | null;
  reserves: AcceptanceReserve[]; reserves_open: number; history: AcceptanceStep[];
  can_decide: boolean; can_cancel: boolean; can_rerequest: boolean; can_set_validators: boolean;
}
export interface AcceptanceList { items: Acceptance[]; can_request: boolean; people: AcceptancePerson[] }
export interface ReserveIn { label: string; severity?: "mineure" | "majeure"; due_at?: string | null }
export type Moscow = "must" | "should" | "could" | "wont";
/** Ligne d'un registre de pilotage ; le sens des champs dépend du registre (voir registers.ts). */
export interface Entry {
  id: string; kind: string; position: number; title: string; notes: string | null; owner: string | null;
  category: string | null; state: string | null; score_a: number | null; score_b: number | null;
  due_at: string | null; links: string[]; version: number;
}
export type EntryChanges = Partial<Pick<Entry, "title" | "notes" | "owner" | "category" | "state" | "score_a" | "score_b" | "due_at" | "links">>;
/** Réglages partagés du tableau : limite de tâches par colonne de statut. */
export interface BoardSettings { wip: Partial<Record<Status, number | null>> }
/** Une tâche confiée à l'utilisateur connecté, avec son intervention. */
export interface MyTask {
  id: string; project_id: string; project_code: string; project_title: string; title: string; kind: Kind; status: Status;
  due_at: string | null; start_at: string | null; is_key_point: boolean; version: number; path: string[];
  items_done: number; items_total: number; is_lead: boolean; can_status: boolean;
  /** Couleur de la tâche ou, à défaut, de son parent le plus proche ; couleur de l'intervention. */
  color?: string | null; project_color?: string | null;
  /** Passage à « terminé » (absent sur une ancienne API). */
  finished_at?: string | null;
  /** La check-list, pour la cocher depuis « Mes tâches » (absente sur une ancienne API). */
  checklist?: ChecklistItem[];
  checklist_columns?: string[] | null;
  /** Où en est la recette de la tâche (absent : pas de recette). */
  acceptance?: AcceptanceBrief | null;
}
/** Chiffres de l'accueil sur une période : mes tâches terminées et l'activité de chaque collaborateur. */
export interface HomeStats {
  completed_by_me: number;
  people: HomePerson[];
}
export interface HomePerson {
  user_id: string; display_name: string; overdue: number; completed: number; upcoming: number;
  /** false : intervenant sans connexion. */
  has_login?: boolean;
  /** Je suis manager d'une de ses équipes. */
  managed?: boolean;
  /** Équipes que nous avons en commun. */
  teams?: string[];
}

// --- Équipes -------------------------------------------------------------------------------
export type TeamRole = "manager" | "membre";
export const TEAM_ROLE_LABEL: Record<TeamRole, string> = { manager: "Manager", membre: "Membre" };
export interface TeamSummary {
  id: string; name: string; description: string | null; color: string | null; members: number; managers: string[];
  projects: number; my_role: TeamRole | null; can_manage: boolean;
}
export interface TeamMemberRow {
  user_id: string; display_name: string; email: string | null; has_login: boolean; role: TeamRole;
  overdue: number; in_progress: number; upcoming: number; done: number;
}
export interface TeamProject {
  id: string; code: string; title: string; kind: string; status: Status; window_start: string | null; window_end: string | null;
  owner: boolean; role: ProjectRole; can_open: boolean;
}
/** Tâche vue depuis une équipe ou la fiche d'un membre. */
export interface TaskRow {
  id: string; project_id: string; project_code: string; project_title: string; title: string; kind: Kind; status: Status;
  due_at: string | null; start_at: string | null; finished_at: string | null; is_lead: boolean; can_open: boolean;
}
export interface TeamDetail extends TeamSummary {
  member_list: TeamMemberRow[]; project_list: TeamProject[]; tasks: TaskRow[];
  /** Invitations en attente (visibles des managers) : un compte accepte lui-même d'entrer dans une équipe. */
  invitations?: TeamInvitation[];
}
export interface ProjectTeamLink { team_id: string; name: string; color: string | null; owner: boolean; role: ProjectRole; members: number }
export interface PersonProfile {
  id: string; display_name: string; email: string | null; has_login: boolean;
  /** full : manager, administrateur ou soi-même ; shared : même équipe ou même intervention. */
  access: "full" | "shared";
  teams: { id: string; name: string; color: string | null; role: TeamRole }[];
  projects: {
    id: string; code: string; title: string; kind: string; status: Status; window_start: string | null;
    role: ProjectRole | null; can_open: boolean; tasks: number; done: number; overdue: number;
  }[];
  tasks: TaskRow[];
}
export type NodeChanges = Partial<Pick<PlanNode, "title" | "status" | "is_key_point" | "due_at" | "weight" | "start_at" | "duration_min"
  | "rollback_plan" | "rollback_min" | "is_no_return" | "moscow" | "color">> & {
  user_id?: string | null; team_id?: string | null;
};
/** Tâche supprimée de la carte, restaurable jusqu'à purge_at. */
export interface TrashedNode {
  id: string; root_id: string; title: string; count: number; deleted_at: string; deleted_by: string | null; purge_at: string;
}
export interface TrashedProject {
  id: string; code: string; title: string; kind: string; deleted_at: string; deleted_by: string | null; purge_at: string;
  can_restore: boolean;
}
/** Une ligne de la chronologie : tâche, jalon ou phase (qui couvre ses sous-tâches). */
export interface ScheduleItem {
  id: string; parent_id: string | null; kind: Kind; title: string; status: Status; level: number;
  start: string; end: string; duration_min: number; estimated: boolean; slack_min: number; critical: boolean;
  due_at: string | null; is_no_return: boolean; has_rollback: boolean;
}
export interface RollbackStep { id: string; title: string; status: Status; rollback_plan: string | null; rollback_min: number | null }
export type ScheduleWarning = "loop" | "overrun" | "late" | "estimated" | "no_return_after_deadline" | "rollback_too_long" | "rollback_missing";
export interface Schedule {
  now: string; from_now: boolean; start: string; end: string; work_end: string;
  window_start: string | null; window_end: string | null; rollback_deadline: string | null;
  overrun_min: number; estimated_count: number; items: ScheduleItem[]; critical_path: string[];
  late: { id: string; title: string; minutes: number }[];
  no_return: {
    at: string | null; node_ids: string[]; rollback: RollbackStep[]; rollback_min: number;
    decision_limit: string | null; missing: number;
  };
  warnings: ScheduleWarning[];
}
export interface ProjectWindow { window_start: string | null; window_end: string | null; rollback_deadline: string | null }
/** node_id attend que depends_on_id soit terminée. */
export interface Dependency { node_id: string; depends_on_id: string }
export interface Mapping {
  id: string; hostname: string; kind: string; subnet: string; subnet_plan_id: string; old_ip: string; new_ip: string;
  status: "a_faire" | "bascule" | "valide" | "rollback"; issues: string[];
}
export interface PlanInput {
  label: string; old_cidr: string | null; new_cidr: string; old_vlan: number | null; new_vlan: number | null;
  new_gateway: string | null;
}
export interface Plan extends PlanInput { id: string; equipments: number; overlaps: string[] }
export interface MappingInput { hostname: string; kind: string; subnet_plan_id: string; old_ip: string; new_ip: string }

export type ProjectRole = "chef_projet" | "technicien" | "lecteur";
export interface Account {
  id: string; email: string | null; display_name: string; has_login: boolean; is_admin: boolean; is_active: boolean;
  must_change_password: boolean; locked_until: string | null; last_login_at: string | null; mfa_enabled: boolean;
  auth_source?: "local" | "radius" | "sso";
}
export interface Member { user_id: string; email: string | null; display_name: string; role: ProjectRole }
export interface Person { id: string; email: string | null; display_name: string; has_login: boolean }

export interface CertInfo {
  subject: string; issuer: string; names: string[]; not_before: string; not_after: string; self_signed: boolean;
}
export interface TlsStatus {
  domain: string; port: number; url: string; mode: "internal" | "custom"; certificate: CertInfo | null; pending: boolean;
  chain: CertInfo[];
  last_result: { ok: boolean; message: string; at: string | null } | null;
}

// Accesseurs : le libellé suit la langue choisie au moment où il est lu.
export const ROLE_LABEL: Record<ProjectRole, string> = {
  get chef_projet() { return t("Chef de projet"); },
  get technicien() { return t("Technicien"); },
  get lecteur() { return t("Lecteur"); },
};

/** Résumé renvoyé par l'import d'une intervention (ou par sa vérification à blanc). */
export interface ImportSummary {
  id?: string; check?: boolean; code: string; tasks: number; checklist_items: number; dependencies: number;
  people_matched: number; people_created: number; plans: number; assets: number; mappings: number;
  deliverables: number; incidents: number; notes: string[];
}

/** Télécharge le fichier d'export d'une intervention (JSON versionné). */
async function downloadExport(pid: string): Promise<void> {
  const res = await fetch(`/api/projects/${pid}/export`, { credentials: "same-origin", headers: { "Accept-Language": lang() } });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, data?.detail ?? data);
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? "mind-mapper-projet.json";
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Télécharge un fichier servi par l'API (certificat, PFX…). Renvoie false si le serveur répond 202 (pas prêt). */
export async function downloadFile(path: string, fallback: string): Promise<boolean> {
  const res = await fetch(`/api${path}`, { credentials: "same-origin", headers: { "Accept-Language": lang() } });
  if (res.status === 202) return false;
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
  return true;
}

export type CertPart = "cert" | "chain" | "fullchain";
export interface TlsUploadBody {
  certificate?: string; private_key?: string; chain?: string; key_password?: string; pfx?: string; pfx_password?: string;
}
export interface Blocked {
  value: string; seconds: number;
  /** Verrouillé jusqu'à l'intervention d'un administrateur */
  permanent?: boolean; failures?: number; last_ip?: string | null; since?: string | null;
  /** Nom du compte qui porte cet identifiant, vide si aucun compte ne correspond */
  account?: string | null;
}
/** Verrouillage des comptes après des échecs de connexion (écran Sécurité). */
export interface Lockout {
  max_failures: number; lock_minutes: number; progressive: boolean; max_minutes: number; permanent_after: number;
  ip_max_failures: number; ip_window_minutes: number; ip_lock_minutes: number; notify_admins: boolean;
}
export type LogSource = "audit" | "logins" | "security" | "errors" | "system";
export type SystemUnit = "api" | "proxy" | "tls" | "backup" | "database";
export interface LogEntry {
  id: number | string; at: string; level: string; event: string; who: string | null; ip: string | null;
  agent: string | null; message: string; detail: Record<string, unknown> | unknown[] | string | null;
}
export interface LogPage { entries: LogEntry[]; next_before: number | null }
export interface SyslogConfig {
  enabled: boolean; host: string; port: number; protocol: "udp" | "tcp" | "tls"; format: "rfc5424" | "cef" | "json";
  facility: number; sources: ("audit" | "logins" | "errors")[]; ca_pem: string;
}
export interface LogSettings { audit_days: number; logins_days: number; errors_days: number; syslog: SyslogConfig }
export interface LogSummary {
  last_24h: { failed: number; blocked: number; locks: number; errors: number };
  actions: string[]; settings: LogSettings; system_sources: SystemUnit[];
}
/** Filtres de l'onglet Journaux, envoyés tels quels en paramètres d'adresse. */
export interface LogQuery {
  since?: string; until?: string; q?: string; who?: string; ip?: string; event?: string; level?: string;
  before_id?: number; limit?: number; unit?: SystemUnit; lines?: number;
}
const logParams = (f: LogQuery) => {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  return q.toString();
};
export interface SecurityEvent { at: string; action: string; ip: string | null; who: string | null; detail: Record<string, unknown> | null }
export interface AccountSecurity {
  min_length: number; hibp_online: boolean; banned_words: string[];
  mfa_admins: boolean; mfa_everyone: boolean; alert_new_ip: boolean;
  /** Annuaire des comptes : tout le monde, ou seulement les personnes avec qui on travaille. */
  directory_scope: "all" | "shared";
  /** Vol de cookie : session liée au réseau ou à l'adresse IP, et/ou au navigateur. */
  session_bind_ip: "off" | "network" | "exact"; session_bind_agent: boolean;
  /** Renouvellement du jeton de session, en minutes (0 = jamais). */
  session_rotate_minutes: number;
  passkeys: boolean; passkey_admins_only: boolean;
}
export interface Passkey { id: string; name: string; created_at: string; last_used_at: string | null }
export interface PasskeyOptions { flow: string; options: Record<string, unknown> }
export interface TeamInvitation {
  team_id: string; team_name: string; user_id: string; display_name: string; role: string;
  invited_by: string | null; created_at: string;
}
export interface SecurityOverview {
  policy: Record<string, number>; accounts: AccountSecurity; lockout: Lockout;
  blocked_emails: Blocked[]; blocked_ips: Blocked[]; events: SecurityEvent[]; admins_without_mfa: string[];
  totp_encrypted: boolean; totp_plain_count: number;
}
export interface MySession {
  id: string; current: boolean; ip: string | null; user_agent: string | null;
  created_at: string; last_seen_at: string | null; expires_at: string;
}

/** Envoie un fichier d'export tel quel ; check=true vérifie sans rien créer. */
async function importProject(content: string, check: boolean, code?: string): Promise<ImportSummary> {
  const q = new URLSearchParams();
  if (check) q.set("check", "true");
  if (code) q.set("code", code);
  const res = await fetch(`/api/projects/import?${q}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, "Accept-Language": lang() },
    credentials: "same-origin",
    body: content,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data as ImportSummary;
}

/** Tâche du brouillon produit par l'analyse d'un document (format d'export). */
export interface DraftNode {
  ref: string; parent: string | null; position: number; kind: Kind; title: string; description: string | null;
  status: Status; due_at: string | null; is_key_point: boolean; from_template?: boolean;
  assignees: { person: string; is_lead: boolean }[];
  checklist: { label: string; is_blocking: boolean; is_done: boolean }[];
}
export interface Draft {
  format: string; version: number;
  project: { code: string; title: string; kind: string; [k: string]: unknown };
  people: { ref: string; display_name: string; email: string | null }[];
  nodes: DraftNode[];
  dependencies: { node: string; depends_on: string }[];
  plans: { ref: string; label: string; new_cidr: string; new_vlan: number | null }[];
  assets: unknown[]; mappings: { plan: string }[];
  [k: string]: unknown;
}
export interface Analysis {
  detected_kind: string; kind: string;
  ranking: { key: string; label: string; score: number }[];
  notes: string[];
  stats: {
    format: string; tasks: number; checklist_items: number; people: number; plans: number; assets: number;
    mappings: number; dependencies: number; from_document: number; from_template: number; completed: boolean;
    tables: { name: string; kind: string; rows: number }[];
  };
}
/** Formats acceptés par l'analyse de documents (doit suivre app/documents/readers.py). */
export const DOC_ACCEPT = ".xlsx,.xlsm,.csv,.tsv,.docx,.docm,.odt,.ods,.txt,.md,.markdown,.text,.pdf";

/** Envoie un document à analyser ; rien n'est créé côté serveur. */
async function analyseDocument(file: File, kind?: string, complete?: boolean): Promise<{ draft: Draft; analysis: Analysis }> {
  const q = new URLSearchParams({ filename: file.name });
  if (kind) q.set("kind", kind);
  if (complete !== undefined) q.set("complete", String(complete));
  const res = await fetch(`/api/projects/analyse?${q}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": csrf, "Accept-Language": lang() },
    credentials: "same-origin",
    body: file,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data;
}


/** Élément envoyé par « Coller une liste ». */
export interface PasteItem { label: string; is_done: boolean; is_blocking: boolean; cells?: string[] }

/** Lit un fichier (Excel, CSV, Word, texte…) pour en faire une check-list ; rien n'est enregistré. */
async function readChecklistFile(pid: string, file: File): Promise<Source & { format: string }> {
  const res = await fetch(`/api/projects/${pid}/checklist/read?${new URLSearchParams({ filename: file.name })}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": csrf, "Accept-Language": lang() },
    credentials: "same-origin",
    body: file,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data;
}

/** Tableau du jour J (GET /projects/{id}/live), relu toutes les quelques secondes. */
export interface LiveTask {
  id: string; title: string; kind: Kind; status: Status; phase: string | null; due_at: string | null; is_key_point: boolean;
  started_at: string | null; finished_at: string | null; blocked_reason: string | null; blocked_by: string | null;
  blocked_at: string | null; waiting_on: string[]; people: string[];
}
export interface LivePerson { user_id: string; display_name: string; current: LiveTask[]; next: LiveTask | null; done: number; total: number }
export type LiveWindow = ProjectWindow;
/** Début et fin réels d'une tâche, notés à chaque changement de statut. */
export interface Actual { node_id: string; started_at: string | null; finished_at: string | null }
export interface LiveBoard {
  now: string;
  project: LiveWindow & { id: string; code: string; title: string };
  can_act: boolean; can_edit: boolean;
  totals: Record<Status, number> & { total: number; percent: number };
  people: LivePerson[]; blocked: LiveTask[]; unassigned: LiveTask[]; recent: LiveTask[];
  /** Demandes de changement de l'intervention ; change_gate : le démarrage attend un changement approuvé. */
  changes?: { id: string; ref: string; title: string; state: ChangeState; category: ChangeCategory; planned_start: string | null; planned_end: string | null }[];
  change_gate?: boolean;
}
export type LiveAction = "start" | "done" | "block" | "unblock" | "reopen";


// --- Demandes de changement ----------------------------------------------------------------------

export interface ChangePerson { id: string; name: string }
export interface ChangeIssue { code: string; blocking: boolean; detail: string; at: string | null }
export interface Change {
  id: string; project_id: string; project_code: string; project_title: string; ref: string; number: number; version: number;
  title: string; category: ChangeCategory; state: ChangeState;
  description: string | null; reason: string | null; impact: string | null; services: string | null; rollback: string | null;
  tests: string | null; communication: string | null;
  risk_probability: number; risk_impact: number; risk_level: RiskLevel; downtime_min: number | null;
  planned_start: string | null; planned_end: string | null; cab_at: string | null;
  requested_by: ChangePerson | null; submitted_at: string | null; round: number;
  approvers: ChangePerson[]; board: ChangePerson[]; board_source: "designes" | "cab" | "chefs"; needed: number;
  approvals: { by: ChangePerson | null; decision: "approuve" | "refuse"; comment: string | null; at: string }[];
  decided_at: string | null; started_at: string | null; finished_at: string | null; outcome: ChangeOutcome | null; review: string | null;
  history: { at: string; by: string | null; action: string; state: string | null; round: number; comment: string | null }[];
  issues: ChangeIssue[]; acceptance: string | null;
  can_edit: boolean; can_submit: boolean; can_decide: boolean; can_revise: boolean; can_cancel: boolean;
  can_start: boolean; can_finish: boolean; can_delete: boolean; can_designate: boolean; my_decision: string | null;
}
export type ChangeFields = Partial<Pick<Change, "title" | "category" | "description" | "reason" | "impact" | "services" | "rollback"
  | "tests" | "communication" | "risk_probability" | "risk_impact" | "downtime_min" | "planned_start" | "planned_end" | "cab_at">>
  & { approvers?: string[] };
export interface ChangeList { items: Change[]; can_create: boolean; people: ChangePerson[] }
export interface ChangeWindow {
  id: string; version: number; project_id: string | null; project_code: string | null; kind: WindowKind; title: string;
  starts_at: string; ends_at: string; weekly: boolean; until: string | null; notes: string | null; can_edit: boolean;
}
export type ChangeWindowIn = Omit<ChangeWindow, "id" | "version" | "project_code" | "can_edit">;
export interface ChangePolicy { cab: string[]; quorum: number; freeze_blocks: boolean; lead_days: number; gate_dayj: boolean }
export interface ChangeOverview { items: Change[]; to_decide: number; windows: ChangeWindow[]; can_manage_global: boolean; policy: ChangePolicy }
export interface ChangeCalendar {
  start: string; end: string;
  slots: { window_id: string; kind: WindowKind; title: string; project_code: string | null; starts_at: string; ends_at: string }[];
  changes: Change[];
}

// --- Livrables ---------------------------------------------------------------------------------------

export type DocKind = "dat" | "dex" | "retour_arriere" | "rfc" | "autre";
export type DocStatus = "brouillon" | "relecture" | "valide" | "livre";
export interface DocTemplate {
  id: string; version: number; kind: DocKind; kind_label: string; name: string; lang: Lang; description: string | null;
  body: string; builtin: string | null; modified: boolean;
}
export interface DocField { key: string; kind: "valeur" | "texte" | "bloc"; label: string }
export type DocBlock =
  | { t: "h"; l: number; x: string }
  | { t: "p" | "quote"; x: string }
  | { t: "ul" | "ol"; items: [number, string][] }
  | { t: "table"; h: string[]; r: string[][]; w: number[] | null }
  | { t: "outline"; items: [number, string, string][] }
  | { t: "hr" | "page" };
export interface DocPreview { blocks: DocBlock[]; unknown: string[] }
export interface DocRevision { id: string; number: number; doc_version: string; title: string; note: string | null; created_by: string | null; created_at: string }
export interface ProjectDoc {
  id: string; version: number; project_id: string; template_id: string | null; kind: DocKind; kind_label: string; title: string;
  lang: Lang; body: string; status: DocStatus; doc_version: string; change_id: string | null; change_ref: string | null;
  updated_at: string | null; updated_by: string | null; revisions: DocRevision[];
}

export type NotifyEvent = "assigned" | "dependency_done" | "blocked" | "acceptance" | "mention" | "comment" | "security" | "change";
export interface AppNotification {
  id: string; event: NotifyEvent | "test" | "report"; title: string; body: string | null; project_id: string | null;
  project_code: string | null; node_id: string | null; created_at: string; read: boolean;
}
export interface NotifySettings {
  email: boolean; teams_url: string | null; webhook_url: string | null; events: Record<NotifyEvent, boolean>;
  address?: string | null;
  available?: { email: boolean; teams: boolean; webhook: boolean; allow_private: boolean };
}
export interface NotifyTestResult { channel: "app" | "email" | "teams" | "webhook"; ok: boolean; error: string | null }
export type RadiusMethod = "pap" | "chap" | "mschap" | "mschapv2" | "eap-md5" | "eap-mschapv2";
export interface RadiusGroupRule { value: string; admin: boolean }
interface RadiusCommon {
  enabled: boolean; method: RadiusMethod; timeout: number; retries: number; nas_identifier: string; nas_ip: string;
  require_message_authenticator: boolean; domains: string[]; user_format: "as_typed" | "strip" | "netbios"; netbios: string;
  auto_create: boolean; default_admin: boolean; group_attribute: "class" | "filter_id"; group_rules: RadiusGroupRule[];
  required_groups: string[]; require_app_totp: boolean;
}
export interface RadiusConfig extends RadiusCommon {
  servers: { host: string; port: number; label: string; has_secret: boolean }[];
  radius_accounts: number; can_store_secret: boolean; local_admins: number;
}
export interface RadiusConfigIn extends RadiusCommon {
  /** secret absent : celui déjà enregistré pour ce serveur est gardé. */
  servers: { host: string; port: number; label: string; secret?: string }[];
}
export interface RadiusTestIn {
  host?: string | null; port?: number; secret?: string | null; method?: RadiusMethod | null; timeout?: number | null;
  username: string; password: string; state?: string | null; server_index?: number;
}
export interface RadiusTestResult {
  outcome: "accept" | "reject" | "challenge" | "timeout" | "error"; server: string; message: string; reply_messages: string[];
  attributes: { name: string; value: string }[]; message_authenticator: "valid" | "absent" | "invalid";
  server_proof: boolean | null; elapsed_ms: number; tried: string[]; state: string | null; server_index: number;
  groups: string[]; would_be_allowed: boolean; would_be_admin: boolean | null; sent_username: string;
}
export interface NotifyAdmin {
  email: boolean; teams: boolean; webhook: boolean; allow_private: boolean; public_url: string;
  /** Rapports planifiés : envoi permis à des adresses mail sans compte. */
  report_external?: boolean;
  smtp: { host: string; port: number; security: "starttls" | "ssl" | "none"; username: string; sender: string; has_password?: boolean; password?: string | null };
}

/** Rapport post-intervention : textes saisis et données calculées (mêmes que le PDF). */
export interface ReportTexts {
  summary: string | null; deviations: string | null; recommendations: string | null;
  signed_by_client: string | null; signed_at: string | null; locked: boolean; version: number;
}
export interface ReportData {
  can_edit: boolean;
  /** Module Coûts : présent seulement si le module est actif et que le lecteur peut voir les montants. */
  costs?: { currency: string; totals: CostTotals; phases: { title: string; planned: number; actual: number; forecast: number; variance: number }[] } | null;
  project: { code: string; title: string; kind_label: string; status: Status; window_start: string | null; window_end: string | null; leads: string[] };
  report: ReportTexts;
  progress: {
    tasks: number; done: number; percent: number; by_status: Record<Status, number>;
    items: number; items_done: number; items_percent: number;
    phases: { title: string; status: Status; tasks: number; done: number; blocked: number; percent: number }[];
  };
  deviations: {
    blocked: string[]; late: { title: string; due_at: string }[]; keypoints: string[];
    blocking_items: { task: string; label: string }[]; rollback: string[];
  };
  incidents: unknown[];
  checklists: { task: string; items: { is_done: boolean }[] }[];
  addressing: { plans: unknown[]; mappings: unknown[] };
  journal: { total: number; entries: { at: string; who: string; action: string; target: string | null; detail: string | null }[] };
}

/** Modèle d'intervention de la bibliothèque. */
export interface Template {
  id: string; name: string; description: string | null; kind: string | null; kind_label: string | null;
  source_code: string | null; created_at: string | null; created_by: string | null; can_manage: boolean;
  has_schedule: boolean; tasks: number; checklist_items: number; dependencies: number; people: number; plans: number;
  mappings: number; deliverables: number;
}
export interface TemplateCheck {
  name: string; name_taken: boolean; description: string | null; tasks: number; checklist_items: number;
  dependencies: number; people: number; plans: number; mappings: number; deliverables: number;
}

/** Envoie un fichier de modèle (ou un export d'intervention) ; check=true vérifie sans rien créer. */
async function importTemplate(content: string, check: boolean, name?: string): Promise<TemplateCheck & Partial<Template>> {
  const q = new URLSearchParams();
  if (check) q.set("check", "true");
  if (name) q.set("name", name);
  const res = await fetch(`/api/templates/import?${q}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, "Accept-Language": lang() },
    credentials: "same-origin",
    body: content,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data;
}

/** Fuseau horaire du navigateur, pour écrire les heures du rapport comme l'utilisateur les lit. */
const timeZone = () => {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { return ""; }
};

/** Modèle PowerPoint de la société importé par un administrateur. */
export interface CompanyTemplate {
  id: string; name: string; filename: string; size: number; has_thumbnail: boolean;
  cover_layout: number | null; content_layout: number | null; panel: boolean; updated_at: string | null;
  info: {
    width_in: number; height_in: number; ratio: string; slides: number; dark: boolean; busy?: boolean;
    layouts: { index: number; name: string; placeholders: string[] }[];
    colors: Record<string, string>; fonts: { major?: string; minor?: string };
    cover: number; content: number;
  };
}
export interface CompanyTemplatePatch {
  name?: string; cover_layout?: number | null; content_layout?: number | null; auto_layouts?: boolean; panel?: boolean;
}
/** Formats acceptés pour un modèle (les fichiers avec macros sont refusés). */
export const TEMPLATE_ACCEPT = ".potx,.pptx";

/** Envoie le fichier d'un modèle (nouveau, ou remplacement de celui d'un modèle existant). */
function uploadTemplate(file: File, name?: string, replace?: string): Promise<CompanyTemplate[]> {
  return withReauth(() => sendTemplate(file, name, replace));
}

async function sendTemplate(file: File, name?: string, replace?: string): Promise<CompanyTemplate[]> {
  const q = new URLSearchParams({ filename: file.name });
  if (name) q.set("name", name);
  const path = replace ? `/api/admin/export-templates/${replace}/file` : "/api/admin/export-templates";
  const res = await fetch(`${path}?${q}`, {
    method: replace ? "PUT" : "POST",
    headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": csrf, "Accept-Language": lang() },
    credentials: "same-origin",
    body: file,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data;
}

/** Rapport planifié d'une intervention (point d'avancement envoyé tout seul). */
export type ReportFrequency = "daily" | "weekly" | "monthly";
export type ReportSection = "kpi" | "blocked" | "late" | "upcoming" | "milestones" | "done" | "acceptance";
export interface ReportRecipients {
  users: string[]; roles: ProjectRole[]; emails: string[]; teams_url: string | null; webhook_url: string | null;
}
export interface ScheduledReportIn {
  name: string; enabled: boolean; frequency: ReportFrequency; weekday: number; monthday: number; hour: number; minute: number;
  timezone: string; workdays: boolean; lang: Lang; content: { sections: ReportSection[]; formats: ExportFormat[] };
  theme: string | null; recipients: ReportRecipients; version?: number;
}
export interface ScheduledReport extends ScheduledReportIn {
  id: string; next_run_at: string | null; last_run_at: string | null; last_status: "ok" | "partiel" | "echec" | null;
  last_detail: string | null; version: number;
}
export interface ScheduledReportList {
  items: ScheduledReport[]; can_manage: boolean;
  people: { id: string; name: string; role: ProjectRole; has_email: boolean }[];
  channels: { email: boolean; teams: boolean; webhook: boolean; external: boolean };
}
export interface ReportSendResult {
  status: "ok" | "partiel" | "echec"; sent: number; failed: string[]; notes: string[]; attachments: string[]; last_run_at: string | null;
}

/** Commentaires d'une tâche. */
export interface PersonRef { id: string; name: string }
export interface CommentFile { id: string; filename: string; mime: string; size: number; inline: boolean }
export interface TaskComment {
  id: string; node_id: string; author: PersonRef | null; body: string; mentions: PersonRef[]; created_at: string;
  edited_at: string | null; attachments: CommentFile[]; can_edit: boolean; can_delete: boolean;
}
export interface CommentThread {
  items: TaskComment[]; can_comment: boolean; people: PersonRef[]; accept: string[]; max_bytes: number; max_files: number;
}

async function uploadCommentFile(pid: string, commentId: string, file: File): Promise<CommentFile> {
  const q = new URLSearchParams({ filename: file.name });
  const res = await fetch(`/api/projects/${pid}/comments/${commentId}/attachments?${q}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream", "X-CSRF-Token": csrf, "Accept-Language": lang() },
    credentials: "same-origin",
    body: file,
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data;
}

/** Abonnement d'agenda (flux ICS). */
export interface CalendarOptions { tasks: boolean; milestones: boolean; done: boolean; window: boolean; alarm: number }
export interface CalendarFeed {
  id: string; name: string; scope: "mine" | "project"; project_id: string | null; project_code: string | null;
  options: CalendarOptions; created_at: string; last_used_at: string | null;
}
export interface CalendarFeedCreated extends CalendarFeed { path: string }
export interface CalendarFeedIn { name: string; scope: "mine" | "project"; project_id?: string | null; options: CalendarOptions }
export interface CalendarFeedList {
  items: CalendarFeed[]; projects: { id: string; code: string; title: string }[]; public_url: string;
}

/** Format d'un export de pilotage. */
export type ExportFormat = "xlsx" | "pdf" | "pptx" | "csv";
export interface ExportBody {
  view?: string; ids?: string[]; columns?: string[]; lang?: Lang; tz?: string;
  /** Thème de présentation (clé) ou thème ajusté pour cet export seulement. */
  theme?: string; theme_custom?: ExportTheme;
}

/** Export de pilotage : le serveur reçoit ce que la vue affiche et renvoie le fichier. */
async function downloadExportView(pid: string, fmt: ExportFormat, body: ExportBody): Promise<void> {
  const tz = timeZone();
  const res = await fetch(`/api/projects/${pid}/exports/${fmt}`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Accept-Language": lang(), "Content-Type": "application/json", "X-CSRF-Token": csrf },
    body: JSON.stringify({ lang: lang(), ...(tz ? { tz } : {}), ...body }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, data?.detail ?? data);
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? `mind-mapper.${fmt}`;
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}


// --- Disponibilités, temps passé, plannings de référence ---------------------------------
export type AvailabilityKind = "conge" | "absence" | "formation" | "astreinte";
/** Rythme de travail : heures par jour et jours travaillés (1 = lundi … 7 = dimanche). */
export interface WorkPattern { hours_per_day: number | null; work_days: number[] | null; note: string | null }
export interface AvailabilityPerson { id: string; display_name: string; has_login: boolean; can_edit: boolean; pattern: WorkPattern | null }
export interface AvailabilityPeriod {
  id: string; user_id: string; kind: AvailabilityKind; start_at: string; end_at: string;
  /** Motif : seulement pour qui peut modifier la période. */
  label: string | null; can_edit: boolean;
}
export interface AvailabilityConflict {
  node_id: string; title: string; user_id: string; availability_id: string; kind: AvailabilityKind;
  start_at: string; end_at: string; task_start: string; task_end: string;
}
export interface AvailabilityOverview { people: AvailabilityPerson[]; periods: AvailabilityPeriod[] }
export interface ProjectAvailability extends AvailabilityOverview { conflicts: AvailabilityConflict[] }
export interface PeriodInput { user_id: string; kind: AvailabilityKind; start_at: string; end_at: string; label: string | null }
export interface TimeEntry {
  id: string; project_id: string; node_id: string | null; node_title: string; user_id: string; display_name: string;
  day: string; minutes: number; note: string | null; can_edit: boolean;
}
export interface ProjectTime {
  entries: TimeEntry[];
  nodes: { node_id: string; planned_min: number; spent_min: number }[];
  people: { user_id: string; display_name: string; minutes: number }[];
  planned_min: number; spent_min: number; orphan_min: number; can_log: boolean; can_log_others: boolean;
}
export interface SheetRow {
  project_id: string; project_code: string; project_title: string; node_id: string | null; node_title: string;
  status: Status | null; can_log: boolean; can_open: boolean;
  cells: Record<string, { id: string; minutes: number; note: string | null }>;
}
export interface TimeSheet { person_id: string; display_name: string; start: string; end: string; rows: SheetRow[]; total_min: number }
export interface Baseline {
  id: string; name: string; note: string | null; is_primary: boolean; start_at: string | null; end_at: string | null;
  window_start: string | null; window_end: string | null; tasks: number; created_at: string; created_by: string | null;
}
export type SlipState = "same" | "moved" | "new" | "removed";
export interface Slip {
  id: string; title: string; parent_id: string | null; level: number; kind: Kind; state: SlipState;
  base_start: string | null; base_end: string | null; start: string | null; end: string | null;
  start_delta_min: number | null; end_delta_min: number | null; duration_delta_min: number | null;
}
export interface BaselineComparison {
  baseline: Baseline; end_delta_min: number | null; moved: number; later: number; earlier: number; new: number; removed: number; items: Slip[];
}

/** Trait gardé tel quel : points à plat (x0, y0, x1, y1…) relatifs au coin de l'annotation. */
export interface InkStrokeData { p: number[]; c?: string; w?: number }
export interface Annotation {
  id: string; kind: "ink" | "note"; x: number; y: number; w: number; h: number; color: string | null; version: number;
  data: { strokes?: InkStrokeData[]; text?: string; shape?: "bubble" | "rect" };
}
export interface AnnotationInput {
  id?: string; kind: "ink" | "note"; x: number; y: number; w: number; h: number;
  strokes?: InkStrokeData[]; text?: string; shape?: "bubble" | "rect"; color?: string | null;
}
export interface SketchNodeInput {
  ref: string; parent: string | null; kind: Kind; title: string; description?: string | null;
  x?: number | null; y?: number | null; is_key_point?: boolean;
  checklist?: { label: string; cells?: string[] }[]; columns?: string[] | null;
}
export interface SketchInput {
  nodes: SketchNodeInput[]; dependencies: { before: string; after: string }[]; annotations: AnnotationInput[];
}
export interface SketchResult { nodes: Record<string, string>; dependencies: Dependency[]; annotations: string[] }
/** Caractère appris : traits entre la ligne de tête (y = 0) et la ligne de base (y = 1). */
export interface InkSampleData { ch: string; strokes: number[][] }
export type InkEngineKind = "ollama" | "openai" | "anthropic" | "gemini" | "mistral" | "openrouter";
export interface InkEngineConfig {
  enabled: boolean; kind: InkEngineKind; url: string; model: string; timeout: number; has_key: boolean; can_store_key: boolean;
  allow_personal: boolean; allow_personal_url: boolean;
}
export interface InkEngineInput {
  enabled: boolean; kind: InkEngineKind; url: string; model: string; timeout: number; api_key?: string | null;
  allow_personal?: boolean; allow_personal_url?: boolean;
}
export interface PersonalInkEngine {
  enabled: boolean; kind: InkEngineKind; url: string; model: string; timeout: number; has_key: boolean; can_store_key: boolean;
  allowed: boolean; url_allowed: boolean;
}
export interface InkEngineState { enabled: boolean; personal: boolean; personal_allowed: boolean; personal_url_allowed: boolean }
/** Dessin lu par un service extérieur : éléments en pixels de l'image envoyée. */
export interface DrawnElement {
  id: string; type: "phase" | "tache" | "jalon" | "note" | "tableau" | "dessin"; title: string; checklist: string[];
  rows: string[][]; box: [number, number, number, number];
}
export interface DrawnReading { elements: DrawnElement[]; links: { from: string; to: string; type: "parent" | "dep" }[] }
export type InkReadMode = "text" | "drawing";
export interface InkTestResult { ok: boolean; message: string; lines: string[]; drawing: DrawnReading | null; at: string }

export const api = {
  annotations: (pid: string) => call<Annotation[]>("GET", `/projects/${pid}/annotations`),
  addAnnotation: (pid: string, body: AnnotationInput) => call<Annotation>("POST", `/projects/${pid}/annotations`, body),
  patchAnnotation: (pid: string, id: string, body: { version: number; x?: number; y?: number; w?: number; h?: number; text?: string }) =>
    call<Annotation>("PATCH", `/projects/${pid}/annotations/${id}`, body),
  deleteAnnotation: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/annotations/${id}`),
  applySketch: (pid: string, body: SketchInput) => call<SketchResult>("POST", `/projects/${pid}/sketch/apply`, body),
  readInk: (pid: string, image: string, engine: "server" | "personal" = "server", mode: InkReadMode = "text") =>
    call<{ lines: string[]; drawing: DrawnReading | null }>("POST", `/projects/${pid}/sketch/read`, { image, engine, mode }),
  inkEngineState: () => call<InkEngineState>("GET", "/me/ink-engine"),
  personalInkEngine: () => call<PersonalInkEngine>("GET", "/me/ink-engine/personal"),
  savePersonalInkEngine: (body: InkEngineInput) => call<PersonalInkEngine>("PUT", "/me/ink-engine/personal", body),
  forgetPersonalInkEngine: () => call<void>("DELETE", "/me/ink-engine/personal"),
  testPersonalInkEngine: (body: InkEngineInput & { image?: string | null; mode?: InkReadMode }) =>
    call<InkTestResult>("POST", "/me/ink-engine/personal/test", body),
  inkSamples: () => call<{ samples: InkSampleData[] }>("GET", "/me/ink-samples"),
  saveInkSamples: (samples: InkSampleData[]) => call<{ samples: InkSampleData[] }>("PUT", "/me/ink-samples", { samples }),
  inkEngine: () => call<InkEngineConfig>("GET", "/admin/ink-engine"),
  saveInkEngine: (body: InkEngineInput) => call<InkEngineConfig>("PUT", "/admin/ink-engine", body),
  testInkEngine: (body: InkEngineInput & { image?: string | null; mode?: InkReadMode }) =>
    call<InkTestResult>("POST", "/admin/ink-engine/test", body),
  availability: (start?: string, end?: string) => {
    const q = new URLSearchParams();
    if (start) q.set("start", start);
    if (end) q.set("end", end);
    const qs = q.toString();
    return call<AvailabilityOverview>("GET", `/availability${qs ? `?${qs}` : ""}`);
  },
  projectAvailability: (pid: string) => call<ProjectAvailability>("GET", `/projects/${pid}/availability`),
  addPeriod: (body: PeriodInput) => call<AvailabilityPeriod>("POST", "/availability", body),
  editPeriod: (id: string, body: Partial<Omit<PeriodInput, "user_id">>) => call<AvailabilityPeriod>("PATCH", `/availability/${id}`, body),
  deletePeriod: (id: string) => call<void>("DELETE", `/availability/${id}`),
  setWorkPattern: (personId: string, body: Partial<WorkPattern>) => call<WorkPattern | null>("PUT", `/people/${personId}/work-pattern`, body),
  projectTime: (pid: string) => call<ProjectTime>("GET", `/projects/${pid}/time`),
  logTime: (pid: string, nodeId: string, body: { user_id?: string | null; day: string; minutes: number; note?: string | null }) =>
    call<TimeEntry>("POST", `/projects/${pid}/nodes/${nodeId}/time`, body),
  editTime: (pid: string, id: string, body: { day?: string; minutes?: number; note?: string | null }) =>
    call<TimeEntry>("PATCH", `/projects/${pid}/time/${id}`, body),
  deleteTime: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/time/${id}`),
  exportProjectTime: (pid: string, fmt: "csv" | "xlsx") => downloadFile(`/projects/${pid}/time.${fmt}?lang=${lang()}`, `temps.${fmt}`),
  timesheet: (personId: string, start: string, end: string) =>
    call<TimeSheet>("GET", `/people/${personId}/timesheet?start=${start}&end=${end}`),
  setTimesheetCell: (personId: string, start: string, end: string, body: { node_id: string; day: string; minutes: number; note?: string | null }) =>
    call<TimeSheet>("PUT", `/people/${personId}/timesheet?start=${start}&end=${end}`, body),
  exportTimesheet: (personId: string, start: string, end: string, fmt: "csv" | "xlsx") =>
    downloadFile(`/people/${personId}/timesheet.${fmt}?start=${start}&end=${end}&lang=${lang()}`, `feuille-de-temps.${fmt}`),
  baselines: (pid: string) => call<Baseline[]>("GET", `/projects/${pid}/baselines`),
  freezeBaseline: (pid: string, body: { name: string; note?: string | null; is_primary?: boolean }) =>
    call<Baseline>("POST", `/projects/${pid}/baselines`, body),
  editBaseline: (pid: string, id: string, body: { name?: string; note?: string | null; is_primary?: boolean }) =>
    call<Baseline>("PATCH", `/projects/${pid}/baselines/${id}`, body),
  deleteBaseline: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/baselines/${id}`),
  compareBaseline: (pid: string, id: string) => call<BaselineComparison>("GET", `/projects/${pid}/baselines/${id}/compare`),
  scheduledReports: (pid: string) => call<ScheduledReportList>("GET", `/projects/${pid}/scheduled-reports`),
  createScheduledReport: (pid: string, body: ScheduledReportIn) =>
    call<ScheduledReport>("POST", `/projects/${pid}/scheduled-reports`, body),
  updateScheduledReport: (pid: string, id: string, body: ScheduledReportIn) =>
    call<ScheduledReport>("PUT", `/projects/${pid}/scheduled-reports/${id}`, body),
  deleteScheduledReport: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/scheduled-reports/${id}`),
  previewScheduledReport: (pid: string, id: string) =>
    call<{ subject: string; body: string }>("GET", `/projects/${pid}/scheduled-reports/${id}/preview`),
  sendScheduledReport: (pid: string, id: string) =>
    call<ReportSendResult>("POST", `/projects/${pid}/scheduled-reports/${id}/send`),
  comments: (pid: string, nodeId: string) => call<CommentThread>("GET", `/projects/${pid}/nodes/${nodeId}/comments`),
  commentCounts: (pid: string) => call<Record<string, number>>("GET", `/projects/${pid}/comments/counts`),
  addComment: (pid: string, nodeId: string, body: string, mentions: string[]) =>
    call<TaskComment>("POST", `/projects/${pid}/nodes/${nodeId}/comments`, { body, mentions }),
  editComment: (pid: string, id: string, body: string, mentions: string[]) =>
    call<TaskComment>("PUT", `/projects/${pid}/comments/${id}`, { body, mentions }),
  deleteComment: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/comments/${id}`),
  addCommentFile: uploadCommentFile,
  deleteCommentFile: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/attachments/${id}`),
  commentFileUrl: (pid: string, id: string, inline = false) => `/api/projects/${pid}/attachments/${id}${inline ? "?inline=true" : ""}`,
  calendars: () => call<CalendarFeedList>("GET", "/me/calendars"),
  createCalendar: (body: CalendarFeedIn) => call<CalendarFeedCreated>("POST", "/me/calendars", body),
  updateCalendar: (id: string, body: CalendarFeedIn) => call<CalendarFeed>("PUT", `/me/calendars/${id}`, body),
  renewCalendar: (id: string) => call<CalendarFeedCreated>("POST", `/me/calendars/${id}/renew`),
  deleteCalendar: (id: string) => call<void>("DELETE", `/me/calendars/${id}`),
  companyTemplates: () => call<CompanyTemplate[]>("GET", "/export-templates"),
  addCompanyTemplate: (file: File, name?: string) => uploadTemplate(file, name),
  replaceCompanyTemplate: (id: string, file: File) => uploadTemplate(file, undefined, id),
  updateCompanyTemplate: (id: string, body: CompanyTemplatePatch) =>
    call<CompanyTemplate[]>("PUT", `/admin/export-templates/${id}`, body),
  deleteCompanyTemplate: (id: string) => call<CompanyTemplate[]>("DELETE", `/admin/export-templates/${id}`),
  downloadCompanyTemplate: (id: string, filename: string) => downloadFile(`/admin/export-templates/${id}/file`, filename),
  companyTemplateThumb: (x: CompanyTemplate) => `/api/export-templates/${x.id}/thumbnail?v=${encodeURIComponent(x.updated_at ?? "")}`,
  exportView: downloadExportView,
  report: (pid: string) => call<ReportData>("GET", `/projects/${pid}/report`),
  saveReport: (pid: string, body: Omit<ReportTexts, "version"> & { version: number }) =>
    call<ReportData>("PUT", `/projects/${pid}/report`, body),
  reportPdf: (pid: string, l: Lang, theme?: string | null) => {
    const q = new URLSearchParams({ lang: l });
    if (theme) q.set("theme", theme);
    const tz = timeZone();
    if (tz) q.set("tz", tz);
    return downloadFile(`/projects/${pid}/report.pdf?${q}`, "rapport.pdf");
  },
  acceptancePdf: (pid: string, l: Lang, theme?: string | null) => {
    const q = new URLSearchParams({ lang: l });
    if (theme) q.set("theme", theme);
    const tz = timeZone();
    if (tz) q.set("tz", tz);
    return downloadFile(`/projects/${pid}/acceptance.pdf?${q}`, "pv-recette.pdf");
  },
  acceptances: (pid: string) => call<AcceptanceList>("GET", `/projects/${pid}/acceptances`),
  requestAcceptance: (pid: string, body: { node_id: string | null; note?: string | null; validators?: string[] }) =>
    call<Acceptance>("POST", `/projects/${pid}/acceptances`, body),
  decideAcceptance: (pid: string, id: string, body: { decision: "valide" | "reserves" | "refuse"; comment?: string | null; reserves?: ReserveIn[] }) =>
    call<Acceptance>("POST", `/projects/${pid}/acceptances/${id}/decision`, body),
  setValidators: (pid: string, id: string, validators: string[]) =>
    call<Acceptance>("PUT", `/projects/${pid}/acceptances/${id}/validators`, { validators }),
  cancelAcceptance: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/acceptances/${id}`),
  reopenAcceptance: (pid: string, id: string, comment: string | null) =>
    call<Acceptance>("POST", `/projects/${pid}/acceptances/${id}/reopen`, { comment }),
  addReserve: (pid: string, id: string, body: ReserveIn) =>
    call<Acceptance>("POST", `/projects/${pid}/acceptances/${id}/reserves`, body),
  patchReserve: (pid: string, id: string, rid: string, body: { lifted?: boolean; comment?: string | null; label?: string; severity?: "mineure" | "majeure"; due_at?: string | null }) =>
    call<Acceptance>("PATCH", `/projects/${pid}/acceptances/${id}/reserves/${rid}`, body),
  deleteReserve: (pid: string, id: string, rid: string) =>
    call<Acceptance>("DELETE", `/projects/${pid}/acceptances/${id}/reserves/${rid}`),
  templates: () => call<Template[]>("GET", "/templates"),
  saveTemplate: (pid: string, body: { name: string; description: string | null; include_people: boolean; include_addressing: boolean }) =>
    call<Template>("POST", `/projects/${pid}/template`, body),
  updateTemplate: (id: string, body: { name?: string; description?: string | null }) =>
    call<Template>("PATCH", `/templates/${id}`, body),
  deleteTemplate: (id: string) => call<void>("DELETE", `/templates/${id}`),
  useTemplate: (id: string, body: { code: string; title: string; window_start: string | null }) =>
    call<ImportSummary>("POST", `/templates/${id}/use`, body),
  exportTemplate: (id: string) => downloadFile(`/templates/${id}/export`, "modele.json"),
  importTemplate,
  exportProject: downloadExport,
  importProject,
  analyseDocument,
  async login(email: string, password: string, otp?: string, challenge?: string) {
    const r = await call<{ user: Me; csrf_token: string }>("POST", "/auth/login", {
      email, password, otp: otp || null, challenge: challenge || null,
    });
    csrf = r.csrf_token;
    return r.user;
  },
  async me() {
    const r = await call<{ user: Me; csrf_token: string }>("GET", "/auth/me");
    csrf = r.csrf_token;
    return r.user;
  },
  logout: () => call<void>("POST", "/auth/logout"),
  reauth: (password: string, otp: string | null) => call<void>("POST", "/auth/reauth", { password, otp }),
  passkeys: () => call<Passkey[]>("GET", "/auth/passkeys"),
  passkeyRegisterBegin: () => call<PasskeyOptions>("POST", "/auth/passkeys/begin"),
  passkeyRegisterFinish: (flow: string, credential: unknown, name: string) =>
    call<Passkey>("POST", "/auth/passkeys/finish", { flow, credential, name: name || null }),
  renamePasskey: (id: string, name: string) => call<Passkey>("PATCH", `/auth/passkeys/${id}`, { name }),
  deletePasskey: (id: string) => withReauth(() => call<void>("DELETE", `/auth/passkeys/${id}`)),
  passkeyLoginBegin: () => call<PasskeyOptions>("POST", "/auth/passkey/begin"),
  async passkeyLoginFinish(flow: string, credential: unknown) {
    const r = await call<{ user: Me; csrf_token: string }>("POST", "/auth/passkey/finish", { flow, credential });
    csrf = r.csrf_token;
    return r.user;
  },
  passkeyReauthBegin: () => call<PasskeyOptions>("POST", "/auth/reauth/passkey/begin"),
  passkeyReauthFinish: (flow: string, credential: unknown) => call<void>("POST", "/auth/reauth/passkey/finish", { flow, credential }),
  myTeamInvitations: () => call<TeamInvitation[]>("GET", "/me/team-invitations"),
  acceptTeamInvitation: (teamId: string) => call<unknown>("POST", `/teams/${teamId}/invitations/accept`),
  dropTeamInvitation: (teamId: string, userId: string) => call<void>("DELETE", `/teams/${teamId}/invitations/${userId}`),
  savePreferences: (body: { theme_mode?: ModePref | null; lang?: Lang | null; drag_mode?: DragMode | null }) => call<Me>("PUT", "/me/preferences", body),
  async changePassword(current_password: string, new_password: string) {
    const r = await call<{ user: Me; csrf_token: string }>("POST", "/auth/password", { current_password, new_password });
    csrf = r.csrf_token;
    return r.user;
  },
  createProject: (body: { code: string; title: string; kind: ProjectKind; with_template: boolean; team_id?: string | null }) =>
    call<Project>("POST", "/projects", body),
  deleteProject: (pid: string, code: string) =>
    call<void>("DELETE", `/projects/${pid}?confirm=${encodeURIComponent(code)}`),
  deleteNode: (pid: string, id: string) =>
    call<{ deleted: number; trash_id: string }>("DELETE", `/projects/${pid}/nodes/${id}`),
  trashedNodes: (pid: string) => call<TrashedNode[]>("GET", `/projects/${pid}/trash`),
  restoreNode: (pid: string, trashId: string) =>
    call<{ restored: number; notes: string[] }>("POST", `/projects/${pid}/trash/${trashId}/restore`),
  purgeNode: (pid: string, trashId: string) => call<void>("DELETE", `/projects/${pid}/trash/${trashId}`),
  trashedProjects: () => call<TrashedProject[]>("GET", "/projects/trash"),
  restoreProject: (pid: string) => call<void>("POST", `/projects/${pid}/restore`),
  purgeProject: (pid: string, code: string) =>
    call<void>("DELETE", `/projects/${pid}/purge?confirm=${encodeURIComponent(code)}`),
  createPerson: (pid: string, body: { display_name: string; email: string | null }) =>
    call<Person>("POST", `/projects/${pid}/people`, body),
  deleteAccount: (id: string) => call<void>("DELETE", `/admin/users/${id}`),
  grantAccess: (id: string, email: string | null) =>
    call<{ user: Account; temporary_password: string }>("POST", `/admin/users/${id}/grant-access`, { email }),
  accounts: () => call<Account[]>("GET", "/admin/users"),
  createAccount: (body: { email: string; display_name: string; is_admin: boolean; auth_source?: "local" | "radius" | "sso" }) =>
    call<{ user: Account; temporary_password: string }>("POST", "/admin/users", body),
  updateAccount: (id: string, body: Partial<Pick<Account, "display_name" | "is_admin" | "is_active">>) =>
    call<Account>("PATCH", `/admin/users/${id}`, body),
  resetPassword: (id: string) =>
    call<{ user: Account; temporary_password: string }>("POST", `/admin/users/${id}/reset-password`),
  unlock: (id: string) => call<Account>("POST", `/admin/users/${id}/unlock`),
  directory: () => call<Person[]>("GET", "/users"),
  tls: () => call<TlsStatus>("GET", "/admin/tls"),
  uploadTls: (body: TlsUploadBody) => call<TlsStatus>("POST", "/admin/tls", body),
  exportCert: (part: CertPart) => downloadFile(`/admin/tls/export/${part}`, `${part}.pem`),
  requestKeyExport: (body: { password: string; otp: string | null; passphrase: string }) =>
    call<{ state: string }>("POST", "/admin/tls/export-key", body),
  fetchKeyExport: () => downloadFile("/admin/tls/export-key", "mind-mapper.pfx"),
  security: () => call<SecurityOverview>("GET", "/admin/security"),
  saveLockout: (lockout: Lockout, password: string, otp: string | null) =>
    call<Lockout>("PUT", "/admin/security/lockout", { lockout, password, otp }),
  logSummary: () => call<LogSummary>("GET", "/admin/logs/summary"),
  logs: (source: LogSource, f: LogQuery) => call<LogPage>("GET", `/admin/logs/${source}?${logParams(f)}`),
  exportLogs: (source: LogSource, format: "csv" | "json", f: LogQuery) =>
    downloadFile(`/admin/logs/${source}/export?${logParams({ ...f, before_id: undefined, limit: undefined, format } as LogQuery)}`,
      `journaux-${source}.${format}`),
  saveLogSettings: (logs: LogSettings, password: string, otp: string | null) =>
    call<LogSettings>("PUT", "/admin/logs/settings", { logs, password, otp }),
  testSyslog: (cfg: SyslogConfig) => call<{ ok: boolean; message: string }>("POST", "/admin/logs/syslog/test", cfg),
  unblock: (kind: "email" | "ip", value: string) => call<void>("POST", "/admin/security/unblock", { kind, value }),
  saveAccountPolicy: (accounts: AccountSecurity, password: string, otp: string | null) =>
    call<AccountSecurity>("PUT", "/admin/security/accounts", { accounts, password, otp }),
  mySessions: () => call<MySession[]>("GET", "/auth/sessions"),
  closeSession: (id: string | "others") => call<void>("DELETE", `/auth/sessions/${encodeURIComponent(id)}`),
  resetMfa: (id: string) => call<Account>("POST", `/admin/users/${id}/reset-mfa`),
  mfaSetup: (password: string) => call<{ secret: string; uri: string; qr_svg: string }>("POST", "/auth/mfa/setup", { password }),
  mfaEnable: (otp: string) => call<Me>("POST", "/auth/mfa/enable", { otp }),
  mfaDisable: (password: string, otp: string) => call<Me>("POST", "/auth/mfa/disable", { password, otp }),
  resetTls: () => call<TlsStatus>("DELETE", "/admin/tls"),
  publicSettings: () => call<PublicSettings>("GET", "/settings"),
  costs: (pid: string) => call<ProjectCosts>("GET", `/projects/${pid}/costs`),
  setBudget: (pid: string, budget: number | null) => call<CostTotals>("PUT", `/projects/${pid}/budget`, { budget }),
  setNodeCosts: (pid: string, nid: string, body: Partial<Pick<CostNode, "cost_planned" | "cost_actual">>) =>
    call<CostNode>("PUT", `/projects/${pid}/nodes/${nid}/costs`, body),
  rates: () => call<PersonRate[]>("GET", "/admin/rates"),
  setRate: (id: string, rate: number | null) => call<PersonRate>("PUT", `/admin/rates/${id}`, { rate }),
  portfolio: () => call<PortfolioData>("GET", "/portfolio"),
  settings: () => call<AllSettings>("GET", "/admin/settings"),
  saveSettings: (body: Partial<Pick<AllSettings, Section>>) => call<AllSettings>("PUT", "/admin/settings", body),
  resetSettings: (section: Section) => call<AllSettings>("DELETE", `/admin/settings/${section}`),
  changePort: (port: number) => call<TlsStatus>("POST", "/admin/server/port", { port }),
  live: (pid: string) => call<LiveBoard>("GET", `/projects/${pid}/live`),
  changes: (pid: string) => call<ChangeList>("GET", `/projects/${pid}/changes`),
  changeOverview: () => call<ChangeOverview>("GET", "/changes"),
  changeCalendar: (start: Date, end: Date, pid?: string) =>
    call<ChangeCalendar>("GET", `/changes-calendar?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}${pid ? `&project_id=${pid}` : ""}`),
  createChange: (pid: string, body: { title: string; category: ChangeCategory; prefill: boolean }) =>
    call<Change>("POST", `/projects/${pid}/changes`, body),
  change: (id: string) => call<Change>("GET", `/changes/${id}`),
  patchChange: (id: string, version: number, body: ChangeFields) => call<Change>("PATCH", `/changes/${id}`, { version, ...body }),
  deleteChange: (id: string) => call<void>("DELETE", `/changes/${id}`),
  changeStep: (id: string, step: "submit" | "revise" | "cancel" | "start", comment?: string) =>
    call<Change>("POST", `/changes/${id}/${step}`, step === "submit" || step === "start" ? undefined : { comment: comment || null }),
  decideChange: (id: string, decision: "approuve" | "refuse", comment: string) =>
    call<Change>("POST", `/changes/${id}/decision`, { decision, comment: comment || null }),
  finishChange: (id: string, outcome: ChangeOutcome, review: string) =>
    call<Change>("POST", `/changes/${id}/finish`, { outcome, review: review || null }),
  createWindow: (body: ChangeWindowIn) => call<ChangeWindow>("POST", "/changes/windows", body),
  patchWindow: (id: string, version: number, body: Partial<ChangeWindowIn>) =>
    call<ChangeWindow>("PATCH", `/changes/windows/${id}`, { version, ...body }),
  deleteWindow: (id: string) => call<void>("DELETE", `/changes/windows/${id}`),
  saveChangePolicy: (changes: ChangePolicy) => call<unknown>("PUT", "/admin/settings", { changes }),
  docTemplates: () => call<DocTemplate[]>("GET", "/doc-templates"),
  docFields: () => call<DocField[]>("GET", "/doc-templates/fields"),
  createDocTemplate: (body: { kind: DocKind; name: string; lang: Lang; description: string | null; body: string }) =>
    call<DocTemplate>("POST", "/doc-templates", body),
  patchDocTemplate: (id: string, version: number, body: Partial<Pick<DocTemplate, "kind" | "name" | "lang" | "description" | "body">>) =>
    call<DocTemplate>("PATCH", `/doc-templates/${id}`, { version, ...body }),
  resetDocTemplate: (id: string) => call<DocTemplate>("POST", `/doc-templates/${id}/reset`),
  deleteDocTemplate: (id: string) => call<void>("DELETE", `/doc-templates/${id}`),
  previewText: (body: { body: string; project_id: string; change_id?: string | null; doc_id?: string | null; lang?: Lang; tz?: string }) =>
    call<DocPreview>("POST", "/doc-templates/preview", body),
  docs: (pid: string) => call<{ items: ProjectDoc[]; can_edit: boolean }>("GET", `/projects/${pid}/docs`),
  createDoc: (pid: string, body: { template_id: string; title?: string | null; change_id?: string | null }) =>
    call<ProjectDoc>("POST", `/projects/${pid}/docs`, body),
  patchDoc: (pid: string, id: string, version: number, body: Partial<Pick<ProjectDoc, "title" | "body" | "status" | "doc_version" | "lang" | "change_id">>) =>
    call<ProjectDoc>("PATCH", `/projects/${pid}/docs/${id}`, { version, ...body }),
  deleteDoc: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/docs/${id}`),
  deliverDoc: (pid: string, id: string, body: { doc_version: string; note: string | null }) =>
    call<ProjectDoc>("POST", `/projects/${pid}/docs/${id}/deliver?tz=${encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone)}`, body),
  downloadDoc: (pid: string, id: string, format: "pdf" | "docx", opts: { revision?: number; theme?: string | null } = {}) => {
    const q = new URLSearchParams({ format, tz: Intl.DateTimeFormat().resolvedOptions().timeZone });
    if (opts.revision) q.set("revision", String(opts.revision));
    if (opts.theme) q.set("theme", opts.theme);
    return downloadFile(`/projects/${pid}/docs/${id}/file?${q}`, `livrable.${format}`);
  },
  actuals: (pid: string) => call<Actual[]>("GET", `/projects/${pid}/actuals`),
  entries: (pid: string) => call<Entry[]>("GET", `/projects/${pid}/entries`),
  addEntry: (pid: string, body: EntryChanges & { kind: string; title: string }) => call<Entry>("POST", `/projects/${pid}/entries`, body),
  patchEntry: (pid: string, id: string, version: number, body: EntryChanges) =>
    call<Entry>("PATCH", `/projects/${pid}/entries/${id}`, { version, ...body }),
  deleteEntry: (pid: string, id: string) => call<void>("DELETE", `/projects/${pid}/entries/${id}`),
  liveAction: (pid: string, nodeId: string, action: LiveAction, reason?: string) =>
    call<LiveTask>("POST", `/projects/${pid}/nodes/${nodeId}/live`, { action, reason: reason || null }),
  notifications: () => call<{ unread: number; items: AppNotification[] }>("GET", "/me/notifications"),
  markRead: (ids: string[] = []) => call<void>("POST", "/me/notifications/read", { ids }),
  clearNotifications: () => call<void>("DELETE", "/me/notifications"),
  notifySettings: () => call<NotifySettings>("GET", "/me/notification-settings"),
  saveNotifySettings: (body: NotifySettings) => call<NotifySettings>("PUT", "/me/notification-settings", body),
  testNotify: () => call<NotifyTestResult[]>("POST", "/me/notification-settings/test"),
  notifyAdmin: () => call<NotifyAdmin>("GET", "/admin/notifications"),
  saveNotifyAdmin: (body: NotifyAdmin) => call<NotifyAdmin>("PUT", "/admin/notifications", body),
  radiusAdmin: () => call<RadiusConfig>("GET", "/admin/radius"),
  saveRadius: (body: RadiusConfigIn) => call<RadiusConfig>("PUT", "/admin/radius", body),
  testRadius: (body: RadiusTestIn) => call<RadiusTestResult>("POST", "/admin/radius/test", body),
  testMail: (to: string) => call<NotifyTestResult>("POST", "/admin/notifications/test", { to }),
  members: (pid: string) => call<Member[]>("GET", `/projects/${pid}/members`),
  setMember: (pid: string, user_id: string, role: ProjectRole) =>
    call<Member[]>("PUT", `/projects/${pid}/members`, { user_id, role }),
  removeMember: (pid: string, user_id: string) => call<Member[]>("DELETE", `/projects/${pid}/members/${user_id}`),
  projects: () => call<Project[]>("GET", "/projects"),
  nodes: (pid: string) => call<PlanNode[]>("GET", `/projects/${pid}/nodes`),
  addNode: (pid: string, body: { parent_id: string | null; kind: Kind; title: string }) =>
    call<PlanNode>("POST", `/projects/${pid}/nodes`, body),
  board: (pid: string) => call<BoardSettings>("GET", `/projects/${pid}/board`),
  saveBoard: (pid: string, body: BoardSettings) => call<BoardSettings>("PUT", `/projects/${pid}/board`, body),
  myTasks: () => call<MyTask[]>("GET", "/me/tasks"),
  teams: () => call<TeamSummary[]>("GET", "/teams"),
  team: (id: string) => call<TeamDetail>("GET", `/teams/${id}`),
  createTeam: (body: { name: string; description?: string | null; color?: string | null }) => call<TeamSummary>("POST", "/teams", body),
  updateTeam: (id: string, body: { name?: string; description?: string | null; color?: string | null }) =>
    call<TeamSummary>("PATCH", `/teams/${id}`, body),
  deleteTeam: (id: string, confirm: string) => call<void>("DELETE", `/teams/${id}?confirm=${encodeURIComponent(confirm)}`),
  setTeamMember: (id: string, user_id: string, role: TeamRole) => call<TeamDetail>("PUT", `/teams/${id}/members`, { user_id, role }),
  removeTeamMember: (id: string, user_id: string) => call<TeamDetail | null>("DELETE", `/teams/${id}/members/${user_id}`),
  createTeamPerson: (id: string, body: { display_name: string; email: string | null }) => call<Person>("POST", `/teams/${id}/people`, body),
  projectTeams: (pid: string) => call<ProjectTeamLink[]>("GET", `/projects/${pid}/teams`),
  linkTeam: (pid: string, body: { team_id: string; owner: boolean; role: ProjectRole }) =>
    call<ProjectTeamLink[]>("PUT", `/projects/${pid}/teams`, body),
  unlinkTeam: (pid: string, teamId: string) => call<ProjectTeamLink[]>("DELETE", `/projects/${pid}/teams/${teamId}`),
  addNodeTeam: (pid: string, nodeId: string, teamId: string) => call<PlanNode>("PUT", `/projects/${pid}/nodes/${nodeId}/teams/${teamId}`),
  removeNodeTeam: (pid: string, nodeId: string, teamId: string) => call<PlanNode>("DELETE", `/projects/${pid}/nodes/${nodeId}/teams/${teamId}`),
  person: (id: string) => call<PersonProfile>("GET", `/people/${id}`),
  homeStats: (start: Date, end: Date) =>
    call<HomeStats>("GET", `/me/home?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`),
  patchNode: (pid: string, id: string, body: NodeChanges & { version: number }) =>
    call<PlanNode>("PATCH", `/projects/${pid}/nodes/${id}`, body),
  addAssignee: (pid: string, nodeId: string, userId: string, is_lead?: boolean) =>
    call<PlanNode>("PUT", `/projects/${pid}/nodes/${nodeId}/assignees/${userId}`, is_lead === undefined ? undefined : { is_lead }),
  removeAssignee: (pid: string, nodeId: string, userId: string) =>
    call<PlanNode>("DELETE", `/projects/${pid}/nodes/${nodeId}/assignees/${userId}`),
  saveLayout: (pid: string, positions: { id: string; x: number | null; y: number | null }[]) =>
    call<void>("PUT", `/projects/${pid}/layout`, { positions }),
  resetLayout: (pid: string) => call<void>("DELETE", `/projects/${pid}/layout`),
  moveNode: (pid: string, id: string, parent_id: string | null, version: number, index?: number) =>
    call<PlanNode>("POST", `/projects/${pid}/nodes/${id}/move`, index === undefined ? { parent_id, version } : { parent_id, version, index }),
  schedule: (pid: string, fromNow = false) => call<Schedule>("GET", `/projects/${pid}/schedule${fromNow ? "?from_now=true" : ""}`),
  setProjectColor: (pid: string, color: string | null) => call<Project>("PUT", `/projects/${pid}/color`, { color }),
  setWindow: (pid: string, body: ProjectWindow) => call<ProjectWindow>("PUT", `/projects/${pid}/window`, body),
  dependencies: (pid: string) => call<Dependency[]>("GET", `/projects/${pid}/dependencies`),
  addDependency: (pid: string, body: Dependency) => call<Dependency>("POST", `/projects/${pid}/dependencies`, body),
  removeDependency: (pid: string, d: Dependency) =>
    call<void>("DELETE", `/projects/${pid}/dependencies/${d.node_id}/${d.depends_on_id}`),
  addItem: (pid: string, nodeId: string, label: string, extra?: Partial<Omit<ChecklistItem, "label">> & { position?: number }) =>
    call<PlanNode>("POST", `/projects/${pid}/nodes/${nodeId}/checklist`, { label, ...extra }),
  pasteItems: (pid: string, nodeId: string, items: PasteItem[], columns?: string[] | null) =>
    call<PlanNode>("POST", `/projects/${pid}/nodes/${nodeId}/checklist/paste`, { items, ...(columns ? { columns } : {}) }),
  setChecklistColumns: (pid: string, nodeId: string, columns: string[] | null) =>
    call<PlanNode>("PUT", `/projects/${pid}/nodes/${nodeId}/checklist/columns`, { columns }),
  readChecklistFile,
  applyTemplate: (pid: string, nodeId: string, template: string) =>
    call<PlanNode>("POST", `/projects/${pid}/nodes/${nodeId}/checklist/template`, { template }),
  reorderItems: (pid: string, nodeId: string, ids: string[]) =>
    call<PlanNode>("PUT", `/projects/${pid}/nodes/${nodeId}/checklist/order`, { ids }),
  editItem: (pid: string, itemId: string, body: { label?: string; is_blocking?: boolean }) =>
    call<PlanNode>("PATCH", `/projects/${pid}/checklist/${itemId}`, body),
  deleteItem: (pid: string, itemId: string) => call<PlanNode>("DELETE", `/projects/${pid}/checklist/${itemId}`),
  toggle: (pid: string, itemId: string, is_done: boolean) =>
    call<PlanNode>("PUT", `/projects/${pid}/checklist/${itemId}`, { is_done }),
  setCheck: (pid: string, itemId: string, body: CheckConfig) =>
    call<PlanNode>("PUT", `/projects/${pid}/checklist/${itemId}/check`, body),
  dropCheck: (pid: string, itemId: string) => call<PlanNode>("DELETE", `/projects/${pid}/checklist/${itemId}/check`),
  runCheck: (pid: string, itemId: string) => call<PlanNode>("POST", `/projects/${pid}/checklist/${itemId}/check/run`),
  runNodeChecks: (pid: string, nodeId: string) => call<PlanNode>("POST", `/projects/${pid}/nodes/${nodeId}/checks/run`),
  tryCheck: (pid: string, body: CheckConfig) => call<CheckResult>("POST", `/projects/${pid}/checks/try`, body),
  mappings: (pid: string) => call<Mapping[]>("GET", `/projects/${pid}/addressing`),
  plans: (pid: string) => call<Plan[]>("GET", `/projects/${pid}/addressing/plans`),
  addPlan: (pid: string, body: PlanInput) => call<Plan[]>("POST", `/projects/${pid}/addressing/plans`, body),
  updatePlan: (pid: string, id: string, body: PlanInput) => call<Plan[]>("PUT", `/projects/${pid}/addressing/plans/${id}`, body),
  deletePlan: (pid: string, id: string) => call<Plan[]>("DELETE", `/projects/${pid}/addressing/plans/${id}`),
  addMapping: (pid: string, body: MappingInput) => call<Mapping[]>("POST", `/projects/${pid}/addressing`, body),
  updateMapping: (pid: string, id: string, body: MappingInput) => call<Mapping[]>("PUT", `/projects/${pid}/addressing/${id}`, body),
  deleteMapping: (pid: string, id: string) => call<Mapping[]>("DELETE", `/projects/${pid}/addressing/${id}`),
  importCsv: (pid: string, csv: string) => call<Mapping[]>("POST", `/projects/${pid}/addressing/import`, { csv }),
  setIpStatus: (pid: string, id: string, status: Mapping["status"]) =>
    call<Mapping[]>("PATCH", `/projects/${pid}/addressing/${id}`, { status }),
};

export interface StatusStyle { label: string; label_en?: string | null; color: string }
export interface Branding { app_name: string; accent: string; logo: string | null }
export type Statuses = Record<Status, StatusStyle>;
export type Section = "branding" | "statuses" | "kinds" | "checklists" | "theme" | "trash" | "map" | "checks" | "colors" | "exports" | "modules";
/** Modules facultatifs de gestion de projet, réglés par l'administrateur. */
export interface CostModuleSettings {
  enabled: boolean; currency: string; default_rate: number | null; done_counts_planned: boolean;
  visible_to: "chefs" | "membres"; warn_pct: number;
}
export interface ModulesSettings { costs: CostModuleSettings; portfolio: { enabled: boolean; horizon_days: number } }
export interface CostNode {
  id: string; cost_planned: number | null; cost_actual: number | null; spent_min: number | null;
  fixed_planned: number; fixed_actual: number; labour_planned: number; labour_actual: number;
  hours_planned: number; hours_actual: number; hours_assumed: boolean; missing_rate: boolean;
  planned: number; actual: number; planned_total: number; actual_total: number; forecast_total: number;
}
export interface CostTotals {
  budget: number | null; planned: number; actual: number; forecast: number; variance: number; remaining: number | null;
  consumed_pct: number | null; fixed_planned: number; fixed_actual: number; labour_planned: number; labour_actual: number;
  state: CostState;
}
export interface ProjectCosts {
  currency: string; can_edit: boolean; warn_pct: number; default_rate: number | null; done_counts_planned: boolean;
  totals: CostTotals; nodes: CostNode[];
  people: { id: string; name: string; rate: number | null; default_rate: boolean; hours_planned: number; hours_actual: number; planned: number; actual: number }[];
  missing_rates: string[];
}
export interface PersonRate { id: string; name: string; email: string | null; has_login: boolean; rate: number | null }
export interface PortfolioData { currency: string | null; items: PortfolioRow[]; teams: { id: string; name: string; color: string | null }[] }
/** Couleurs proposées pour les tâches : jeu prédéfini, couleurs de l'organisation, saisie libre. */
export interface OrgColors { palette: TaskPaletteKey; custom: { name: string; hex: string }[]; allow_free: boolean }
export interface ChecksSettings {
  enabled: boolean; project_networks: boolean; extra_networks: string[]; per_minute: number; timeout: number;
  /** Préfixe minimal d'un réseau du plan d'adressage pour compter dans les vérifications. */
  min_prefix_v4: number; min_prefix_v6: number;
}
export interface PublicSettings {
  branding: Branding; statuses: Statuses; theme: Theme; kinds: { key: string; label: string }[];
  checklists: { key: string; label: string; count: number }[];
  trash_days: number; checks_enabled?: boolean;
  map?: MapMove;
  /** Domaines dont les comptes se connectent par RADIUS ; null si RADIUS est coupé. */
  radius_domains?: string[] | null;
  /** Fournisseurs SSO actifs : un bouton chacun sur l'écran de connexion. */
  sso?: { id: string; label: string; kind: "oidc" | "saml"; domains: string[] }[];
  /** Les boutons SSO passent devant, le formulaire mot de passe reste derrière un lien. */
  sso_first?: boolean;
  passkeys?: boolean;
  colors?: OrgColors;
  exports?: ExportThemes;
  modules?: { costs: boolean; portfolio: boolean; currency: string; costs_visible_to?: "chefs" | "membres" };
}
export interface ChecklistTemplate {
  key: string; label: string; label_en?: string | null; items: { label: string; is_blocking: boolean }[];
  items_en?: { label: string; is_blocking: boolean }[];
}
export type KindTree = { title: string; tasks: { title: string; key_point: boolean }[] }[];
/** label_en et tree_en : variantes anglaises facultatives ; vides, le français sert dans les deux langues. */
export interface KindDef { key: string; label: string; label_en?: string | null; tree: KindTree; tree_en?: KindTree }
export interface AllSettings {
  branding: Branding; statuses: Statuses; kinds: { items: KindDef[] }; checklists: { items: ChecklistTemplate[] };
  theme: Theme; trash: { days: number }; map: MapMove; checks: ChecksSettings; colors: OrgColors;
  exports: ExportThemes;
  modules: ModulesSettings;
  customized: string[];
}
/** Modèles de check-lists proposés dans le panneau d'une tâche (mis à jour par applySettings). */
export const CHECKLIST_TEMPLATES: { key: string; label: string; count: number }[] = [];

export const BRAND: { name: string; logo: string | null } = { name: "Mind Mapper", logo: null };
/** Jours pendant lesquels un élément supprimé reste dans la corbeille (réglé par l'administrateur). */
export const TRASH = { days: 30 };
/** Vérifications automatiques activées par l'administrateur. */
export const CHECKS = { enabled: true };
/** Déplacement par défaut sur la carte, réglé par l'administrateur (mis à jour par applySettings). */
export const MAP_MOVE: MapMove = { drag: "bloc", animation: true };
/** Comptes du domaine : null si RADIUS est coupé, sinon les domaines routés (vide : tous). */
export const RADIUS: { domains: string[] | null } = { domains: null };
/** Fournisseurs SSO proposés à la connexion (mis à jour par applySettings). */
export const SSO: { providers: NonNullable<PublicSettings["sso"]>; first: boolean; passkeys: boolean } = { providers: [], first: false, passkeys: true };
/** Couleurs des tâches réglées par l'administrateur (mis à jour par applySettings). */
export const ORG_COLORS: OrgColors = { palette: "standard", custom: [], allow_free: true };
/** Thèmes des fichiers exportés, réglés par l'administrateur (mis à jour par applySettings). */
export const EXPORT_THEMES: ExportThemes = { items: [], default: "classique", allow_custom: true };
/** Modules facultatifs actifs (mis à jour par applySettings). Coupés, ils n'apparaissent nulle part. */
export const MODULES: { costs: boolean; portfolio: boolean; currency: string; costs_visible_to?: "chefs" | "membres" } = {
  costs: false, portfolio: false, currency: "EUR", costs_visible_to: "chefs",
};
/** Couleur principale de l'application : accent des thèmes d'export qui n'en fixent pas. */
export const APP_ACCENT = { value: "#ff2e7e" };
/** Applique la personnalisation : libellés, nom, logo, thème. */
export function applySettings(s: PublicSettings) {
  for (const k of Object.keys(KIND_LABEL)) delete KIND_LABEL[k];
  for (const k of s.kinds) KIND_LABEL[k.key] = k.label;
  for (const [k, v] of Object.entries(s.statuses)) STATUS_LABEL[k as Status] = v.label;
  CHECKLIST_TEMPLATES.splice(0, CHECKLIST_TEMPLATES.length, ...s.checklists);
  BRAND.name = s.branding.app_name;
  BRAND.logo = s.branding.logo;
  TRASH.days = s.trash_days ?? 30;
  CHECKS.enabled = s.checks_enabled ?? true;
  Object.assign(MAP_MOVE, { drag: "bloc", animation: true }, s.map);
  RADIUS.domains = s.radius_domains ?? null;
  SSO.providers = s.sso ?? [];
  SSO.first = !!s.sso_first;
  SSO.passkeys = s.passkeys !== false;
  Object.assign(ORG_COLORS, { palette: "standard", custom: [], allow_free: true }, s.colors);
  Object.assign(EXPORT_THEMES, { items: [], default: "classique", allow_custom: true }, s.exports);
  Object.assign(MODULES, { costs: false, portfolio: false, currency: "EUR", costs_visible_to: "chefs" }, s.modules);
  APP_ACCENT.value = s.theme?.accent ?? s.branding.accent;
  document.title = s.branding.app_name;
  // Couleurs et apparence : variables CSS posées par le moteur de thème, sans balise style injectée.
  setSiteTheme(s.theme ?? { ...DEFAULT_THEME, accent: s.branding.accent }, s.statuses);
}

export const STATUS_LABEL: Record<Status, string> = {
  a_faire: "À faire", en_cours: "En cours", termine: "Terminé", bloque: "Bloqué",
};
