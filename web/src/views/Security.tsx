import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { type AccountSecurity, api, ApiError, type Blocked, type Lockout, type SecurityEvent } from "../api";
import { fmtDateTime, t } from "../i18n";

const LABELS: Record<string, string> = {
  login: "Connexion",
  login_failed: "Échec de connexion",
  login_locked: "Identifiant bloqué",
  account_locked: "Compte verrouillé jusqu'à déblocage",
  lockout_policy: "Règles de verrouillage modifiées",
  logs_settings: "Réglages des journaux modifiés",
  logs_export: "Journaux exportés",
  syslog_test: "Test d'envoi syslog",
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
  session_hijack: "Session refusée (cookie réutilisé ailleurs)",
  passkey_add: "Clé d'accès ajoutée",
  passkey_delete: "Clé d'accès retirée",
  login_refused: "Connexion par mot de passe refusée (clé d'accès exigée)",
  reauth: "Identité confirmée pour une action sensible",
};
export const SECURITY_LABELS = LABELS;
const ALERT = new Set([
  "login_failed", "login_locked", "account_locked", "ip_blocked", "reauth_failed", "mfa_enable_failed", "tls_key_exported", "break_glass",
  "login_new_ip", "radius_unreachable", "session_hijack",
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
      <h3>{t("Sessions et vol de cookie")}</h3>
      <p className="note">
        {t("Le cookie de session est déjà inaccessible aux scripts et jamais envoyé par un autre site. Ces réglages limitent ce qu'un voleur pourrait faire d'un cookie copié depuis le poste.")}
      </p>
      <label className="row">
        <input type="checkbox" checked={form.session_bind_agent} onChange={(e) => set("session_bind_agent", e.target.checked)} />
        {t("Fermer la session si le navigateur change (empreinte du navigateur)")}
      </label>
      <label>
        {t("Lier la session à l'adresse IP")}
        <select value={form.session_bind_ip} onChange={(e) => set("session_bind_ip", e.target.value as AccountSecurity["session_bind_ip"])}>
          <option value="off">{t("Non (portables, 4G, VPN qui changent d'adresse)")}</option>
          <option value="network">{t("Au même réseau (/24 en IPv4, /64 en IPv6)")}</option>
          <option value="exact">{t("À la même adresse exacte")}</option>
        </select>
      </label>
      <label>
        {t("Renouveler le jeton de session toutes les (minutes, 0 = jamais)")}
        <input type="number" min={0} max={720} value={form.session_rotate_minutes}
          onChange={(e) => set("session_rotate_minutes", Math.min(720, Math.max(0, Number(e.target.value) || 0)))} />
      </label>
      <p className="note">
        {t("Une session refusée est fermée et notée « Session refusée » dans les événements. Les modifications sensibles d'administration demandent en plus une confirmation si la dernière connexion date de plus de 10 minutes.")}
      </p>
      <h3>{t("Clés d'accès (passkeys)")}</h3>
      <label className="row">
        <input type="checkbox" checked={form.passkeys} onChange={(e) => set("passkeys", e.target.checked)} />
        {t("Autoriser les clés d'accès (empreinte, visage, clé de sécurité)")}
      </label>
      <label className="row">
        <input type="checkbox" checked={form.passkey_admins_only} disabled={!form.passkeys}
          onChange={(e) => set("passkey_admins_only", e.target.checked)} />
        {t("Un administrateur qui a une clé d'accès ne peut plus se connecter par mot de passe")}
      </label>
      <p className="note">
        {t("Gardez au moins un compte administrateur sans cette contrainte, ou l'accès de secours en ligne de commande, au cas où une clé serait perdue.")}
      </p>
      <h3>{t("Annuaire")}</h3>
      <label>
        {t("Annuaire des personnes visible par")}
        <select value={form.directory_scope} onChange={(e) => set("directory_scope", e.target.value as AccountSecurity["directory_scope"])}>
          <option value="all">{t("Tous les comptes")}</option>
          <option value="shared">{t("Seulement les personnes avec qui on partage une équipe ou une intervention")}</option>
        </select>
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

/** Verrouillage des comptes : seuil, durée, progression, verrouillage permanent, alerte aux administrateurs. */
function LockoutPolicy({ value, mfaActive }: { value: Lockout; mfaActive: boolean }) {
  const qc = useQueryClient();
  const [form, setForm] = useState<Lockout>(value);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => setForm(value), [value]);
  const save = useMutation({
    mutationFn: (v: { lockout: Lockout; password: string; otp: string | null }) => api.saveLockout(v.lockout, v.password, v.otp),
    onSuccess: () => { setMsg({ ok: true, text: t("Règles de verrouillage enregistrées.") }); qc.invalidateQueries({ queryKey: ["security"] }); },
    onError: (e: Error) => setMsg({ ok: false, text: e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message }),
  });
  const num = (k: keyof Lockout, min: number, max: number) => (
    <input type="number" min={min} max={max} value={form[k] as number}
      onChange={(e) => setForm((f) => ({ ...f, [k]: Math.min(max, Math.max(min, Number(e.target.value) || min)) }))} />
  );
  // Exemple de progression, pour que la règle se lise sans calcul
  const steps: string[] = [];
  for (let i = 0, m = form.lock_minutes; i < 4; i++, m = Math.min(m * 2, form.max_minutes)) {
    if (form.permanent_after && i >= form.permanent_after) { steps.push(t("verrouillé")); break; }
    steps.push(m >= 60 ? `${Math.round((m / 60) * 10) / 10} h` : `${m} min`);
    if (!form.progressive) break;
  }

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    save.mutate({ lockout: form, password: String(f.get("password") ?? ""), otp: mfaActive ? String(f.get("otp") ?? "") : null });
  }

  return (
    <form className="stackv" onSubmit={submit}>
      <h3>{t("Verrouillage des comptes")}</h3>
      <div className="row wrap">
        <label>{t("Échecs avant blocage")}{num("max_failures", 3, 50)}</label>
        <label>{t("Durée du premier blocage (min)")}{num("lock_minutes", 1, 1440)}</label>
        <label>{t("Durée maximale (min)")}{num("max_minutes", 1, 10080)}</label>
      </div>
      <label className="row">
        <input type="checkbox" checked={form.progressive} onChange={(e) => setForm((f) => ({ ...f, progressive: e.target.checked }))} />
        {t("Doubler la durée à chaque nouvelle série d'échecs")}
      </label>
      <label className="row">
        <input type="checkbox" checked={form.permanent_after > 0}
          onChange={(e) => setForm((f) => ({ ...f, permanent_after: e.target.checked ? Math.max(1, f.permanent_after || 3) : 0 }))} />
        {t("Verrouiller jusqu'à déblocage par un administrateur")}
      </label>
      {form.permanent_after > 0 && (
        <label>{t("Après combien de séries d'échecs")}{num("permanent_after", 1, 20)}</label>
      )}
      <p className="note">
        {t("Progression : {steps}. Un identifiant qui n'existe pas est traité exactement comme un vrai, pour ne pas révéler quels comptes existent.", { steps: steps.join(" → ") })}
      </p>
      <div className="row wrap">
        <label>{t("Échecs par adresse IP")}{num("ip_max_failures", 5, 1000)}</label>
        <label>{t("Sur une fenêtre de (min)")}{num("ip_window_minutes", 1, 1440)}</label>
        <label>{t("Blocage de l'adresse (min)")}{num("ip_lock_minutes", 1, 10080)}</label>
      </div>
      <label className="row">
        <input type="checkbox" checked={form.notify_admins} onChange={(e) => setForm((f) => ({ ...f, notify_admins: e.target.checked }))} />
        {t("Prévenir les administrateurs à chaque verrouillage (cloche, et mail ou Teams selon leurs préférences)")}
      </label>
      <p className="note">
        {t("S'applique à toutes les voies de connexion : mot de passe local, comptes du domaine (la demande ne part pas vers RADIUS tant que l'identifiant est bloqué), code TOTP après le SSO et ressaisies du mot de passe. Un verrouillage permanent bloque aussi le SSO. Sur le serveur, sudo mind-mapper-secours le lève pour un administrateur.")}
      </p>
      <div className="row">
        <label>{t("Mot de passe")}<input name="password" type="password" autoComplete="current-password" required /></label>
        {mfaActive && (
          <label>{t("Code")}<input name="otp" inputMode="numeric" pattern="\d{6}" autoComplete="one-time-code" required /></label>
        )}
      </div>
      {msg && <p className={msg.ok ? "ok" : "err"} role="status">{msg.text}</p>}
      <div><button className="btn" disabled={save.isPending}>{t("Enregistrer le verrouillage")}</button></div>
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
  const { policy: p, accounts, lockout, blocked_emails, blocked_ips, events, admins_without_mfa, totp_encrypted, totp_plain_count } = sec.data;

  const list = (items: Blocked[], kind: "email" | "ip") =>
    items.length === 0 ? <p className="note">{t("Aucun.")}</p> : (
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>{kind === "email" ? t("Identifiant") : t("Adresse")}</th>
              {kind === "email" && <th>{t("Compte")}</th>}
              <th>{t("État")}</th>
              {kind === "email" && <th>{t("Échecs")}</th>}
              {kind === "email" && <th>{t("Dernière adresse")}</th>}
              <th />
            </tr>
          </thead>
          <tbody>
            {items.map((b) => (
              <tr key={b.value}>
                <td><code>{b.value}</code></td>
                {kind === "email" && <td>{b.account ?? <span className="note">{t("aucun compte")}</span>}</td>}
                <td className={b.permanent ? "err" : undefined}>
                  {b.permanent ? t("verrouillé jusqu'à déblocage") : t("encore {time}", { time: minutes(b.seconds) })}
                </td>
                {kind === "email" && <td>{b.failures ?? "—"}</td>}
                {kind === "email" && <td>{b.last_ip ?? "—"}</td>}
                <td>
                  <button className="btn ghost sm" disabled={unblock.isPending} onClick={() => unblock.mutate({ kind, value: b.value })}>
                    {kind === "email" ? t("Déverrouiller") : t("Débloquer")}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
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
      <h3>{t("Comptes et identifiants verrouillés")}</h3>
      {list(blocked_emails, "email")}
      <h3>{t("Adresses IP bloquées")}</h3>
      {list(blocked_ips, "ip")}
      <LockoutPolicy value={lockout} mfaActive={mfaActive} />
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
        <p className="note">{t("Le verrouillage se règle ci-dessus. Les sessions et le débit de l'API se règlent dans /etc/mind-mapper/api.env (variables MM_SESSION_*, MM_API_RATE_PER_MINUTE).")}</p>
      </details>
      <h3>{t("Derniers événements")}</h3>
      <p className="note">{t("L'historique complet, avec recherche et export, est dans l'onglet Journaux.")}</p>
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
