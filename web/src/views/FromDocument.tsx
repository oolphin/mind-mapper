import { useMutation } from "@tanstack/react-query";
import { type ChangeEvent, useMemo, useState } from "react";
import { api, ApiError, type Analysis, DOC_ACCEPT, type Draft, type DraftNode, KIND_LABEL } from "../api";
import { fmtDate, t } from "../i18n";

const MAX = 20 * 1024 * 1024;

function why(e: Error): string[] {
  return e instanceof ApiError && e.problems.length ? e.problems : [e.message];
}

function shortDate(iso: string | null): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : fmtDate(d);
}

/**
 * Création d'une intervention à partir d'un document (Excel, CSV, Word, OpenDocument, texte, PDF).
 *
 * Le serveur lit le fichier et propose une carte ; on la relit ici (tâches à garder ou non,
 * intitulés, points clés, type d'intervention) puis on la crée par l'import habituel.
 */
export function FromDocument({ onImported }: { onImported: (id: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [off, setOff] = useState<Set<string>>(new Set());
  const [code, setCode] = useState("");
  const [title, setTitle] = useState("");
  const [local, setLocal] = useState("");

  const read = useMutation({
    mutationFn: (a: { file: File; kind?: string; complete?: boolean }) => api.analyseDocument(a.file, a.kind, a.complete),
    onSuccess: (r) => {
      setDraft(r.draft); setAnalysis(r.analysis); setOff(new Set());
      setCode(r.draft.project.code); setTitle(r.draft.project.title);
    },
  });
  const create = useMutation({
    mutationFn: () => api.importProject(JSON.stringify(finalDraft()), false, code.trim() || undefined),
    onSuccess: (r) => { reset(); if (r.id) onImported(r.id); },
  });

  function reset() {
    setFile(null); setDraft(null); setAnalysis(null); setOff(new Set()); setLocal(""); read.reset(); create.reset();
  }

  function pick(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = "";
    reset();
    if (!f) return;
    if (f.size > MAX) { setLocal(t("Fichier trop volumineux (20 Mo au maximum).")); return; }
    setFile(f);
    read.mutate({ file: f });
  }

  function again(kind: string, complete: boolean) {
    if (file) read.mutate({ file, kind, complete });
  }

  const children = useMemo(() => {
    const m = new Map<string | null, DraftNode[]>();
    for (const n of draft?.nodes ?? []) m.set(n.parent, [...(m.get(n.parent) ?? []), n]);
    return m;
  }, [draft]);

  // Une tâche décochée retire aussi tout ce qui est dessous.
  const removed = useMemo(() => {
    const out = new Set<string>();
    const walk = (ref: string) => { out.add(ref); for (const c of children.get(ref) ?? []) walk(c.ref); };
    off.forEach(walk);
    return out;
  }, [off, children]);

  function edit(ref: string, change: Partial<DraftNode>) {
    setDraft((d) => d && { ...d, nodes: d.nodes.map((n) => (n.ref === ref ? { ...n, ...change } : n)) });
  }
  function toggle(ref: string) {
    setOff((s) => { const n = new Set(s); if (n.has(ref)) n.delete(ref); else n.add(ref); return n; });
  }

  function finalDraft(): Draft {
    const d = draft!;
    const nodes = d.nodes.filter((n) => !removed.has(n.ref)).map(({ from_template: _, ...n }) => n);
    return {
      ...d,
      project: { ...d.project, code: code.trim(), title: title.trim(), kind: analysis!.kind },
      nodes,
      dependencies: d.dependencies.filter((x) => !removed.has(x.node) && !removed.has(x.depends_on)),
    };
  }

  const people = new Map((draft?.people ?? []).map((p) => [p.ref, p.display_name]));
  const kept = draft ? draft.nodes.length - removed.size : 0;

  // Fonction de rendu et non composant : un composant déclaré ici serait recréé à chaque frappe
  // et le champ de saisie perdrait le focus.
  function row(n: DraftNode) {
    const kids = children.get(n.ref) ?? [];
    const gone = removed.has(n.ref);
    const due = shortDate(n.due_at);
    const line = (
      <div className={`drow${gone ? " gone" : ""}`}>
        <input type="checkbox" checked={!off.has(n.ref)} disabled={gone && !off.has(n.ref)}
          aria-label={t("Garder « {title} »", { title: n.title })} onChange={() => toggle(n.ref)} />
        <input className="flat" value={n.title} maxLength={200} disabled={gone} aria-label={t("Intitulé")}
          onChange={(e) => edit(n.ref, { title: e.target.value })} />
        <button type="button" className={`star${n.is_key_point ? " on" : ""}`} disabled={gone}
          title={n.is_key_point ? t("Point clé (cliquer pour retirer)") : t("Marquer comme point clé")}
          aria-pressed={n.is_key_point} onClick={() => edit(n.ref, { is_key_point: !n.is_key_point })}>★</button>
        {n.kind === "jalon" && <span className="tag">{t("jalon")}</span>}
        {n.from_template && <span className="tag soft" title={t("Proposé par la carte de départ du type")}>{t("modèle")}</span>}
        {n.checklist.length > 0 && (
          <span className="tag" title={n.checklist.map((c) => `${c.is_done ? "☑" : "☐"} ${c.label}`).join("\n")}>
            ☑ {n.checklist.length}
          </span>
        )}
        {n.assignees.length > 0 && <span className="tag">{n.assignees.map((a) => people.get(a.person)).join(", ")}</span>}
        {due && <span className="tag">{due}</span>}
      </div>
    );
    if (!kids.length) return <li key={n.ref}>{line}</li>;
    return (
      <li key={n.ref}>
        <details open={n.parent === null}>
          <summary>{line}</summary>
          <ul>{kids.map(row)}</ul>
        </details>
      </li>
    );
  }

  const a = analysis;
  return (
    <section className="card stackv narrow wide" aria-label={t("Créer depuis un document")}>
      <strong>{t("Créer une intervention depuis un document")}</strong>
      <p className="note">
        {t("Déposez un planning Excel, un document Word, un PDF, un fichier texte ou CSV. Les titres deviennent des phases, les listes des tâches et sous-tâches, les cases à cocher et les rubriques « Contrôles » des check-lists ; un tableau d'adresses (ancienne IP, nouvelle IP…) alimente le plan d'adressage. Vous relisez tout avant de créer.")}
      </p>
      <label>{t("Document")}
        <input type="file" accept={DOC_ACCEPT} onChange={pick} />
      </label>
      {local && <p className="err" role="alert">{local}</p>}
      {read.isPending && <p className="note">{t("Analyse du document…")}</p>}
      {read.error && (
        <div className="err" role="alert">
          <p>{t("Ce document n'a pas pu être analysé :")}</p>
          <ul>{why(read.error).map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
      )}
      {draft && a && file && !read.isPending && (
        <div className="stackv">
          <p>
            <strong>{file.name}</strong> ({a.stats.format})
            {t(" : {n} élément(s) lus dans le document", { n: a.stats.from_document })}
            {a.stats.from_template > 0 && t(", {n} ajouté(s) depuis la carte de départ", { n: a.stats.from_template })}
            {t(", {items} point(s) de check-list, {people} personne(s)", { items: a.stats.checklist_items, people: a.stats.people })}
            {a.stats.plans > 0 && t(", {plans} réseau(x) et {mappings} équipement(s) à réadresser", { plans: a.stats.plans, mappings: a.stats.mappings })}.
          </p>
          {a.ranking.length > 0 && (
            <p className="note">
              {t("Type reconnu d'après le vocabulaire :")}{" "}
              {a.ranking.slice(0, 4).map((r, i) => (
                <span key={r.key}>{i > 0 && " · "}{r.label} ({r.score})</span>
              ))}
            </p>
          )}
          <div className="addform">
            <label>{t("Type d'intervention")}
              <select value={a.kind} onChange={(e) => again(e.target.value, a.stats.completed)}>
                {Object.entries(KIND_LABEL).map(([k, l]) => (
                  <option key={k} value={k}>{l}{k === a.detected_kind ? t(" (détecté)") : ""}</option>
                ))}
              </select>
            </label>
            <label>{t("Intitulé")}<input value={title} onChange={(e) => setTitle(e.target.value)} minLength={2} maxLength={200} /></label>
            <label>{t("Code")}<input value={code} onChange={(e) => setCode(e.target.value)} required pattern="[A-Za-z0-9_\-]+" maxLength={32} /></label>
          </div>
          <label className="inline">
            <input type="checkbox" checked={a.stats.completed} onChange={(e) => again(a.kind, e.target.checked)} />
            {t("Compléter avec la carte de départ du type (ajoute les phases et tâches habituelles qui manquent)")}
          </label>
          <p className="note small">{t("Changer le type ou cette case relit le document : les corrections faites ci-dessous sont alors perdues.")}</p>
          {a.notes.length > 0 && <ul className="note">{a.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
          {a.stats.tables.length > 0 && (
            <p className="note">
              {t("Tableaux :")} {a.stats.tables.map((tb) => `${tb.name} → ${tb.kind} (${tb.rows})`).join(" ; ")}
            </p>
          )}
          <div className="dtree" aria-label={t("Carte proposée")}>
            <ul>{(children.get(null) ?? []).map(row)}</ul>
          </div>
          {draft.plans.length > 0 && (
            <div className="scroll">
              <table>
                <thead><tr><th>{t("Réseau cible")}</th><th>{t("VLAN")}</th><th>{t("Équipements")}</th></tr></thead>
                <tbody>
                  {draft.plans.map((p) => (
                    <tr key={p.ref}>
                      <td className="mono">{p.label}</td><td>{p.new_vlan ?? "–"}</td>
                      <td>{draft.mappings.filter((m) => m.plan === p.ref).length}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {create.error && <p className="err" role="alert">{why(create.error).join(" ; ")}</p>}
          <div className="row">
            <button className="btn" disabled={create.isPending || code.trim().length < 2 || title.trim().length < 2 || kept === 0}
              onClick={() => create.mutate()}>
              {create.isPending ? t("Création…") : t("Créer l'intervention ({n} tâche(s))", { n: kept })}
            </button>
            <button className="btn ghost" onClick={reset}>{t("Annuler")}</button>
          </div>
          <p className="note small">{t("Tout reste modifiable ensuite dans la mind map. Vous devenez chef de projet de l'intervention.")}</p>
        </div>
      )}
    </section>
  );
}
