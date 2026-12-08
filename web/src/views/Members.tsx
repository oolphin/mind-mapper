import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, ApiError, type Project, type ProjectRole, ROLE_LABEL, TRASH } from "../api";
import { t } from "../i18n";
import { teamColor } from "../teamsView";

export function Members({ project, onDeleted }: { project: Project; onDeleted: () => void }) {
  const projectId = project.id;
  const qc = useQueryClient();
  const key = ["members", projectId];
  const members = useQuery({ queryKey: key, queryFn: () => api.members(projectId) });
  const people = useQuery({ queryKey: ["directory"], queryFn: api.directory });
  const [message, setMessage] = useState("");
  const onError = (e: Error) =>
    setMessage(e instanceof ApiError && e.status === 403 ? t("Seul un chef de projet peut gérer les membres.") : e.message);
  const set = useMutation({
    mutationFn: ({ id, role }: { id: string; role: ProjectRole }) => api.setMember(projectId, id, role),
    onSuccess: (rows) => { qc.setQueryData(key, rows); setMessage(""); }, onError,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.removeMember(projectId, id),
    onSuccess: (rows) => qc.setQueryData(key, rows), onError,
  });

  const drop = useMutation({
    mutationFn: (code: string) => api.deleteProject(projectId, code),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["projects"] }); onDeleted(); },
    onError: (e: Error) =>
      setMessage(e instanceof ApiError && e.status === 403 ? t("Seul un chef de projet peut supprimer l'intervention.")
        : e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message),
  });
  function confirmDrop() {
    const code = window.prompt(
      t("Mettre « {title} » à la corbeille avec sa carte, ses membres, son adressage et ses livrables ? Elle reste restaurable {days} jours.\n\nSaisissez le code {code} pour confirmer :", { title: project.title, code: project.code, days: TRASH.days }),
    );
    if (code !== null) drop.mutate(code.trim());
  }

  if (members.isPending) return <p>{t("Chargement des membres…")}</p>;
  if (members.error) return <p className="err">{members.error.message}</p>;
  const inside = new Set(members.data.map((m) => m.user_id));
  const candidates = (people.data ?? []).filter((p) => p.has_login && !inside.has(p.id));

  function add(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const id = String(f.get("user"));
    if (id) set.mutate({ id, role: f.get("role") as ProjectRole });
  }

  return (
    <section className="stackv">
      <p className="note">{t("Seuls les membres et les administrateurs voient cette intervention. Les autres comptes n'y ont pas accès.")}</p>
      {message && <p className="err" role="alert">{message}</p>}
      <div className="card scroll">
        <table>
          <thead><tr><th>{t("Membre")}</th><th>{t("Adresse")}</th><th>{t("Rôle")}</th><th></th></tr></thead>
          <tbody>
            {members.data.map((m) => (
              <tr key={m.user_id}>
                <td>{m.display_name}</td><td className="mono">{m.email ?? "—"}</td>
                <td>
                  <select aria-label={t("Rôle de {name}", { name: m.display_name })} value={m.role}
                    onChange={(e) => set.mutate({ id: m.user_id, role: e.target.value as ProjectRole })}>
                    {Object.entries(ROLE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </td>
                <td><button className="btn ghost sm" onClick={() => remove.mutate(m.user_id)}>{t("Retirer")}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form className="card addform" onSubmit={add}>
        <strong>{t("Ajouter un membre")}</strong>
        <label>{t("Compte")}
          <select name="user" defaultValue="">
            <option value="" disabled>{t("Choisir…")}</option>
            {candidates.map((p) => <option key={p.id} value={p.id}>{p.display_name} · {p.email}</option>)}
          </select>
        </label>
        <label>{t("Rôle")}
          <select name="role" defaultValue="technicien">
            {Object.entries(ROLE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
        <button className="btn" disabled={!candidates.length}>{t("Ajouter")}</button>
      </form>
      <ProjectTeams projectId={projectId} />
      <div className="card stackv danger-zone">
        <strong>{t("Supprimer l'intervention")}</strong>
        <p className="note">{t("Pour une intervention créée par erreur. Elle part dans la corbeille avec tout son contenu : l'administrateur ou un chef de projet peut la restaurer pendant {days} jours. La suppression reste tracée dans le journal d'audit.", { days: TRASH.days })}</p>
        <div className="row"><button className="btn danger" onClick={confirmDrop} disabled={drop.isPending}>{t("Supprimer l'intervention")}</button></div>
      </div>
    </section>
  );
}

/**
 * Équipes de l'intervention. Leurs membres y ont accès avec le rôle choisi ; les managers d'une
 * équipe propriétaire la pilotent. Un rôle donné plus haut, dans la liste des membres, reste valable
 * s'il est plus élevé.
 */
function ProjectTeams({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const key = ["project-teams", projectId];
  const links = useQuery({ queryKey: key, queryFn: () => api.projectTeams(projectId) });
  const teams = useQuery({ queryKey: ["teams"], queryFn: api.teams });
  const [message, setMessage] = useState("");
  const done = (rows: Awaited<ReturnType<typeof api.projectTeams>>) => {
    qc.setQueryData(key, rows);
    void qc.invalidateQueries({ queryKey: ["teams"] });
    void qc.invalidateQueries({ queryKey: ["projects"] });
    setMessage("");
  };
  const onError = (e: Error) =>
    setMessage(e instanceof ApiError && e.status === 403 ? t("Seul un chef de projet peut rattacher une équipe.") : e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message);
  const link = useMutation({ mutationFn: (b: { team_id: string; owner: boolean; role: ProjectRole }) => api.linkTeam(projectId, b), onSuccess: done, onError });
  const unlink = useMutation({ mutationFn: (id: string) => api.unlinkTeam(projectId, id), onSuccess: done, onError });
  const rows = links.data ?? [];
  const linked = new Set(rows.map((r) => r.team_id));
  const free = (teams.data ?? []).filter((x) => !linked.has(x.id));

  function add(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const id = String(f.get("team") || "");
    if (id) link.mutate({ team_id: id, owner: f.get("owner") === "on", role: f.get("role") as ProjectRole });
  }

  return (
    <div className="card stackv">
      <strong>{t("Équipes de l'intervention")}</strong>
      <p className="note small">{t("Les membres d'une équipe rattachée ont accès à l'intervention avec le rôle choisi. Les managers d'une équipe propriétaire la pilotent comme chefs de projet. Plusieurs équipes peuvent travailler sur la même intervention.")}</p>
      {message && <p className="err" role="alert">{message}</p>}
      {rows.length === 0 && <p className="wempty">{t("Aucune équipe rattachée.")}</p>}
      {rows.length > 0 && (
        <div className="scroll">
          <table>
            <thead><tr><th>{t("Équipe")}</th><th>{t("Place")}</th><th>{t("Rôle des membres")}</th><th></th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.team_id}>
                  <td><span className="teamdot" style={{ background: teamColor(r.name, r.color) }} aria-hidden="true" /> {r.name} <span className="note small">· {t("{n} membre(s)", { n: r.members })}</span></td>
                  <td>
                    <select aria-label={t("Place de l'équipe {name}", { name: r.name })} value={r.owner ? "1" : "0"}
                      onChange={(e) => link.mutate({ team_id: r.team_id, owner: e.target.value === "1", role: r.role })}>
                      <option value="1">{t("Propriétaire")}</option>
                      <option value="0">{t("Associée")}</option>
                    </select>
                  </td>
                  <td>
                    <select aria-label={t("Rôle des membres de {name}", { name: r.name })} value={r.role}
                      onChange={(e) => link.mutate({ team_id: r.team_id, owner: r.owner, role: e.target.value as ProjectRole })}>
                      {Object.entries(ROLE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                    </select>
                  </td>
                  <td><button className="btn ghost sm" onClick={() => unlink.mutate(r.team_id)}>{t("Retirer")}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form className="addform" onSubmit={add}>
        <label>{t("Équipe")}
          <select name="team" defaultValue="">
            <option value="" disabled>{free.length ? t("Choisir…") : t("Aucune autre équipe")}</option>
            {free.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </label>
        <label>{t("Rôle des membres")}
          <select name="role" defaultValue="technicien">
            {Object.entries(ROLE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
        <label className="inline"><input name="owner" type="checkbox" /> {t("Équipe propriétaire")}</label>
        <button className="btn" disabled={!free.length || link.isPending}>{t("Rattacher")}</button>
      </form>
    </div>
  );
}
