import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, type PlanNode, type Status, STATUS_LABEL } from "../api";

export function NodePanel({ projectId, node, onSelect }: {
  projectId: string; node: PlanNode; onSelect: (id: string) => void;
}) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["nodes", projectId] });
  const onError = (e: Error) =>
    alertMsg(e instanceof ApiError && e.status === 409 ? "Ce nœud a été modifié par quelqu'un d'autre, la carte est rechargée."
      : e instanceof ApiError && e.status === 403 ? "Votre rôle ne permet pas cette action." : e.message);
  const patch = useMutation({
    mutationFn: (body: Partial<PlanNode>) => api.patchNode(projectId, node.id, { ...body, version: node.version }),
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
