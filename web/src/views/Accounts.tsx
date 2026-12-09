import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { type Account, api, ApiError, RADIUS, SSO } from "../api";
import { fmtDateTime, t } from "../i18n";

function fmt(d: string | null) {
  return d ? fmtDateTime(d, { dateStyle: "short", timeStyle: "short" }) : t("jamais");
}

export function Accounts({ meId }: { meId: string }) {
  const qc = useQueryClient();
  const { data = [], isPending, error } = useQuery({ queryKey: ["accounts"], queryFn: api.accounts });
  const [secret, setSecret] = useState<{ email: string; password: string } | null>(null);
  const [message, setMessage] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["accounts"] });
  const fail = (e: Error) =>
    setMessage(e instanceof ApiError ? (e.problems[0] ?? e.message) : t("Action impossible."));

  const create = useMutation({
    mutationFn: api.createAccount,
    onSuccess: (r) => {
      // Compte du domaine : pas de mot de passe provisoire à transmettre
      if (r.temporary_password) setSecret({ email: r.user.email ?? "", password: r.temporary_password });
      setMessage("");
      refresh();
    },
    onError: fail,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Parameters<typeof api.updateAccount>[1] }) => api.updateAccount(id, body),
    onSuccess: refresh, onError: fail,
  });
  const reset = useMutation({
    mutationFn: api.resetPassword,
    onSuccess: (r) => { setSecret({ email: r.user.email ?? "", password: r.temporary_password }); refresh(); },
    onError: fail,
  });
  const grant = useMutation({
    mutationFn: ({ id, email }: { id: string; email: string | null }) => api.grantAccess(id, email),
    onSuccess: (r) => { setSecret({ email: r.user.email ?? "", password: r.temporary_password }); setMessage(""); refresh(); },
    onError: fail,
  });
  const remove = useMutation({ mutationFn: api.deleteAccount, onSuccess: () => { setMessage(""); refresh(); }, onError: fail });

  function openAccess(a: Account) {
    const email = a.email ?? window.prompt(t("Adresse e-mail de connexion pour {name} :", { name: a.display_name }))?.trim();
    if (email) grant.mutate({ id: a.id, email });
  }
  function confirmRemove(a: Account) {
    const msg = a.has_login
      ? t("Supprimer le compte de {name} ? Il ne pourra plus se connecter, sera retiré de ses interventions et ses tâches redeviendront non affectées.", { name: a.display_name })
      : t("Supprimer l'intervenant {name} ? Ses tâches redeviendront non affectées.", { name: a.display_name });
    if (confirm(msg)) remove.mutate(a.id);
  }
  const unlock = useMutation({ mutationFn: api.unlock, onSuccess: refresh, onError: fail });
  const resetMfa = useMutation({ mutationFn: api.resetMfa, onSuccess: refresh, onError: fail });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    create.mutate({
      email: String(f.get("email")), display_name: String(f.get("name")), is_admin: f.get("admin") === "on",
      auth_source: f.get("radius") === "on" ? "radius" : f.get("sso") === "on" ? "sso" : "local",
    });
    e.currentTarget.reset();
  }

  if (isPending) return <p>{t("Chargement des comptes…")}</p>;
  if (error) return <p className="err">{error.message}</p>;
  const locked = (a: Account) => a.locked_until && new Date(a.locked_until) > new Date();

  return (
    <section className="stackv">
      {secret && (
        <div className="card secret" role="alert">
          <strong>{t("Mot de passe provisoire de {email}", { email: secret.email })}</strong>
          <code>{secret.password}</code>
          <p className="note">{t("Il ne sera plus affiché. Transmettez-le par un canal sûr : la personne devra le changer à sa première connexion.")}</p>
          <div className="row">
            <button className="btn ghost" onClick={() => navigator.clipboard.writeText(secret.password).catch(() => undefined)}>{t("Copier")}</button>
            <button className="btn" onClick={() => setSecret(null)}>{t("C'est noté")}</button>
          </div>
        </div>
      )}
      {message && <p className="err" role="alert">{message}</p>}
      <div className="card scroll">
        <table>
          <thead><tr><th>{t("Nom")}</th><th>{t("Adresse")}</th><th>{t("Rôle")}</th><th>{t("État")}</th><th>{t("Dernière connexion")}</th><th>{t("Actions")}</th></tr></thead>
          <tbody>
            {data.map((a) => (
              <tr key={a.id}>
                <td>{a.display_name}{a.id === meId ? t(" (vous)") : ""}</td>
                <td className="mono">{a.email ?? "—"}</td>
                <td>{!a.has_login ? t("Intervenant") : a.is_admin ? t("Administrateur") : t("Utilisateur")}</td>
                <td>
                  {!a.has_login ? <span className="note">{t("Sans accès")}</span>
                    : !a.is_active ? <span className="err">{t("Désactivé")}</span>
                    : locked(a) ? <span className="err">{t("Verrouillé")}</span>
                    : a.must_change_password && a.auth_source === "local" ? t("Mot de passe provisoire") : <span className="ok">{t("Actif")}</span>}
                  {a.mfa_enabled && <span className="note"> {t("· TOTP")}</span>}
                  {a.auth_source === "radius" && <> <span className="tag" title={t("Connexion par le serveur RADIUS du domaine")}>{t("Domaine")}</span></>}
                  {a.auth_source === "sso" && <> <span className="tag" title={t("Connexion par le fournisseur d'identité (OIDC ou SAML)")}>SSO</span></>}
                </td>
                <td>{a.has_login ? fmt(a.last_login_at) : "—"}</td>
                <td className="row">
                  {!a.has_login && (
                    <button className="btn ghost sm" onClick={() => openAccess(a)}>{t("Ouvrir un accès")}</button>
                  )}
                  {a.has_login && a.id !== meId && (
                    <>
                      <button className="btn ghost sm" onClick={() => update.mutate({ id: a.id, body: { is_active: !a.is_active } })}>
                        {a.is_active ? t("Désactiver") : t("Réactiver")}
                      </button>
                      <button className="btn ghost sm" onClick={() => update.mutate({ id: a.id, body: { is_admin: !a.is_admin } })}>
                        {a.is_admin ? t("Retirer admin") : t("Passer admin")}
                      </button>
                    </>
                  )}
                  {a.has_login && a.auth_source !== "radius" && a.auth_source !== "sso" && (
                    <button className="btn ghost sm" onClick={() => reset.mutate(a.id)}>{t("Réinitialiser le mot de passe")}</button>
                  )}
                  {locked(a) && <button className="btn ghost sm" onClick={() => unlock.mutate(a.id)}>{t("Déverrouiller")}</button>}
                  {a.mfa_enabled && a.id !== meId && (
                    <button className="btn ghost sm" title={t("Téléphone perdu : la personne pourra se reconnecter avec son seul mot de passe")}
                      onClick={() => { if (confirm(t("Retirer la double authentification de {name} ?", { name: a.display_name }))) resetMfa.mutate(a.id); }}>
                      {t("Retirer le TOTP")}
                    </button>
                  )}
                  {a.id !== meId && (
                    <button className="btn danger sm" onClick={() => confirmRemove(a)}>{t("Supprimer")}</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form className="card addform" onSubmit={submit}>
        <strong>{t("Nouveau compte")}</strong>
        <label>{t("Nom affiché")}<input name="name" required minLength={2} /></label>
        <label>{t("Adresse e-mail")}<input name="email" type="email" required /></label>
        <label className="inline"><input name="admin" type="checkbox" /> {t("Administrateur")}</label>
        {RADIUS.domains && (
          <label className="inline" title={t("Pas de mot de passe local : la personne se connecte avec son compte du domaine, vérifié par RADIUS")}>
            <input name="radius" type="checkbox" /> {t("Compte du domaine (RADIUS)")}
          </label>
        )}
        {SSO.providers.length > 0 && (
          <label className="inline" title={t("Pas de mot de passe local : la personne se connecte par le fournisseur d'identité (SSO)")}>
            <input name="sso" type="checkbox" /> {t("Compte SSO")}
          </label>
        )}
        <button className="btn" disabled={create.isPending}>{t("Créer le compte")}</button>
      </form>
    </section>
  );
}
