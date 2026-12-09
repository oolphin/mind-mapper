import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { type AccountSecurity, api, ApiError, type Blocked, type SecurityEvent } from "../api";
import { fmtDateTime, t } from "../i18n";

const LABELS: Record<string, string> = {
  login: "Connexion",
  login_failed: "Échec de connexion",
  login_locked: "Identifiant bloqué",
  ip_blocked: "Adresse IP bloquée",
  reauth_failed: "Mot de passe ressaisi incorrect",
  unblock: "Blocage levé",
  user_unlock: "Compte déverrouillé",
  password_change: "Mot de passe changé",
  password_reset: "Mot de passe réinitialisé",
  mfa_enable: "Double authentification activée",
  mfa_disable: "Double authentification désactivée",
  mfa_reset: "Double authentification retirée par un admin",
  break_glass: "Accès de secours depuis le serveur",
  mfa_enable_failed: "Code TOTP refusé à l'activation",
  tls_custom: "Certificat importé",
  tls_internal: "Retour au certificat interne",
  tls_export: "Certificat exporté",
  tls_key_export_request: "Export de clé demandé",
  tls_key_exported: "Clé privée exportée",
  https_port: "Port HTTPS changé",
  login_new_ip: "Connexion depuis une nouvelle adresse",
  sessions_closed: "Sessions fermées par leur titulaire",
  security_policy: "Politique des comptes modifiée",
  radius_config: "Réglages RADIUS modifiés",
  radius_test: "Test RADIUS",
  radius_challenge: "Second facteur RADIUS demandé",
  radius_unreachable: "Serveur RADIUS injoignable",
  radius_role: "Rôle changé par le groupe RADIUS",
};
const ALERT = new Set([
  "login_failed", "login_locked", "ip_blocked", "reauth_failed", "mfa_enable_failed", "tls_key_exported", "break_glass",
  "login_new_ip", "radius_unreachable",
]);

/** Politique des comptes : longueur, mots interdits, Have I Been Pwned, double authentification imposée, alertes. */
function AccountPolicy({ value, mfaActive }: { value: AccountSecurity; mfaActive: boolean }) {
  const qc = useQueryClient();
  const [form, setForm] = useState<AccountSecurity>(value);
  const [words, setWords] = useState(value.banned_words.join(", "));
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { setForm(value); setWords(value.banned_words.join(", ")); }, [value]);
  const save = useMutation({
    mutationFn: (v: { accounts: AccountSecurity; password: string; otp: string | null }) =>
      api.saveAccountPolicy(v.accounts, v.password, v.otp),
    onSuccess: () => { setMsg({ ok: true, text: t("Politique enregistrée.") }); qc.invalidateQueries({ queryKey: ["security"] }); },
    onError: (e: Error) => setMsg({ ok: false, text: e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message }),
  });
  const set = <K extends keyof AccountSecurity>(k: K, v: AccountSecurity[K]) => setForm((f) => ({ ...f, [k]: v }));

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const banned = words.split(/[,;\n]/).map((w) => w.trim()).filter(Boolean);
    save.mutate({
      accounts: { ...form, banned_words: banned },
      password: String(f.get("password") ?? ""),
      otp: mfaActive ? String(f.get("otp") ?? "") : null,
    });
  }

  return (
    <form className="stackv" onSubmit={submit}>
      <h3>{t("Politique des comptes")}</h3>
      <label>
        {t("Longueur minimale des mots de passe")}
        <input type="number" min={12} max={128} value={form.min_length}
          onChange={(e) => set("min_length", Math.max(12, Number(e.target.value) || 12))} />
      </label>
      <p className="note">
        {t("Chaque nouveau mot de passe est comparé, sans connexion à Internet, à une liste de mots de passe divulgués et aux mots qui servent de base aux plus courants (« Soleil2025! », « P@ssw0rd-1 »…).")}
      </p>
      <label>
        {t("Mots interdits dans les mots de passe (nom de la société, des sites…), séparés par des virgules")}
        <input value={words} onChange={(e) => setWords(e.target.value)} placeholder={t("ex. : acme, lyon, siege")} />
      </label>
      <label className="row">
        <input type="checkbox" checked={form.hibp_online} onChange={(e) => set("hibp_online", e.target.checked)} />
        {t("Vérifier aussi auprès de Have I Been Pwned")}
      </label>
      <p className="note">
        {t("Seuls les 5 premiers caractères de l'empreinte SHA-1 du mot de passe partent sur Internet, jamais le mot de passe. Sans réponse du service, le contrôle hors ligne suffit.")}
      </p>
      <label className="row">
        <input type="checkbox" checked={form.mfa_admins} onChange={(e) => set("mfa_admins", e.target.checked)} />
        {t("Imposer la double authentification aux administrateurs")}
      </label>
      <label className="row">
        <input type="checkbox" checked={form.mfa_everyone} onChange={(e) => set("mfa_everyone", e.target.checked)} />
        {t("Imposer la double authentification à tous les comptes")}
      </label>
      <label className="row">
        <input type="checkbox" checked={form.alert_new_ip} onChange={(e) => set("alert_new_ip", e.target.checked)} />
        {t("Prévenir la personne quand son compte se connecte depuis une adresse inhabituelle")}
      </label>
      <p className="note">{t("Confirmez avec votre mot de passe pour enregistrer.")}</p>
      <div className="row">
        <label>{t("Mot de passe")}<input name="password" type="password" autoComplete="current-password" required /></label>
        {mfaActive && (
          <label>{t("Code")}<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" required /></label>
        )}
      </div>
      {msg && <p className={msg.ok ? "ok" : "err"} role="status">{msg.text}</p>}
      <div><button className="btn" disabled={save.isPending}>{t("Enregistrer la politique")}</button></div>
    </form>
  );
}

