import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { type Account, api, ApiError } from "../api";

function fmt(d: string | null) {
  return d ? new Date(d).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "jamais";
}

export function Accounts({ meId }: { meId: string }) {
  const qc = useQueryClient();
  const { data = [], isPending, error } = useQuery({ queryKey: ["accounts"], queryFn: api.accounts });
  const [secret, setSecret] = useState<{ email: string; password: string } | null>(null);
  const [message, setMessage] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["accounts"] });
  const fail = (e: Error) =>
    setMessage(e instanceof ApiError ? (e.problems[0] ?? e.message) : "Action impossible.");

  const create = useMutation({
    mutationFn: api.createAccount,
    onSuccess: (r) => { setSecret({ email: r.user.email ?? "", password: r.temporary_password }); setMessage(""); refresh(); },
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
    const email = a.email ?? window.prompt(`Adresse e-mail de connexion pour ${a.display_name} :`)?.trim();
    if (email) grant.mutate({ id: a.id, email });
  }
  function confirmRemove(a: Account) {
    const msg = a.has_login
      ? `Supprimer le compte de ${a.display_name} ? Il ne pourra plus se connecter, sera retiré de ses interventions et ses tâches redeviendront non affectées.`
      : `Supprimer l'intervenant ${a.display_name} ? Ses tâches redeviendront non affectées.`;
    if (confirm(msg)) remove.mutate(a.id);
  }
  const unlock = useMutation({ mutationFn: api.unlock, onSuccess: refresh, onError: fail });
  const resetMfa = useMutation({ mutationFn: api.resetMfa, onSuccess: refresh, onError: fail });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    create.mutate({ email: String(f.get("email")), display_name: String(f.get("name")), is_admin: f.get("admin") === "on" });
    e.currentTarget.reset();
  }

  if (isPending) return <p>Chargement des comptes…</p>;
  if (error) return <p className="err">{error.message}</p>;
  const locked = (a: Account) => a.locked_until && new Date(a.locked_until) > new Date();

  return (
    <section className="stackv">
      {secret && (
        <div className="card secret" role="alert">
          <strong>Mot de passe provisoire de {secret.email}</strong>
          <code>{secret.password}</code>
          <p className="note">Il ne sera plus affiché. Transmettez-le par un canal sûr : la personne devra le changer à sa première connexion.</p>
          <div className="row">
            <button className="btn ghost" onClick={() => navigator.clipboard.writeText(secret.password).catch(() => undefined)}>Copier</button>
            <button className="btn" onClick={() => setSecret(null)}>C'est noté</button>
          </div>
        </div>
      )}
      {message && <p className="err" role="alert">{message}</p>}
      <div className="card scroll">
        <table>
          <thead><tr><th>Nom</th><th>Adresse</th><th>Rôle</th><th>État</th><th>Dernière connexion</th><th>Actions</th></tr></thead>
          <tbody>
            {data.map((a) => (
              <tr key={a.id}>
                <td>{a.display_name}{a.id === meId ? " (vous)" : ""}</td>
                <td className="mono">{a.email ?? "—"}</td>
                <td>{!a.has_login ? "Intervenant" : a.is_admin ? "Administrateur" : "Utilisateur"}</td>
                <td>
                  {!a.has_login ? <span className="note">Sans accès</span>
                    : !a.is_active ? <span className="err">Désactivé</span>
                    : locked(a) ? <span className="err">Verrouillé</span>
                    : a.must_change_password ? "Mot de passe provisoire" : <span className="ok">Actif</span>}
                  {a.mfa_enabled && <span className="note"> · TOTP</span>}
                </td>
                <td>{a.has_login ? fmt(a.last_login_at) : "—"}</td>
                <td className="row">
                  {!a.has_login && (
                    <button className="btn ghost sm" onClick={() => openAccess(a)}>Ouvrir un accès</button>
                  )}
                  {a.has_login && a.id !== meId && (
                    <>
                      <button className="btn ghost sm" onClick={() => update.mutate({ id: a.id, body: { is_active: !a.is_active } })}>
                        {a.is_active ? "Désactiver" : "Réactiver"}
                      </button>
                      <button className="btn ghost sm" onClick={() => update.mutate({ id: a.id, body: { is_admin: !a.is_admin } })}>
                        {a.is_admin ? "Retirer admin" : "Passer admin"}
                      </button>
                    </>
                  )}
                  {a.has_login && (
                    <button className="btn ghost sm" onClick={() => reset.mutate(a.id)}>Réinitialiser le mot de passe</button>
                  )}
                  {locked(a) && <button className="btn ghost sm" onClick={() => unlock.mutate(a.id)}>Déverrouiller</button>}
                  {a.mfa_enabled && a.id !== meId && (
                    <button className="btn ghost sm" title="Téléphone perdu : la personne pourra se reconnecter avec son seul mot de passe"
                      onClick={() => { if (confirm(`Retirer la double authentification de ${a.display_name} ?`)) resetMfa.mutate(a.id); }}>
                      Retirer le TOTP
                    </button>
                  )}
                  {a.id !== meId && (
                    <button className="btn danger sm" onClick={() => confirmRemove(a)}>Supprimer</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form className="card addform" onSubmit={submit}>
        <strong>Nouveau compte</strong>
        <label>Nom affiché<input name="name" required minLength={2} /></label>
        <label>Adresse e-mail<input name="email" type="email" required /></label>
        <label className="inline"><input name="admin" type="checkbox" /> Administrateur</label>
        <button className="btn" disabled={create.isPending}>Créer le compte</button>
      </form>
    </section>
  );
}
