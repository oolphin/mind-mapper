import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type FormEvent, useEffect, useMemo, useState } from "react";
import { api, ApiError, CHECKS, type CheckResult, type Mapping, type MappingInput, type Plan, type PlanInput } from "../api";
import { t } from "../i18n";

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
      <label className="span2">{t("Nom du plan")}<input required maxLength={120} value={p.label} placeholder={t("Serveurs, VLAN 30 Caméras…")}
        onChange={(e) => setP({ ...p, label: e.target.value })} /></label>
      <label>{t("Ancien réseau (facultatif)")}<input value={p.old_cidr ?? ""} placeholder="192.168.10.0/24"
        onChange={(e) => setP({ ...p, old_cidr: txt(e.target.value) })} /></label>
      <label>{t("Nouveau réseau")}<input required value={p.new_cidr} placeholder="10.20.10.0/24"
        onChange={(e) => setP({ ...p, new_cidr: e.target.value.trim() })} /></label>
      <label>{t("Ancien VLAN")}<input type="number" min={1} max={4094} value={p.old_vlan ?? ""}
        onChange={(e) => setP({ ...p, old_vlan: num(e.target.value) })} /></label>
      <label>{t("Nouveau VLAN")}<input type="number" min={1} max={4094} value={p.new_vlan ?? ""}
        onChange={(e) => setP({ ...p, new_vlan: num(e.target.value) })} /></label>
      <label>{t("Passerelle")}<input value={p.new_gateway ?? ""} placeholder="10.20.10.1"
        onChange={(e) => setP({ ...p, new_gateway: txt(e.target.value) })} /></label>
      <div className="row span2">
        <button className="btn sm" disabled={busy}>{t("Enregistrer")}</button>
        <button type="button" className="btn ghost sm" onClick={onCancel}>{t("Annuler")}</button>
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
      <label>{t("Équipement")}<input required maxLength={120} value={m.hostname} placeholder={t("SRV-AD-01")}
        onChange={(e) => setM({ ...m, hostname: e.target.value })} /></label>
      <label>{t("Type")}
        <select value={m.kind} onChange={(e) => setM({ ...m, kind: e.target.value })}>
          {Object.entries(ASSET_KIND).map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}
        </select>
      </label>
      <label className="span2">{t("Plan")}
        <select required value={m.subnet_plan_id} onChange={(e) => setM({ ...m, subnet_plan_id: e.target.value })}>
          {plans.map((p) => <option key={p.id} value={p.id}>{p.label} ({p.new_cidr})</option>)}
        </select>
      </label>
      <label>{t("Ancienne IP (vide si nouvel équipement)")}<input value={m.old_ip} placeholder="192.168.10.10"
        onChange={(e) => setM({ ...m, old_ip: e.target.value.trim() })} /></label>
      <label>{t("Nouvelle IP")}<input required value={m.new_ip} placeholder="10.20.10.10"
        onChange={(e) => setM({ ...m, new_ip: e.target.value.trim() })} /></label>
      <div className="row span2">
        <button className="btn sm" disabled={busy}>{t("Enregistrer")}</button>
        <button type="button" className="btn ghost sm" onClick={onCancel}>{t("Annuler")}</button>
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
      <strong>{t("Importer des équipements")}</strong>
      <p className="note">
        {t("Fichier CSV (séparateur point-virgule ou virgule, export Excel accepté) avec l'en-tête")}
        <code> equipement;type;plan;ancienne_ip;nouvelle_ip</code>
        {t(". Le plan est désigné par son nom et doit exister. Le type et l'ancienne IP sont facultatifs. Si une ligne pose problème, rien n'est importé et chaque erreur est indiquée.")}
        {" "}<a href={model} download="modele-plan-adressage.csv">{t("Télécharger un modèle")}</a>
      </p>
      <input type="file" accept=".csv,text/csv,text/plain" onChange={read} />
      <textarea rows={6} spellCheck={false} value={text} placeholder={t("ou collez le contenu ici")} onChange={(e) => setText(e.target.value)} />
      <Problems list={problems} />
      <div className="row"><button className="btn sm" disabled={!text.trim() || run.isPending} onClick={() => run.mutate()}>{t("Importer")}</button></div>
    </div>
  );
}

