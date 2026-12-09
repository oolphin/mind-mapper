// Connexion SSO (OIDC, SAML) : appels de l'onglet administrateur et de l'écran de connexion.
import { call } from "./api";

export type SsoKind = "oidc" | "saml";
export interface SsoRule { value: string; admin: boolean; team_id: string | null; team_role: "membre" | "manager" }
export interface SsoProvider {
  id: string; kind: SsoKind; label: string; enabled: boolean;
  issuer: string; client_id: string; client_secret?: string | null; has_secret?: boolean;
  client_auth: "basic" | "post" | "none"; scopes: string;
  subject_claim: string; email_claim: string; name_claim: string; groups_claim: string;
  require_email_verified: boolean; use_userinfo: boolean; ca_pem: string;
  idp_entity_id: string; idp_sso_url: string; idp_certs: string[]; sp_entity_id: string;
  email_attribute: string; name_attribute: string; groups_attribute: string; allow_sha1: boolean;
  domains: string[]; auto_create: boolean; default_admin: boolean; rules: SsoRule[]; required_groups: string[];
  remove_from_teams: boolean; require_app_totp: boolean;
}
export interface SsoCert { subject: string; not_before: string; not_after: string; expired: boolean; fingerprint: string }
export interface SsoProviderOut extends SsoProvider {
  endpoints: { redirect_uri: string; acs_url: string; entity_id: string; metadata_url: string; start_url: string };
  accounts: number; certs: SsoCert[];
}
export interface SsoConfig {
  providers: SsoProviderOut[]; public_url: string; sso_first: boolean; base_url: string;
  can_store_secret: boolean; local_admins: number; teams: { id: string; name: string }[];
}
export interface SsoCheck { ok: boolean; steps: { label: string; ok: boolean; detail: string }[] }
export interface SsoTestResult {
  provider: string; label: string; kind: SsoKind; at: string; error?: string;
  subject?: string; email?: string | null; email_verified?: boolean; name?: string | null; groups?: string[];
  claims?: Record<string, unknown>;
  decision?: {
    ok: boolean; reason: string; message: string; action: string; account: string | null; admin: boolean | null;
    teams: { name: string; role: string | null; before: string | null }[];
  };
}

export const ssoApi = {
  config: () => call<SsoConfig>("GET", "/admin/sso"),
  save: (body: { providers: SsoProvider[]; public_url: string; sso_first: boolean }) => call<SsoConfig>("PUT", "/admin/sso", body),
  check: (p: SsoProvider) => call<SsoCheck>("POST", "/admin/sso/check", p),
  metadata: (xml: string) =>
    call<{ entity_id: string; sso_url: string; certs: string[]; cert_info: SsoCert[] }>("POST", "/admin/sso/metadata", { xml }),
  startTest: (id: string) => call<{ url: string }>("POST", `/admin/sso/${encodeURIComponent(id)}/test`),
  testResult: () => call<SsoTestResult>("GET", "/admin/sso/test-result"),
  mfa: (otp: string) => call<void>("POST", "/auth/sso/mfa", { otp }),
};

/** Départ vers le fournisseur : navigation complète (pas de fetch), le retour revient sur /. */
export function startSso(id: string) {
  window.location.assign(`/api/auth/sso/${encodeURIComponent(id)}/start`);
}

export function blankProvider(kind: SsoKind, n: number): SsoProvider {
  return {
    id: kind === "oidc" ? `oidc-${n}` : `saml-${n}`, kind, label: kind === "oidc" ? "Entra ID" : "ADFS", enabled: false,
    issuer: "", client_id: "", client_secret: "", client_auth: "basic", scopes: "openid profile email",
    subject_claim: "sub", email_claim: "email", name_claim: "name", groups_claim: "groups",
    require_email_verified: true, use_userinfo: false, ca_pem: "",
    idp_entity_id: "", idp_sso_url: "", idp_certs: [], sp_entity_id: "",
    email_attribute: "", name_attribute: "", groups_attribute: "", allow_sha1: false,
    domains: [], auto_create: true, default_admin: false, rules: [], required_groups: [],
    remove_from_teams: false, require_app_totp: false,
  };
}
