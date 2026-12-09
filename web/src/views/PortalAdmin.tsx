// Portail client d'une intervention, côté équipe : accès invités (lien + mot de passe facultatif)
// et documents publiés. Le client voit l'avancement, les jalons, la recette et ces documents.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { ApiError, downloadFile, type Project } from "../api";
import { fmtDate, fmtDateTime, fmtNumber, t } from "../i18n";
import { type PortalAccess, portalTeam } from "../portal";

const message = (e: Error) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message);
const size = (n: number) => (n > 1024 * 1024 ? `${fmtNumber(n / 1024 / 1024, { maximumFractionDigits: 1 })} Mo` : `${fmtNumber(Math.ceil(n / 1024))} ko`);

export function PortalAdmin({ project }: { project: Project }) {
  const qc = useQueryClient();
  const key = ["portal", project.id];
  const q = useQuery({ queryKey: key, queryFn: () => portalTeam.get(project.id), retry: false });
  const [link, setLink] = useState<{ name: string; url: string } | null>(null);
  const [error, setError] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: key });
  const fail = (e: Error) => setError(message(e));

  const create = useMutation({
    mutationFn: (body: Parameters<typeof portalTeam.create>[1]) => portalTeam.create(project.id, body),
    onSuccess: (a) => { setLink({ name: a.name, url: a.link }); setError(""); void refresh(); },
    onError: fail,
  });
  const relink = useMutation({
    mutationFn: (a: PortalAccess) => portalTeam.newLink(project.id, a.id),
    onSuccess: (a) => { setLink({ name: a.name, url: a.link }); void refresh(); },
    onError: fail,
  });
  const revoke = useMutation({ mutationFn: (a: PortalAccess) => portalTeam.revoke(project.id, a.id), onSuccess: refresh, onError: fail });
  const toggle = useMutation({
    mutationFn: ({ a, body }: { a: PortalAccess; body: { can_sign?: boolean; show_phases?: boolean; days?: number } }) =>
      portalTeam.patch(project.id, a.id, body),
    onSuccess: refresh, onError: fail,
  });
  const upload = useMutation({
    mutationFn: (f: File) => portalTeam.upload(project.id, f),
    onSuccess: () => { setError(""); if (file.current) file.current.value = ""; void refresh(); },
    onError: fail,
  });
  const publish = useMutation({
    mutationFn: ({ id, published }: { id: string; published: boolean }) => portalTeam.patchDocument(project.id, id, { published }),
    onSuccess: refresh, onError: fail,
  });
  const remove = useMutation({ mutationFn: (id: string) => portalTeam.deleteDocument(project.id, id), onSuccess: refresh, onError: fail });

  if (q.isError) return null; // pas le droit de gérer le portail : la section ne s'affiche pas
  if (!q.data) return <section className="card"><p>{t("Chargement…")}</p></section>;
  const data = q.data;

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const password = String(f.get("password") ?? "");
    create.mutate({
      name: String(f.get("name") ?? "").trim(),
      email: String(f.get("email") ?? "").trim() || null,
      company: String(f.get("company") ?? "").trim() || null,
      can_sign: f.get("can_sign") === "on",
      show_phases: f.get("show_phases") === "on",
      days: Number(f.get("days") || 30),
      password: password || null,
    });
    e.currentTarget.reset();
  }

  return (
    <section className="card stackv portal-admin">
      <h2>{t("Portail client")}</h2>
      <p className="note">{t("Le client suit l'intervention en lecture seule : avancement, phases, jalons, recette et documents publiés. Il ne voit ni les personnes, ni les check-lists, ni l'adressage, ni le journal.")}</p>
      {error && <p className="err" role="alert">{error}</p>}
      {link && (
        <div className="card secret" role="alert">
          <strong>{t("Lien pour {name}", { name: link.name })}</strong>
          <p className="note small">{t("Copiez-le maintenant : il ne sera plus affiché. Envoyez le mot de passe, s'il y en a un, par un autre canal (téléphone, SMS).")}</p>
          <code className="wrap">{link.url}</code>
          <div className="row">
            <button type="button" className="btn sm" onClick={() => void navigator.clipboard?.writeText(link.url)}>{t("Copier le lien")}</button>
            <button type="button" className="btn ghost sm" onClick={() => setLink(null)}>{t("Fermer")}</button>
          </div>
        </div>
      )}

      <h3>{t("Accès invités")}</h3>
      {data.accesses.length === 0 && <p className="note">{t("Aucun accès pour l'instant.")}</p>}
      {data.accesses.length > 0 && (
        <div className="tablewrap">
          <table>
            <thead><tr><th>{t("Client")}</th><th>{t("Droits")}</th><th>{t("Expire")}</th><th>{t("Dernière visite")}</th><th /></tr></thead>
            <tbody>
              {data.accesses.map((a) => (
                <tr key={a.id} className={a.active ? undefined : "muted"}>
                  <td>
                    <strong>{a.name}</strong>{a.company && <> · {a.company}</>}
                    {a.email && <div className="note small">{a.email}</div>}
                    {a.has_password && <span className="tag">{t("Mot de passe")}</span>}
                    {a.revoked_at && <span className="tag err">{t("Révoqué")}</span>}
                    {!a.revoked_at && !a.active && <span className="tag">{t("Expiré")}</span>}
                  </td>
                  <td>
                    <label className="inline"><input type="checkbox" checked={a.can_sign} disabled={!a.active}
                      onChange={(e) => toggle.mutate({ a, body: { can_sign: e.target.checked } })} /> {t("Signe la recette")}</label>
                    <label className="inline"><input type="checkbox" checked={a.show_phases} disabled={!a.active}
                      onChange={(e) => toggle.mutate({ a, body: { show_phases: e.target.checked } })} /> {t("Voit les phases")}</label>
                  </td>
                  <td>{fmtDate(a.expires_at)}</td>
                  <td>{a.last_seen_at ? fmtDateTime(a.last_seen_at) : "—"}</td>
                  <td className="row">
                    <button type="button" className="btn ghost sm" onClick={() => relink.mutate(a)}
                      title={t("L'ancien lien cesse aussitôt de fonctionner")}>{a.active ? t("Nouveau lien") : t("Rouvrir")}</button>
                    {a.active && <button type="button" className="btn ghost sm" onClick={() => toggle.mutate({ a, body: { days: 30 } })}>{t("Prolonger de 30 jours")}</button>}
                    {a.active && (
                      <button type="button" className="btn danger sm" onClick={() => {
                        if (confirm(t("Retirer l'accès de {name} ? Sa session est fermée aussitôt.", { name: a.name }))) revoke.mutate(a);
                      }}>{t("Révoquer")}</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form className="addform" onSubmit={submit}>
        <strong>{t("Nouvel accès")}</strong>
        <label>{t("Nom")}<input name="name" required maxLength={120} placeholder={t("Claire Martin")} /></label>
        <label>{t("Société")}<input name="company" maxLength={120} /></label>
        <label>{t("Adresse e-mail (facultatif)")}<input name="email" type="email" maxLength={254} /></label>
        <label>{t("Valable (jours)")}<input name="days" type="number" min={1} max={365} defaultValue={30} /></label>
        <label>{t("Mot de passe (facultatif, 12 caractères au moins)")}<input name="password" type="password" minLength={12} maxLength={128} autoComplete="new-password" /></label>
        <label className="inline"><input name="show_phases" type="checkbox" defaultChecked /> {t("Voit les phases")}</label>
        <label className="inline"><input name="can_sign" type="checkbox" /> {t("Peut signer la recette")}</label>
        <button className="btn" disabled={create.isPending}>{t("Créer le lien")}</button>
      </form>

      <h3>{t("Documents publiés")}</h3>
      <p className="note small">{t("DAT, plans réseau, procédures, rapport… PDF, Office, OpenDocument, image, texte ou zip, 20 Mo au plus. Le procès-verbal de recette est toujours disponible sur le portail.")}</p>
      {data.documents.length > 0 && (
        <ul className="portal-docs">
          {data.documents.map((d) => (
            <li key={d.id} className="row">
              <button type="button" className="btn ghost sm" onClick={() => void downloadFile(`/projects/${project.id}/portal/documents/${d.id}/file`, d.filename)}>{d.title}</button>
              <span className="note small">{d.filename} · {size(d.size)}</span>
              <span className="grow" />
              <label className="inline"><input type="checkbox" checked={d.published} onChange={(e) => publish.mutate({ id: d.id, published: e.target.checked })} /> {t("Publié")}</label>
              <button type="button" className="btn danger sm" onClick={() => { if (confirm(t("Supprimer « {title} » ?", { title: d.title }))) remove.mutate(d.id); }}>{t("Supprimer")}</button>
            </li>
          ))}
        </ul>
      )}
      <div className="row">
        <input ref={file} type="file" aria-label={t("Document à publier")}
          accept=".pdf,.docx,.xlsx,.pptx,.odt,.ods,.vsdx,.png,.jpg,.jpeg,.svg,.txt,.csv,.zip"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); }} />
        {upload.isPending && <span className="note">{t("Envoi…")}</span>}
      </div>
    </section>
  );
}