const minutes = (s: number) => `${Math.max(1, Math.ceil(s / 60))} min`;

function detail(e: SecurityEvent): string {
  const d = e.detail ?? {};
  const parts = Object.entries(d).map(([k, v]) => `${k} : ${String(v)}`);
  return parts.join(", ");
}

/** Politique anti force brute, blocages en cours et derniers événements de sécurité. */
export function Security({ mfaActive = false }: { mfaActive?: boolean }) {
  const qc = useQueryClient();
  const sec = useQuery({ queryKey: ["security"], queryFn: api.security, refetchInterval: 30_000 });
  const unblock = useMutation({
    mutationFn: ({ kind, value }: { kind: "email" | "ip"; value: string }) => api.unblock(kind, value),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["security"] }),
  });

  if (sec.isPending) return <div className="card"><p>{t("Chargement…")}</p></div>;
  if (sec.error) return <div className="card"><p className="err">{sec.error.message}</p></div>;
  const { policy: p, accounts, blocked_emails, blocked_ips, events, admins_without_mfa, totp_encrypted, totp_plain_count } = sec.data;

  const list = (items: Blocked[], kind: "email" | "ip") =>
    items.length === 0 ? <p className="note">{t("Aucun.")}</p> : (
      <ul>
        {items.map((b) => (
          <li key={b.value} className="row">
            <code>{b.value}</code> {t("encore {time}", { time: minutes(b.seconds) })}
            <button className="btn ghost sm" disabled={unblock.isPending} onClick={() => unblock.mutate({ kind, value: b.value })}>
              {t("Débloquer")}
            </button>
          </li>
        ))}
      </ul>
    );

  return (
    <div className="card stackv">
      <h2>{t("Sécurité")}</h2>
      {admins_without_mfa.length > 0 && (
        <p className="err" role="alert">
          {t("Administrateurs sans double authentification : {list}. Chacun peut l'activer en cliquant sur son nom en haut à droite.", { list: admins_without_mfa.join(", ") })}
        </p>
      )}
      {!totp_encrypted && (
        <p className="err" role="alert">
          {t("MM_SECRET_KEY est absente de /etc/mind-mapper/api.env : les secrets de double authentification restent en clair dans la base. Relancez l'installation pour la créer.")}
        </p>
      )}
      {totp_encrypted && totp_plain_count > 0 && (
        <p className="note">
          {t("{n} secret(s) de double authentification encore en clair : ils seront chiffrés à la prochaine connexion de leur titulaire.", { n: totp_plain_count })}
        </p>
      )}
      <AccountPolicy value={accounts} mfaActive={mfaActive} />
      <details>
        <summary>{t("Politique en vigueur")}</summary>
        <ul className="note">
          <li>
            {t("Identifiant bloqué après {n} échecs, d'abord {lock} min, puis le double à chaque nouvelle série (au plus {max} h). Les adresses inexistantes sont traitées de la même façon.", {
              n: p.login_max_failures, lock: p.login_lock_minutes, max: Math.round(p.login_lock_max_minutes / 60),
            })}
          </li>
          <li>{t("Adresse IP bloquée {lock} min après {n} échecs en {window} min, tous comptes confondus.", {
            lock: p.login_ip_lock_minutes, n: p.login_ip_max_failures, window: p.login_ip_window_minutes,
          })}</li>
          <li>{t("API limitée à {n} requêtes par minute et par adresse.", { n: p.api_rate_per_minute })}</li>
          <li>
            {t("Session fermée après {idle} min sans activité, {ttl} h au plus, {max} sessions ouvertes au plus par compte.", {
              idle: p.session_idle_minutes, ttl: p.session_ttl_hours, max: p.max_sessions_per_user,
            })}
          </li>
        </ul>
        <p className="note">{t("Ces valeurs se règlent dans /etc/mind-mapper/api.env (variables MM_LOGIN_*, MM_SESSION_*, MM_API_RATE_PER_MINUTE).")}</p>
      </details>
      <h3>{t("Identifiants bloqués")}</h3>
      {list(blocked_emails, "email")}
      <h3>{t("Adresses IP bloquées")}</h3>
      {list(blocked_ips, "ip")}
      <h3>{t("Derniers événements")}</h3>
      <div className="scroll">
        <table>
          <thead><tr><th>{t("Date")}</th><th>{t("Événement")}</th><th>{t("Compte")}</th><th>{t("Adresse")}</th><th>{t("Détail")}</th></tr></thead>
          <tbody>
            {events.map((e, i) => (
              <tr key={`${e.at}-${i}`} className={ALERT.has(e.action) ? "err" : undefined}>
                <td>{fmtDateTime(e.at)}</td>
                <td>{LABELS[e.action] ? t(LABELS[e.action]) : e.action}</td>
                <td>{e.who ?? "—"}</td>
                <td>{e.ip ?? "—"}</td>
                <td>{detail(e)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
