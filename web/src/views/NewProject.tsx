import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { FormEvent } from "react";
import { api, type Project } from "../api";

export function NewProject({ onCreated }: { onCreated: (p: Project) => void }) {
  const qc = useQueryClient();
  const create = useMutation({
    mutationFn: api.createProject,
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["projects"] }); onCreated(p); },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    create.mutate({ code: String(f.get("code")), title: String(f.get("title")) });
  }
  return (
    <form className="card addform narrow" onSubmit={submit}>
      <strong>Nouvelle intervention</strong>
      <label>Code<input name="code" required pattern="[A-Za-z0-9_\-]+" placeholder="LYO-REIP" /></label>
      <label>Intitulé<input name="title" required minLength={2} placeholder="Re-IP du site de Lyon" /></label>
      <p className="note">Vous en serez le chef de projet. Vous ajouterez ensuite les membres.</p>
      {create.error && <p className="err" role="alert">{create.error.message}</p>}
      <button className="btn" disabled={create.isPending}>Créer</button>
    </form>
  );
}
