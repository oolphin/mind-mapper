import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { FormEvent } from "react";
import { api, KIND_LABEL, type Project, type ProjectKind } from "../api";
import { t } from "../i18n";

export function NewProject({ onCreated }: { onCreated: (p: Project) => void }) {
  const qc = useQueryClient();
  const create = useMutation({
    mutationFn: api.createProject,
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["projects"] }); onCreated(p); },
  });
  // Équipes dont je fais partie : l'intervention peut leur appartenir dès sa création.
  const teams = useQuery({ queryKey: ["teams"], queryFn: api.teams, staleTime: 60_000 });
  const mine = (teams.data ?? []).filter((x) => x.my_role);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    create.mutate({
      code: String(f.get("code")),
      title: String(f.get("title")),
      kind: f.get("kind") as ProjectKind,
      with_template: f.get("template") === "on",
      team_id: String(f.get("team") || "") || null,
    });
  }
  return (
    <form className="card addform narrow" onSubmit={submit}>
      <strong>{t("Nouveau projet ou intervention")}</strong>
      <label>{t("Type d'intervention")}
        <select name="kind" defaultValue={"societe" in KIND_LABEL ? "societe" : undefined}>
          {Object.entries(KIND_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </label>
      <label>{t("Code")}<input name="code" required pattern="[A-Za-z0-9_\-]+" placeholder="FUSION-2027" /></label>
      <label>{t("Intitulé")}<input name="title" required minLength={2} placeholder={t("Migration du SI après rachat de la société X")} /></label>
      {mine.length > 0 && (
        <label>{t("Équipe (facultatif)")}
          <select name="team" defaultValue="">
            <option value="">{t("Aucune : seulement les membres que j'ajoute")}</option>
            {mine.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </label>
      )}
      <label className="inline"><input name="template" type="checkbox" defaultChecked /> {t("Partir de la carte type (phases et tâches courantes, modifiables ensuite)")}</label>
      <p className="note">{t("Vous en serez le chef de projet. Avec une équipe, ses membres y ont accès tout de suite et ses managers la pilotent avec vous.")}</p>
      {create.error && <p className="err" role="alert">{create.error.message}</p>}
      <button className="btn" disabled={create.isPending}>{t("Créer")}</button>
    </form>
  );
}
