import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, ApiError, type NodeChanges, type PlanNode, type Status, STATUS_LABEL } from "../api";

function descendants(id: string, all: PlanNode[]): number {
  return all.filter((n) => n.parent_id === id).reduce((acc, k) => acc + 1 + descendants(k.id, all), 0);
}

export function NodePanel({ projectId, node, all, onSelect }: {
  projectId: string; node: PlanNode; all: PlanNode[]; onSelect: (id: string | null) => void;
}) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["nodes", projectId] });
  const people = useQuery({ queryKey: ["directory"], queryFn: api.directory });
  const [creating, setCreating] = useState(false);
  const onError = (e: Error) =>
    alertMsg(e instanceof ApiError && e.status === 409 ? e.message || "Ce nœud a été modifié par quelqu'un d'autre, la carte est rechargée."
      : e instanceof ApiError && e.status === 403 ? "Votre rôle ne permet pas cette action." : e.message);
  const patch = useMutation({
    mutationFn: (body: NodeChanges) => api.patchNode(projectId, node.id, { ...body, version: node.version }),
    onSuccess: refresh, onError: (e) => { onError(e); refresh(); },
  });
  const toggle = useMutation({
    mutationFn: ({ id, done }: { id: string; done: boolean }) => api.toggle(projectId, id, done),
    onSuccess: refresh, onError,
  });
  const add = useMutation({
    mutationFn: () => api.addNode(projectId, { parent_id: node.id, kind: "tache", title: "Nouvelle tâche" }),
    onSuccess: (n) => { refresh(); onSelect(n.id); }, onError,
  });
  const remove = useMutation({
    mutationFn: () => api.deleteNode(projectId, node.id),
    onSuccess: () => { onSelect(null); refresh(); }, onError,
  });
  const addPerson = useMutation({
    mutationFn: ({ id, lead }: { id: string; lead?: boolean }) => api.addAssignee(projectId, node.id, id, lead),
    onSuccess: refresh, onError,
  });
  const dropPerson = useMutation({
    mutationFn: (id: string) => api.removeAssignee(projectId, node.id, id),
    onSuccess: refresh, onError,
  });
  const person = useMutation({
    mutationFn: (body: { display_name: string; email: string | null }) => api.createPerson(projectId, body),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["directory"] });
      setCreating(false);
      addPerson.mutate({ id: p.id });
    },
    onError,
  });

  function confirmDelete() {
    const sub = descendants(node.id, all);
    const what = sub ? `« ${node.title} » et ses ${sub} sous-tâche${sub > 1 ? "s" : ""}` : `« ${node.title} »`;
    if (confirm(`Supprimer ${what} ? Cette action est définitive.`)) remove.mutate();
  }

  function createPerson(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const email = String(f.get("email") || "").trim();
    person.mutate({ display_name: String(f.get("name")).trim(), email: email || null });
  }

  const list = (people.data ?? []).filter((p) => p.display_name !== "Compte supprimé");
  const name = new Map(list.map((p) => [p.id, p.display_name]));
  const taken = new Set(node.assignees.map((a) => a.user_id));

  return (
    <aside className="card panel" aria-label="Détail du nœud">
      <label>Intitulé
        <input key={node.id + node.version} defaultValue={node.title}
          onBlur={(e) => e.target.value.trim() && e.target.value !== node.title && patch.mutate({ title: e.target.value.trim() })} />
      </label>
      <label>Statut
        <select value={node.status} onChange={(e) => patch.mutate({ status: e.target.value as Status })}>
          {Object.entries(STATUS_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </label>
      <div>
        <strong>Personnes affectées</strong>
        {node.assignees.length === 0 && <p className="note">Personne pour l'instant.</p>}
        <ul className="assignees">
          {node.assignees.map((a) => (
            <li key={a.user_id}>
              <button className={`star${a.is_lead ? " on" : ""}`} title={a.is_lead ? "Responsable de la tâche" : "Désigner comme responsable"}
                aria-pressed={a.is_lead} onClick={() => addPerson.mutate({ id: a.user_id, lead: !a.is_lead })}>★</button>
              <span>{name.get(a.user_id) ?? "?"}</span>
              <button className="linkish" onClick={() => dropPerson.mutate(a.user_id)}>Retirer</button>
            </li>
          ))}
        </ul>
        <select aria-label="Ajouter une personne" value="" onChange={(e) => {
          if (e.target.value === "__new") { setCreating(true); return; }
          if (e.target.value) addPerson.mutate({ id: e.target.value });
        }}>
          <option value="">+ Ajouter une personne…</option>
          {list.filter((p) => !taken.has(p.id)).map((p) => (
            <option key={p.id} value={p.id}>{p.display_name}{p.has_login ? "" : " (intervenant)"}</option>
          ))}
          <option value="__new">+ Nouvelle personne…</option>
        </select>
      </div>
      {creating && (
        <form className="subform" onSubmit={createPerson}>
          <strong>Nouvelle personne</strong>
          <label>Nom<input name="name" required minLength={2} autoFocus placeholder="Prénom Nom ou société" /></label>
          <label>E-mail (facultatif)<input name="email" type="email" /></label>
          <p className="note">Elle pourra être affectée aux tâches sans avoir accès à l'application. Un administrateur peut lui ouvrir un accès plus tard.</p>
          <div className="row">
            <button className="btn sm" disabled={person.isPending}>Créer et affecter</button>
            <button type="button" className="btn ghost sm" onClick={() => setCreating(false)}>Annuler</button>
          </div>
        </form>
      )}
      <label className="inline">
        <input type="checkbox" checked={node.is_key_point} onChange={(e) => patch.mutate({ is_key_point: e.target.checked })} />
        Point clé
      </label>
      <div>
        <strong>Check-list</strong>
        {node.checklist.length === 0 && <p className="note">Aucun élément.</p>}
        {node.checklist.map((c) => (
          <label key={c.id} className={`chk${c.is_done ? " done" : ""}`}>
            <input type="checkbox" checked={c.is_done} onChange={(e) => toggle.mutate({ id: c.id, done: e.target.checked })} />
            <span>{c.label}</span>
          </label>
        ))}
      </div>
      <button className="btn" onClick={() => add.mutate()}>Ajouter une sous-tâche</button>
      <button className="btn danger" onClick={confirmDelete} disabled={remove.isPending}>Supprimer</button>
    </aside>
  );
}

function alertMsg(msg: string) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("on");
  window.setTimeout(() => el.classList.remove("on"), 3000);
}
