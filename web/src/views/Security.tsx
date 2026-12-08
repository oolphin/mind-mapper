import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Blocked, type SecurityEvent } from "../api";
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
};
const ALERT = new Set(["login_failed", "login_locked", "ip_blocked", "reauth_failed", "mfa_enable_failed", "tls_key_exported", "break_glass"]);

const minutes = (s: number) => `${Math.max(1, Math.ceil(s / 60))} min`;

function detail(e: SecurityEvent): string {
  const d = e.detail ?? {};
  const parts = Object.entries(d).map(([k, v]) => `${k} : ${String(v)}`);
  return parts.join(", ");
}

/** Politique anti force brute, blocages en cours et derniers événements de sécurité. */
export function Security() {
  const qc = useQueryClient();
  const sec = useQuery({ queryKey: ["security"], queryFn: api.security, refetchInterval: 30_000 });
  const unblock = useMutation({
    mutationFn: ({ kind, value }: { kind: "email" | "ip"; value: string }) => api.unblock(kind, value),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["security"] }),
  });

  if (sec.isPending) return <div className="card"><p>{t("Chargement…")}</p></div>;
  if (sec.error) return <div className="card"><p className="err">{sec.error.message}</p></div>;
  const { policy: p, blocked_emails, blocked_ips, events, admins_without_mfa } = sec.data;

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
