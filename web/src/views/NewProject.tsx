import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { FormEvent } from "react";
import { api, KIND_LABEL, type Project, type ProjectKind } from "../api";

export function NewProject({ onCreated }: { onCreated: (p: Project) => void }) {
  const qc = useQueryClient();
  const create = useMutation({
    mutationFn: api.createProject,
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["projects"] }); onCreated(p); },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    create.mutate({
      code: String(f.get("code")),
      title: String(f.get("title")),
      kind: f.get("kind") as ProjectKind,
      with_template: f.get("template") === "on",
    });
  }
  return (
    <form className="card addform narrow" onSubmit={submit}>
      <strong>Nouvelle intervention</strong>
      <label>Type d'intervention
        <select name="kind" defaultValue={"societe" in KIND_LABEL ? "societe" : undefined}>
          {Object.entries(KIND_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </label>
      <label>Code<input name="code" required pattern="[A-Za-z0-9_\-]+" placeholder="FUSION-2027" /></label>
      <label>Intitulé<input name="title" required minLength={2} placeholder="Migration du SI après rachat de la société X" /></label>
      <label className="inline"><input name="template" type="checkbox" defaultChecked /> Partir de la carte type (phases et tâches courantes, modifiables ensuite)</label>
      <p className="note">Vous en serez le chef de projet. Vous ajouterez ensuite les membres.</p>
      {create.error && <p className="err" role="alert">{create.error.message}</p>}
      <button className="btn" disabled={create.isPending}>Créer</button>
    </form>
  );
}
