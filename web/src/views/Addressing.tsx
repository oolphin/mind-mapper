import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type FormEvent, useEffect, useMemo, useState } from "react";
import { api, ApiError, type Mapping, type MappingInput, type Plan, type PlanInput } from "../api";

const IP_STATUS: Record<Mapping["status"], string> = {
  a_faire: "À faire", bascule: "Basculé", valide: "Validé", rollback: "Rollback",
};
const ASSET_KIND: Record<string, string> = {
  switch: "Switch", routeur: "Routeur", firewall: "Firewall", borne_wifi: "Borne wifi", serveur: "Serveur",
  poste: "Poste", imprimante: "Imprimante", autre: "Autre",
};
const CSV_MODEL =
  "equipement;type;plan;ancienne_ip;nouvelle_ip\n" +
  "SW-CORE-01;switch;Réseau admin;192.168.1.2;10.20.1.2\n" +
  "SRV-AD-01;serveur;Serveurs;192.168.10.10;10.20.10.10\n" +
  "CAM-HALL;autre;VLAN 30 Caméras;;10.20.30.21\n";

const messages = (e: Error) => (e instanceof ApiError && e.problems.length ? e.problems : [e.message]);

function Problems({ list }: { list: string[] }) {
  if (!list.length) return null;
  return <div className="err" role="alert"><ul>{list.map((p) => <li key={p}>{p}</li>)}</ul></div>;
}

const emptyPlan: PlanInput = { label: "", old_cidr: null, new_cidr: "", old_vlan: null, new_vlan: null, new_gateway: null };

function PlanForm({ initial, onSubmit, onCancel, busy }: {
  initial: PlanInput; onSubmit: (p: PlanInput) => void; onCancel: () => void; busy: boolean;
}) {
  const [p, setP] = useState(initial);
  const num = (v: string) => (v.trim() ? Number(v) : null);
  const txt = (v: string) => v.trim() || null;
  function submit(e: FormEvent) { e.preventDefault(); onSubmit(p); }
  return (
    <form className="subform grid2" onSubmit={submit}>
      <label className="span2">Nom du plan<input required maxLength={120} value={p.label} placeholder="Serveurs, VLAN 30 Caméras…"
        onChange={(e) => setP({ ...p, label: e.target.value })} /></label>
      <label>Ancien réseau (facultatif)<input value={p.old_cidr ?? ""} placeholder="192.168.10.0/24"
        onChange={(e) => setP({ ...p, old_cidr: txt(e.target.value) })} /></label>
      <label>Nouveau réseau<input required value={p.new_cidr} placeholder="10.20.10.0/24"
        onChange={(e) => setP({ ...p, new_cidr: e.target.value.trim() })} /></label>
      <label>Ancien VLAN<input type="number" min={1} max={4094} value={p.old_vlan ?? ""}
        onChange={(e) => setP({ ...p, old_vlan: num(e.target.value) })} /></label>
      <label>Nouveau VLAN<input type="number" min={1} max={4094} value={p.new_vlan ?? ""}
        onChange={(e) => setP({ ...p, new_vlan: num(e.target.value) })} /></label>
      <label>Passerelle<input value={p.new_gateway ?? ""} placeholder="10.20.10.1"
        onChange={(e) => setP({ ...p, new_gateway: txt(e.target.value) })} /></label>
      <div className="row span2">
        <button className="btn sm" disabled={busy}>Enregistrer</button>
        <button type="button" className="btn ghost sm" onClick={onCancel}>Annuler</button>
      </div>
    </form>
  );
}

