import { useMutation } from "@tanstack/react-query";
import { type ChangeEvent, useState } from "react";
import { api, ApiError, type ImportSummary } from "../api";
import { t } from "../i18n";

const MAX = 20 * 1024 * 1024;

function why(e: Error): string[] {
  return e instanceof ApiError && e.problems.length ? e.problems : [e.message];
}

/** Reprise d'une intervention exportée depuis une autre installation de Mind Mapper. */
export function ImportProject({ onImported }: { onImported: (id: string) => void }) {
  const [file, setFile] = useState<{ name: string; text: string } | null>(null);
  const [code, setCode] = useState("");
  const [local, setLocal] = useState("");
  const check = useMutation({ mutationFn: (text: string) => api.importProject(text, true) });
  const run = useMutation({
    mutationFn: () => api.importProject(file!.text, false, code.trim() || undefined),
    onSuccess: (r) => { reset(); if (r.id) onImported(r.id); },
  });

  function reset() {
    setFile(null); setCode(""); setLocal(""); check.reset();
  }

  async function pick(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = "";
    reset();
    run.reset();
    if (!f) return;
    if (f.size > MAX) { setLocal(t("Fichier trop volumineux (20 Mo au maximum).")); return; }
    const text = await f.text();
    setFile({ name: f.name, text });
    check.mutate(text, { onSuccess: (r) => setCode(r.code) });
  }

  const s: ImportSummary | undefined = check.data;
  return (
    <section className="card addform narrow" aria-label={t("Importer une intervention")}>
      <strong>{t("Importer une intervention")}</strong>
      <p className="note">
        {t("Reprenez une intervention exportée depuis une autre installation (bouton « Exporter » en haut de l'écran). Une nouvelle intervention est créée, vous en devenez chef de projet. Rien n'est écrasé.")}
      </p>
      <label>{t("Fichier d'export (.json)")}
        <input type="file" accept=".json,application/json" onChange={pick} />
      </label>
      {local && <p className="err" role="alert">{local}</p>}
      {check.isPending && <p className="note">{t("Vérification du fichier…")}</p>}
      {check.error && (
        <div className="err" role="alert">
          <p>{t("Ce fichier ne peut pas être importé :")}</p>
          <ul>{why(check.error).map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      {file && s && (
        <div className="stackv">
          <p>
            <strong>{file.name}</strong>
            {t(" : {tasks} tâche(s), {items} point(s) de check-list, {deps} dépendance(s), {plans} plan(s) d'adressage, {mappings} équipement(s) à réadresser, {deliverables} livrable(s).", {
              tasks: s.tasks, items: s.checklist_items, deps: s.dependencies, plans: s.plans, mappings: s.mappings,
              deliverables: s.deliverables,
            })}
          </p>
          <p className="note">
            {t("Personnes : {matched} retrouvée(s) sur cette installation, {created} à créer comme intervenant (sans accès, un administrateur pourra leur en ouvrir un).", { matched: s.people_matched, created: s.people_created })}
          </p>
          {s.notes.length > 0 && <ul className="note">{s.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          <label>{t("Code de l'intervention importée")}
            <input value={code} onChange={(e) => setCode(e.target.value)} required pattern="[A-Za-z0-9_\-]+" />
          </label>
          {run.error && <p className="err" role="alert">{why(run.error).join(" ; ")}</p>}
          <div className="row">
            <button className="btn" disabled={run.isPending || code.trim().length < 2} onClick={() => run.mutate()}>
              {run.isPending ? t("Import en cours…") : t("Importer")}
            </button>
            <button className="btn ghost" onClick={reset}>{t("Annuler")}</button>
          </div>
        </div>
      )}
    </section>
  );
}
