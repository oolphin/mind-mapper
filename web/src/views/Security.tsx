import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Blocked, type SecurityEvent } from "../api";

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
  mfa_enable_failed: "Code TOTP refusé à l'activation",
  tls_custom: "Certificat importé",
  tls_internal: "Retour au certificat interne",
  tls_export: "Certificat exporté",
  tls_key_export_request: "Export de clé demandé",
  tls_key_exported: "Clé privée exportée",
  https_port: "Port HTTPS changé",
};
const ALERT = new Set(["login_failed", "login_locked", "ip_blocked", "reauth_failed", "mfa_enable_failed", "tls_key_exported"]);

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

  if (sec.isPending) return <div className="card"><p>Chargement…</p></div>;
  if (sec.error) return <div className="card"><p className="err">{sec.error.message}</p></div>;
  const { policy: p, blocked_emails, blocked_ips, events, admins_without_mfa } = sec.data;

  const list = (items: Blocked[], kind: "email" | "ip") =>
    items.length === 0 ? <p className="note">Aucun.</p> : (
      <ul>
        {items.map((b) => (
          <li key={b.value} className="row">
            <code>{b.value}</code> encore {minutes(b.seconds)}
            <button className="btn ghost sm" disabled={unblock.isPending} onClick={() => unblock.mutate({ kind, value: b.value })}>
              Débloquer
            </button>
          </li>
        ))}
      </ul>
    );

  return (
    <div className="card stackv">
      <h2>Sécurité</h2>
      {admins_without_mfa.length > 0 && (
        <p className="err" role="alert">
          Administrateurs sans double authentification : {admins_without_mfa.join(", ")}. Chacun peut l'activer
          en cliquant sur son nom en haut à droite.
        </p>
      )}
      <details>
        <summary>Politique en vigueur</summary>
        <ul className="note">
          <li>
            Identifiant bloqué après {p.login_max_failures} échecs, d'abord {p.login_lock_minutes} min, puis le double à chaque
            nouvelle série (au plus {Math.round(p.login_lock_max_minutes / 60)} h). Les adresses inexistantes sont traitées de la même façon.
          </li>
          <li>Adresse IP bloquée {p.login_ip_lock_minutes} min après {p.login_ip_max_failures} échecs en {p.login_ip_window_minutes} min, tous comptes confondus.</li>
          <li>API limitée à {p.api_rate_per_minute} requêtes par minute et par adresse.</li>
          <li>
            Session fermée après {p.session_idle_minutes} min sans activité, {p.session_ttl_hours} h au plus,
            {" "}{p.max_sessions_per_user} sessions ouvertes au plus par compte.
          </li>
        </ul>
        <p className="note">Ces valeurs se règlent dans /etc/mind-mapper/api.env (variables MM_LOGIN_*, MM_SESSION_*, MM_API_RATE_PER_MINUTE).</p>
      </details>
      <h3>Identifiants bloqués</h3>
      {list(blocked_emails, "email")}
      <h3>Adresses IP bloquées</h3>
      {list(blocked_ips, "ip")}
      <h3>Derniers événements</h3>
      <div className="scroll">
        <table>
          <thead><tr><th>Date</th><th>Événement</th><th>Compte</th><th>Adresse</th><th>Détail</th></tr></thead>
          <tbody>
            {events.map((e, i) => (
              <tr key={`${e.at}-${i}`} className={ALERT.has(e.action) ? "err" : undefined}>
                <td>{new Date(e.at).toLocaleString("fr-FR")}</td>
                <td>{LABELS[e.action] ?? e.action}</td>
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