function MappingForm({ plans, initial, onSubmit, onCancel, busy }: {
  plans: Plan[]; initial: MappingInput; onSubmit: (m: MappingInput) => void; onCancel: () => void; busy: boolean;
}) {
  const [m, setM] = useState(initial);
  function submit(e: FormEvent) { e.preventDefault(); onSubmit(m); }
  return (
    <form className="subform grid2" onSubmit={submit}>
      <label>Équipement<input required maxLength={120} value={m.hostname} placeholder="SRV-AD-01"
        onChange={(e) => setM({ ...m, hostname: e.target.value })} /></label>
      <label>Type
        <select value={m.kind} onChange={(e) => setM({ ...m, kind: e.target.value })}>
          {Object.entries(ASSET_KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </label>
      <label className="span2">Plan
        <select required value={m.subnet_plan_id} onChange={(e) => setM({ ...m, subnet_plan_id: e.target.value })}>
          {plans.map((p) => <option key={p.id} value={p.id}>{p.label} ({p.new_cidr})</option>)}
        </select>
      </label>
      <label>Ancienne IP (vide si nouvel équipement)<input value={m.old_ip} placeholder="192.168.10.10"
        onChange={(e) => setM({ ...m, old_ip: e.target.value.trim() })} /></label>
      <label>Nouvelle IP<input required value={m.new_ip} placeholder="10.20.10.10"
        onChange={(e) => setM({ ...m, new_ip: e.target.value.trim() })} /></label>
      <div className="row span2">
        <button className="btn sm" disabled={busy}>Enregistrer</button>
        <button type="button" className="btn ghost sm" onClick={onCancel}>Annuler</button>
      </div>
    </form>
  );
}

function CsvImport({ projectId, onDone }: { projectId: string; onDone: (rows: Mapping[]) => void }) {
  const [text, setText] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const run = useMutation({
    mutationFn: () => api.importCsv(projectId, text),
    onSuccess: (rows) => { setText(""); setProblems([]); onDone(rows); },
    onError: (e: Error) => setProblems(messages(e)),
  });
  async function read(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (f) setText(await f.text());
  }
  const model = useMemo(() => URL.createObjectURL(new Blob(["\uFEFF" + CSV_MODEL], { type: "text/csv;charset=utf-8" })), []);
  useEffect(() => () => URL.revokeObjectURL(model), [model]);
  return (
    <div className="subform">
      <strong>Importer des équipements</strong>
      <p className="note">
        Fichier CSV (séparateur point-virgule ou virgule, export Excel accepté) avec l'en-tête
        <code> equipement;type;plan;ancienne_ip;nouvelle_ip</code>. Le plan est désigné par son nom et doit exister.
        Le type et l'ancienne IP sont facultatifs. Si une ligne pose problème, rien n'est importé et chaque erreur est indiquée.
        {" "}<a href={model} download="modele-plan-adressage.csv">Télécharger un modèle</a>
      </p>
      <input type="file" accept=".csv,text/csv,text/plain" onChange={read} />
      <textarea rows={6} spellCheck={false} value={text} placeholder="ou collez le contenu ici" onChange={(e) => setText(e.target.value)} />
      <Problems list={problems} />
      <div className="row"><button className="btn sm" disabled={!text.trim() || run.isPending} onClick={() => run.mutate()}>Importer</button></div>
    </div>
  );
}

export function Addressing({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
  const qc = useQueryClient();
  const key = ["mappings", projectId], pkey = ["plans", projectId];
  const { data = [], isPending, error } = useQuery({ queryKey: key, queryFn: () => api.mappings(projectId) });
  const plansQ = useQuery({ queryKey: pkey, queryFn: () => api.plans(projectId) });
  const plans = plansQ.data ?? [];
  const [planEdit, setPlanEdit] = useState<string | "new" | null>(null);
  const [rowEdit, setRowEdit] = useState<string | "new" | null>(null);
  const [importing, setImporting] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);

  const rows = (r: Mapping[]) => { qc.setQueryData(key, r); qc.invalidateQueries({ queryKey: pkey }); setProblems([]); };
  const planRows = (p: Plan[]) => { qc.setQueryData(pkey, p); setPlanEdit(null); setProblems([]); };
  const onError = (e: Error) => setProblems(messages(e));
  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: Mapping["status"] }) => api.setIpStatus(projectId, id, status),
    onSuccess: rows, onError,
  });
  const savePlan = useMutation({
    mutationFn: ({ id, body }: { id: string | null; body: PlanInput }) =>
      id ? api.updatePlan(projectId, id, body) : api.addPlan(projectId, body),
    onSuccess: (p) => { planRows(p); qc.invalidateQueries({ queryKey: key }); }, onError,
  });
  const dropPlan = useMutation({ mutationFn: (id: string) => api.deletePlan(projectId, id), onSuccess: planRows, onError });
  const saveRow = useMutation({
    mutationFn: ({ id, body }: { id: string | null; body: MappingInput }) =>
      id ? api.updateMapping(projectId, id, body) : api.addMapping(projectId, body),
    onSuccess: (r) => { rows(r); setRowEdit(null); }, onError,
  });
  const dropRow = useMutation({ mutationFn: (id: string) => api.deleteMapping(projectId, id), onSuccess: rows, onError });

  if (isPending || plansQ.isPending) return <p>Chargement du plan…</p>;
  if (error) return <p className="err">Impossible de charger le plan : {error.message}</p>;
  const bad = data.filter((m) => m.issues.length).length;
  const blank: MappingInput = { hostname: "", kind: "serveur", subnet_plan_id: plans[0]?.id ?? "", old_ip: "", new_ip: "" };

  return (
    <section className="stackv">
      <div className="kpis">
        <div className="kpi"><b>{plans.length}</b><span>plans</span></div>
        <div className="kpi"><b>{data.length}</b><span>équipements</span></div>
        <div className="kpi"><b>{data.filter((m) => m.status === "valide").length}</b><span>validés</span></div>
        <div className={`kpi${bad ? " hot" : ""}`}><b>{bad}</b><span>en anomalie</span></div>
      </div>
      <Problems list={problems} />

      <div className="card stackv">
        <div className="row between">
          <h2>Plans d'adressage</h2>
          {canEdit && planEdit === null && <button className="btn sm" onClick={() => setPlanEdit("new")}>+ Nouveau plan</button>}
        </div>
        {planEdit === "new" && (
          <PlanForm initial={emptyPlan} busy={savePlan.isPending} onCancel={() => setPlanEdit(null)}
            onSubmit={(body) => savePlan.mutate({ id: null, body })} />
        )}
        {plans.length === 0 && planEdit === null && (
          <p className="note">Aucun plan. Un plan décrit un sous-réseau : l'ancien réseau s'il existe, le nouveau, son VLAN et sa passerelle. Créez les plans d'abord, puis ajoutez ou importez les équipements.</p>
        )}
        {plans.length > 0 && (
          <div className="scroll">
            <table>
              <thead><tr><th>Plan</th><th>Ancien réseau</th><th>Nouveau réseau</th><th>VLAN</th><th>Passerelle</th><th>Équip.</th>{canEdit && <th />}</tr></thead>
              <tbody>
                {plans.map((p) => planEdit === p.id ? (
                  <tr key={p.id}><td colSpan={7}>
                    <PlanForm initial={p} busy={savePlan.isPending} onCancel={() => setPlanEdit(null)}
                      onSubmit={(body) => savePlan.mutate({ id: p.id, body })} />
                  </td></tr>
                ) : (
                  <tr key={p.id}>
                    <td>{p.label}{p.overlaps.length > 0 && <div className="err small">Chevauche {p.overlaps.join(", ")}</div>}</td>
                    <td className="mono">{p.old_cidr ?? "nouveau"}</td><td className="mono">{p.new_cidr}</td>
                    <td>{p.old_vlan ?? "–"} → {p.new_vlan ?? "–"}</td><td className="mono">{p.new_gateway ?? "–"}</td>
                    <td>{p.equipments}</td>
                    {canEdit && (
                      <td className="actions">
                        <button className="linkish" onClick={() => setPlanEdit(p.id)}>Modifier</button>
                        <button className="linkish" onClick={() => { if (confirm(`Supprimer le plan « ${p.label} » ?`)) dropPlan.mutate(p.id); }}>Supprimer</button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card stackv">
        <div className="row between">
          <h2>Équipements</h2>
          {canEdit && (
            <div className="row">
              <button className="btn sm" disabled={!plans.length || rowEdit !== null} title={plans.length ? undefined : "Créez d'abord un plan"}
                onClick={() => setRowEdit("new")}>+ Ajouter un équipement</button>
              <button className="btn ghost sm" disabled={!plans.length} onClick={() => setImporting(!importing)}>Importer un CSV</button>
            </div>
          )}
        </div>
        {importing && <CsvImport projectId={projectId} onDone={(r) => { rows(r); setImporting(false); }} />}
        {rowEdit === "new" && (
          <MappingForm plans={plans} initial={blank} busy={saveRow.isPending} onCancel={() => setRowEdit(null)}
            onSubmit={(body) => saveRow.mutate({ id: null, body })} />
        )}
        <div className="scroll">
          <table>
            <thead><tr><th>Équipement</th><th>Plan</th><th>Ancienne IP</th><th>Nouvelle IP</th><th>Contrôle</th><th>Statut</th>{canEdit && <th />}</tr></thead>
            <tbody>
              {data.map((m) => rowEdit === m.id ? (
                <tr key={m.id}><td colSpan={7}>
                  <MappingForm plans={plans} busy={saveRow.isPending} onCancel={() => setRowEdit(null)}
                    initial={{ hostname: m.hostname, kind: m.kind, subnet_plan_id: m.subnet_plan_id, old_ip: m.old_ip, new_ip: m.new_ip }}
                    onSubmit={(body) => saveRow.mutate({ id: m.id, body })} />
                </td></tr>
              ) : (
                <tr key={m.id}>
                  <td className="mono">{m.hostname}<div className="note">{ASSET_KIND[m.kind] ?? m.kind}</div></td><td>{m.subnet}</td>
                  <td className="mono">{m.old_ip || "–"}</td><td className="mono">{m.new_ip}</td>
                  <td>{m.issues.length ? <span className="err">{m.issues.join(" ; ")}</span> : <span className="ok">Conforme</span>}</td>
                  <td>
                    <select aria-label={`Statut de ${m.hostname}`} value={m.status}
                      onChange={(e) => setStatus.mutate({ id: m.id, status: e.target.value as Mapping["status"] })}>
                      {Object.entries(IP_STATUS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                    </select>
                  </td>
                  {canEdit && (
                    <td className="actions">
                      <button className="linkish" onClick={() => setRowEdit(m.id)}>Modifier</button>
                      <button className="linkish" onClick={() => { if (confirm(`Supprimer ${m.hostname} du plan ?`)) dropRow.mutate(m.id); }}>Supprimer</button>
                    </td>
                  )}
                </tr>
              ))}
              {data.length === 0 && (
                <tr><td colSpan={7}>{plans.length ? "Aucun équipement : ajoutez-en un ou importez un fichier CSV." : "Créez d'abord un plan ci-dessus."}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
