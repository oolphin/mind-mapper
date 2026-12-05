import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Mapping } from "../api";

const IP_STATUS: Record<Mapping["status"], string> = {
  a_faire: "À faire", bascule: "Basculé", valide: "Validé", rollback: "Rollback",
};

export function Addressing({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const key = ["mappings", projectId];
  const { data = [], isPending, error } = useQuery({ queryKey: key, queryFn: () => api.mappings(projectId) });
  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: Mapping["status"] }) => api.setIpStatus(projectId, id, status),
    onSuccess: (rows) => qc.setQueryData(key, rows),
  });

  if (isPending) return <p>Chargement du plan…</p>;
  if (error) return <p className="err">Impossible de charger le plan : {error.message}</p>;
  const bad = data.filter((m) => m.issues.length).length;

  return (
    <section>
      <div className="kpis">
        <div className="kpi"><b>{data.length}</b><span>équipements</span></div>
        <div className="kpi"><b>{data.filter((m) => m.status === "valide").length}</b><span>validés</span></div>
        <div className={`kpi${bad ? " hot" : ""}`}><b>{bad}</b><span>en anomalie</span></div>
      </div>
      <div className="card scroll">
        <table>
          <thead><tr><th>Équipement</th><th>Plan</th><th>Ancienne IP</th><th>Nouvelle IP</th><th>Contrôle</th><th>Statut</th></tr></thead>
          <tbody>
            {data.map((m) => (
              <tr key={m.id}>
                <td className="mono">{m.hostname}</td><td>{m.subnet}</td>
                <td className="mono">{m.old_ip}</td><td className="mono">{m.new_ip}</td>
                <td>{m.issues.length ? <span className="err">{m.issues.join(" ; ")}</span> : <span className="ok">Conforme</span>}</td>
                <td>
                  <select aria-label={`Statut de ${m.hostname}`} value={m.status}
                    onChange={(e) => setStatus.mutate({ id: m.id, status: e.target.value as Mapping["status"] })}>
                    {Object.entries(IP_STATUS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </td>
              </tr>
            ))}
            {data.length === 0 && <tr><td colSpan={6}>Aucun équipement dans le plan pour l'instant.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}