export function Addressing({ projectId, canEdit, canCheck = false }: { projectId: string; canEdit: boolean; canCheck?: boolean }) {
  const qc = useQueryClient();
  const key = ["mappings", projectId], pkey = ["plans", projectId];
  const { data = [], isPending, error } = useQuery({ queryKey: key, queryFn: () => api.mappings(projectId) });
  const plansQ = useQuery({ queryKey: pkey, queryFn: () => api.plans(projectId) });
  const plans = plansQ.data ?? [];
  const [planEdit, setPlanEdit] = useState<string | "new" | null>(null);
  const [rowEdit, setRowEdit] = useState<string | "new" | null>(null);
  // Dernier ping de chaque équipement, lancé depuis ce tableau (rien n'est enregistré)
  const [pings, setPings] = useState<Record<string, CheckResult | "run">>({});
  const pingable = canCheck && CHECKS.enabled;
  async function ping(m: Mapping) {
    setPings((p) => ({ ...p, [m.id]: "run" }));
    let res: CheckResult;
    try {
      res = await api.tryCheck(projectId, { kind: "ping", target: m.new_ip });
    } catch (e) {
      res = { ok: false, detail: e instanceof ApiError ? (e.problems[0] ?? e.message) : (e as Error).message, ms: null, address: null };
    }
    setPings((p) => ({ ...p, [m.id]: res }));
  }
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

  if (isPending || plansQ.isPending) return <p>{t("Chargement du plan…")}</p>;
  if (error) return <p className="err">{t("Impossible de charger le plan : {error}", { error: error.message })}</p>;
  const bad = data.filter((m) => m.issues.length).length;
  const blank: MappingInput = { hostname: "", kind: "serveur", subnet_plan_id: plans[0]?.id ?? "", old_ip: "", new_ip: "" };

  return (
    <section className="stackv">
      <div className="kpis">
        <div className="kpi"><b>{plans.length}</b><span>{t("plans")}</span></div>
        <div className="kpi"><b>{data.length}</b><span>{t("équipements")}</span></div>
        <div className="kpi"><b>{data.filter((m) => m.status === "valide").length}</b><span>{t("validés")}</span></div>
        <div className={`kpi${bad ? " hot" : ""}`}><b>{bad}</b><span>{t("en anomalie")}</span></div>
      </div>
      <Problems list={problems} />

      <div className="card stackv">
        <div className="row between">
          <h2>{t("Plans d'adressage")}</h2>
          {canEdit && planEdit === null && <button className="btn sm" onClick={() => setPlanEdit("new")}>{t("+ Nouveau plan")}</button>}
        </div>
        {planEdit === "new" && (
          <PlanForm initial={emptyPlan} busy={savePlan.isPending} onCancel={() => setPlanEdit(null)}
            onSubmit={(body) => savePlan.mutate({ id: null, body })} />
        )}
        {plans.length === 0 && planEdit === null && (
          <p className="note">{t("Aucun plan. Un plan décrit un sous-réseau : l'ancien réseau s'il existe, le nouveau, son VLAN et sa passerelle. Créez les plans d'abord, puis ajoutez ou importez les équipements.")}</p>
        )}
        {plans.length > 0 && (
          <div className="scroll">
            <table>
              <thead><tr><th>{t("Plan")}</th><th>{t("Ancien réseau")}</th><th>{t("Nouveau réseau")}</th><th>{t("VLAN")}</th><th>{t("Passerelle")}</th><th>{t("Équip.")}</th>{canEdit && <th />}</tr></thead>
              <tbody>
                {plans.map((p) => planEdit === p.id ? (
                  <tr key={p.id}><td colSpan={7}>
                    <PlanForm initial={p} busy={savePlan.isPending} onCancel={() => setPlanEdit(null)}
                      onSubmit={(body) => savePlan.mutate({ id: p.id, body })} />
                  </td></tr>
                ) : (
                  <tr key={p.id}>
                    <td>{p.label}{p.overlaps.length > 0 && <div className="err small">{t("Chevauche {list}", { list: p.overlaps.join(", ") })}</div>}</td>
                    <td className="mono">{p.old_cidr ?? t("nouveau")}</td><td className="mono">{p.new_cidr}</td>
                    <td>{p.old_vlan ?? "–"} → {p.new_vlan ?? "–"}</td><td className="mono">{p.new_gateway ?? "–"}</td>
                    <td>{p.equipments}</td>
                    {canEdit && (
                      <td className="actions">
                        <button className="linkish" onClick={() => setPlanEdit(p.id)}>{t("Modifier")}</button>
                        <button className="linkish" onClick={() => { if (confirm(t("Supprimer le plan « {label} » ?", { label: p.label }))) dropPlan.mutate(p.id); }}>{t("Supprimer")}</button>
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
          <h2>{t("Équipements")}</h2>
          {canEdit && (
            <div className="row">
              <button className="btn sm" disabled={!plans.length || rowEdit !== null} title={plans.length ? undefined : t("Créez d'abord un plan")}
                onClick={() => setRowEdit("new")}>{t("+ Ajouter un équipement")}</button>
              <button className="btn ghost sm" disabled={!plans.length} onClick={() => setImporting(!importing)}>{t("Importer un CSV")}</button>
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
            <thead><tr><th>{t("Équipement")}</th><th>{t("Plan")}</th><th>{t("Ancienne IP")}</th><th>{t("Nouvelle IP")}</th><th>{t("Contrôle")}</th><th>{t("Statut")}</th>{canEdit && <th />}</tr></thead>
            <tbody>
              {data.map((m) => rowEdit === m.id ? (
                <tr key={m.id}><td colSpan={7}>
                  <MappingForm plans={plans} busy={saveRow.isPending} onCancel={() => setRowEdit(null)}
                    initial={{ hostname: m.hostname, kind: m.kind, subnet_plan_id: m.subnet_plan_id, old_ip: m.old_ip, new_ip: m.new_ip }}
                    onSubmit={(body) => saveRow.mutate({ id: m.id, body })} />
                </td></tr>
              ) : (
                <tr key={m.id}>
                  <td className="mono">{m.hostname}<div className="note">{ASSET_KIND[m.kind] ? t(ASSET_KIND[m.kind]) : m.kind}</div></td><td>{m.subnet}</td>
                  <td className="mono">{m.old_ip || "–"}</td>
                  <td className="mono">
                    {m.new_ip}
                    {pingable && (
                      <button className="linkish pingbtn" disabled={pings[m.id] === "run"} onClick={() => void ping(m)}
                        title={t("Envoyer un ping à la nouvelle adresse depuis le serveur")}>{pings[m.id] === "run" ? "…" : t("ping")}</button>
                    )}
                    {pings[m.id] && pings[m.id] !== "run" && (
                      <div className={`checkres small ${(pings[m.id] as CheckResult).ok ? "ok" : "ko"}`} role="status">{(pings[m.id] as CheckResult).detail}</div>
                    )}
                  </td>
                  <td>{m.issues.length ? <span className="err">{m.issues.join(" ; ")}</span> : <span className="ok">{t("Conforme")}</span>}</td>
                  <td>
                    <select aria-label={t("Statut de {name}", { name: m.hostname })} value={m.status}
                      onChange={(e) => setStatus.mutate({ id: m.id, status: e.target.value as Mapping["status"] })}>
                      {Object.entries(IP_STATUS).map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}
                    </select>
                  </td>
                  {canEdit && (
                    <td className="actions">
                      <button className="linkish" onClick={() => setRowEdit(m.id)}>{t("Modifier")}</button>
                      <button className="linkish" onClick={() => { if (confirm(t("Supprimer {name} du plan ?", { name: m.hostname }))) dropRow.mutate(m.id); }}>{t("Supprimer")}</button>
                    </td>
                  )}
                </tr>
              ))}
              {data.length === 0 && (
                <tr><td colSpan={7}>{plans.length ? t("Aucun équipement : ajoutez-en un ou importez un fichier CSV.") : t("Créez d'abord un plan ci-dessus.")}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
