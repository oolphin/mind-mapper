// Vue Arbre : toute l'intervention en arborescence, une ligne par tâche et des colonnes
// (n°, priorité, avancement, durée prévue, temps passé, début, échéance, personnes, statut).
//
// Une case à cocher en tête de ligne termine la tâche ; les tâches finies sont barrées. Chaque
// branche garde la couleur de sa phase pour qu'on s'y retrouve dans une longue liste. Les filtres
// du haut se combinent ; une tâche retenue garde ses ancêtres, en grisé. Un clic sur un titre de
// colonne trie chaque niveau (les sous-tâches restent sous leur tâche). En bas, une barre résume
// ce qui est affiché. Colonnes, couleurs, filtres et branches repliées restent dans le navigateur.
import { useQuery } from "@tanstack/react-query";
import { Fragment, type KeyboardEvent, useMemo, useState } from "react";
import { api, type Moscow, type NodeChanges, type PlanNode, STATUS_LABEL, type Status } from "../../api";
import { ChecklistChip, ChecklistRow, ChecklistSwitch, useChecklistDisplay } from "../../components/ChecklistBlock";
import { Icon } from "../../components/Icon";
import { StatusButton } from "../../components/StatusButton";
import { fmtDuration, fromLocalInput, parseDuration, toLocalInput } from "../../duration";
import { fmtDateTime, t } from "../../i18n";
import { isLate, type Progress } from "../../progress";
import {
  branchIndex, branchMinutes, elapsedMinutes, filterTree, type Spot, isTreeFilter, isTreeFiltered, NO_TREE_FILTER, shortIds, sortTree,
  type TreeDue, type TreeFilter, type TreeShow, type TreeSortKey,
} from "../../treeGrid";
import { hideCollapsed, NOBODY_KEY, PRIORITIES, STATUS_ORDER, treeOrder } from "../../workViews";
import { Menu } from "./ListView";
import { Faces, PRIORITY_LABEL, useStored } from "./shared";
import { Grip, MoveButtons, useTreeMove } from "./treeMove";
import { useExportScope } from "../../components/ExportMenu";
import { exportColumns, TREE_TO_EXPORT } from "../../exportScope";
import { ColorButton, tintProps } from "../../components/ColorPicker";
import { tints, usedColors } from "../../colors";
import { AcceptanceBadge } from "../../components/Acceptance";

type Col = "id" | "prio" | "pct" | "est" | "passe" | "debut" | "echeance" | "personnes" | "statut";
const COLS: { id: Col; label: string; tip: string }[] = [
  { id: "id", label: "N°", tip: "Numéro de la tâche dans l'ordre de la carte" },
  { id: "prio", label: "Priorité", tip: "1 indispensable, 2 importante, 3 souhaitable, 4 pas cette fois" },
  { id: "pct", label: "%", tip: "Avancement, check-list et sous-tâches comprises" },
  { id: "est", label: "Prévu", tip: "Durée prévue ; une tâche maître additionne ses sous-tâches" },
  { id: "passe", label: "Écoulé", tip: "Temps écoulé depuis la prise en main, jusqu'à la fin ou jusqu'à maintenant (une tâche maître couvre ses sous-tâches)" },
  { id: "debut", label: "Début", tip: "Début au plus tôt" },
  { id: "echeance", label: "Échéance", tip: "Date limite" },
  { id: "personnes", label: "Intervenants", tip: "Intervenants affectés" },
  { id: "statut", label: "Statut", tip: "Statut de la tâche" },
];
const DEFAULT_COLS: Col[] = ["id", "prio", "pct", "est", "passe", "echeance", "personnes", "statut"];
const isCols = (v: unknown): v is Col[] => Array.isArray(v) && v.every((x) => COLS.some((c) => c.id === x));
const isIds = (v: unknown): v is string[] => Array.isArray(v) && v.every((x) => typeof x === "string");

type Tint = "choisie" | "phase" | "priorite" | "statut" | "aucune";
const TINTS: { id: Tint; label: string }[] = [
  { id: "choisie", label: "Couleurs choisies" }, { id: "phase", label: "Par phase" }, { id: "priorite", label: "Par priorité" }, { id: "statut", label: "Par statut" }, { id: "aucune", label: "Sans couleur" },
];
const isTint = (v: unknown): v is Tint => TINTS.some((x) => x.id === v);
const isSort = (v: unknown): v is { key: TreeSortKey; desc: boolean } =>
  !!v && typeof v === "object" && typeof (v as { key: unknown }).key === "string" && typeof (v as { desc: unknown }).desc === "boolean";

const SHOW_LABEL: Record<TreeShow, string> = {
  toutes: "Toutes les tâches", ouvertes: "Pas terminées", terminees: "Terminées", retard: "En retard", bloquees: "Bloquées", cles: "Points clés",
};
const DUE_LABEL: Record<TreeDue, string> = {
  "": "Toutes dates", depassee: "Dépassée", aujourdhui: "Aujourd'hui", semaine: "Sous 7 jours", mois: "Sous 31 jours", sans: "Sans échéance",
};
const KIND_LABEL: Record<PlanNode["kind"], string> = { phase: "Phase", tache: "Tâche", jalon: "Jalon" };
const PRIO_NUM: Record<Moscow, number> = { must: 1, should: 2, could: 3, wont: 4 };
const short = { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" } as const;

export interface TreeActions {
  onStatus: (id: string, s: Status) => void;
  onPatch: (id: string, changes: NodeChanges) => void;
  /** Range une tâche (et ses sous-tâches) à un rang, chez son parent ou ailleurs. */
  onMove: (id: string, to: Spot, label: string) => void;
}


export function TreeView({ projectId, data, prog, nameOf, people, meId, selected, onSelect, canEdit, canStatus, actions }: {
  projectId: string; data: PlanNode[]; prog: Map<string, Progress>; nameOf: (id: string) => string;
  people: { id: string; name: string }[]; meId?: string; selected: string | null; onSelect: (id: string) => void;
  canEdit: boolean; canStatus: boolean; actions: TreeActions;
}) {
  const [cols, setCols] = useStored<Col[]>("mm.arbre.colonnes", DEFAULT_COLS, isCols);
  const [tint, setTint] = useStored<Tint>("mm.arbre.couleurs", "choisie", isTint);
  const [filter, setFilter] = useStored<TreeFilter>(`mm.arbre.filtre.${projectId}`, NO_TREE_FILTER, isTreeFilter);
  const [folded, setFolded] = useStored<string[]>(`mm.arbre.replies.${projectId}`, [], isIds);
  const [sort, setSort] = useStored<{ key: TreeSortKey; desc: boolean }>("mm.arbre.tri", { key: "", desc: false }, isSort);
  const [text, setText] = useState(filter.text);
  const checklists = useChecklistDisplay(projectId);
  const actuals = useQuery({ queryKey: ["actuals", projectId], queryFn: () => api.actuals(projectId), refetchInterval: 30000 });

  const base = useMemo(() => treeOrder(data), [data]);
  const ids = useMemo(() => shortIds(base), [base]);
  const branch = useMemo(() => branchIndex(base), [base]);
  const tinted = useMemo(() => tints(data), [data]);
  const used = useMemo(() => usedColors(data), [data]);
  const est = useMemo(() => branchMinutes(data, (n) => n.duration_min ?? (n.kind === "jalon" ? 0 : null)), [data]);
  const spent = useMemo(() => elapsedMinutes(data, new Map((actuals.data ?? []).map((a) => [a.node_id, a]))), [data, actuals.data]);

  const sortKey = (n: PlanNode): number | string | null => {
    switch (sort.key) {
      case "id": return ids.get(n.id) ?? null;
      case "prio": return n.moscow ? PRIO_NUM[n.moscow] : null;
      case "pct": return prog.get(n.id)?.pct ?? null;
      case "est": return est.get(n.id) ?? null;
      case "passe": return spent.get(n.id) ?? null;
      case "debut": return n.start_at ? Date.parse(n.start_at) : null;
      case "echeance": return n.due_at ? Date.parse(n.due_at) : null;
      case "statut": return STATUS_ORDER.indexOf(n.status);
      case "titre": return n.title;
      default: return null;
    }
  };
  const sorted = useMemo(() => (sort.key ? sortTree(base, sortKey, sort.desc) : base), [base, sort, prog, est, spent]); // eslint-disable-line react-hooks/exhaustive-deps
  const filtered = isTreeFiltered(filter);
  const kept = useMemo(() => filterTree(sorted, filter), [sorted, filter]);
  // Export : toutes les lignes retenues par les filtres, dans l'ordre affiché (branches repliées comprises).
  useExportScope({
    view: "arbre", ids: kept.map((r) => r.node.id), filtered: filtered || !!sort.key,
    columns: exportColumns(cols, TREE_TO_EXPORT, ["title", "kind", "phase"]),
  });
  const rows = useMemo(() => {
    // Avec un filtre, tout est déplié : sinon une tâche trouvée resterait cachée sous sa phase.
    return filtered ? kept : hideCollapsed(kept, new Set(folded)) as typeof kept;
  }, [kept, folded, filtered]);

  const shown = COLS.filter((c) => cols.includes(c.id));
  // Reclasser : seulement dans l'ordre de la carte (trié par colonne, « monter » ne voudrait rien dire).
  const canMove = canEdit && !sort.key;
  const move = useTreeMove({
    data, canMove, selected, onMove: actions.onMove,
    onOpen: (id) => { if (folded.includes(id)) setFolded(folded.filter((x) => x !== id)); },
  });
  const toggleFold = (id: string) => setFolded(folded.includes(id) ? folded.filter((x) => x !== id) : [...folded, id]);
  const parents = useMemo(() => new Set(data.map((n) => n.parent_id).filter(Boolean)), [data]);
  const set = (f: Partial<TreeFilter>) => setFilter({ ...filter, ...f });
  const applyText = () => { if (text !== filter.text) set({ text }); };
  const onHead = (key: TreeSortKey) =>
    setSort(sort.key !== key ? { key, desc: false } : sort.desc ? { key: "", desc: false } : { key, desc: true });

  // Barre du bas : ce qui est affiché et les totaux des tâches retenues (sans compter deux fois une branche).
  const hits = rows.filter((r) => r.hit);
  const leaves = hits.filter((r) => !parents.has(r.node.id));
  const sum = (m: Map<string, number | null>) => leaves.reduce((a, r) => a + (m.get(r.node.id) ?? 0), 0);
  const done = hits.filter((r) => r.node.status === "termine").length;

  if (!data.length) {
    return <div className="card workview empty"><p>{t("La carte est vide. Commencez par une première phase.")}</p></div>;
  }

  return (
    <div className="card workview treeview">
      <div className="tv-filters" role="group" aria-label={t("Filtres de l'arbre")}>
        <label>{t("Afficher")}
          <select value={filter.show} onChange={(e) => set({ show: e.target.value as TreeShow })}>
            {(Object.keys(SHOW_LABEL) as TreeShow[]).map((k) => <option key={k} value={k}>{t(SHOW_LABEL[k])}</option>)}
          </select>
        </label>
        <label className="wide">{t("Nom ou check-list")}
          <input type="search" value={text} placeholder={t("(tout)")} onChange={(e) => setText(e.target.value)}
            onBlur={applyText} onKeyDown={(e) => { if (e.key === "Enter") applyText(); }} />
        </label>
        <label>{t("Échéance")}
          <select value={filter.due} onChange={(e) => set({ due: e.target.value as TreeDue })}>
            {(Object.keys(DUE_LABEL) as TreeDue[]).map((k) => <option key={k} value={k}>{t(DUE_LABEL[k])}</option>)}
          </select>
        </label>
        <label>{t("Priorité au moins")}
          <select value={filter.prio} onChange={(e) => set({ prio: e.target.value })}>
            <option value="">{t("(toutes)")}</option>
            {PRIORITIES.filter((p) => p !== "wont").map((p) => <option key={p} value={p}>{PRIO_NUM[p]} · {t(PRIORITY_LABEL[p])}</option>)}
          </select>
        </label>
        <label>{t("Affecté à")}
          <select value={filter.person} onChange={(e) => set({ person: e.target.value })}>
            <option value="">{t("(tout le monde)")}</option>
            {meId && <option value={meId}>{t("Moi")}</option>}
            {people.filter((p) => p.id !== meId).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            <option value={NOBODY_KEY}>{t("Sans intervenant")}</option>
          </select>
        </label>
        <label>{t("Statut")}
          <select value={filter.status} onChange={(e) => set({ status: e.target.value as Status | "" })}>
            <option value="">{t("(tous)")}</option>
            {STATUS_ORDER.map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
          </select>
        </label>
        <label>{t("Type")}
          <select value={filter.kind} onChange={(e) => set({ kind: e.target.value as TreeFilter["kind"] })}>
            <option value="">{t("(tous)")}</option>
            {(Object.keys(KIND_LABEL) as PlanNode["kind"][]).map((k) => <option key={k} value={k}>{t(KIND_LABEL[k])}</option>)}
          </select>
        </label>
        <span className="tv-tools">
          {filtered && <button type="button" className="link small" onClick={() => { setText(""); setFilter(NO_TREE_FILTER); }}>{t("Tout afficher")}</button>}
          <ChecklistSwitch display={checklists} />
          <Menu icon="columns" label={t("Options")} iconOnly align="end">
            {() => (
              <div className="menu">
                <p className="mh">{t("Colonnes")}</p>
                {COLS.map((c) => (
                  <label key={c.id} className="mcheck">
                    <input type="checkbox" checked={cols.includes(c.id)}
                      onChange={(e) => setCols(e.target.checked ? COLS.map((x) => x.id).filter((x) => x === c.id || cols.includes(x)) : cols.filter((x) => x !== c.id))} />
                    <span>{t(c.label === "%" ? "Avancement" : c.label)}</span>
                  </label>
                ))}
                <hr />
                <p className="mh">{t("Couleur des titres")}</p>
                {TINTS.map((x) => (
                  <label key={x.id} className="mcheck">
                    <input type="radio" name="tv-tint" checked={tint === x.id} onChange={() => setTint(x.id)} />
                    <span>{t(x.label)}</span>
                  </label>
                ))}
                <hr />
                <button type="button" onClick={() => setFolded([])}>{t("Tout déplier")}</button>
                <button type="button" onClick={() => setFolded(data.filter((n) => parents.has(n.id) && n.parent_id).map((n) => n.id))}>{t("Replier les tâches maîtres")}</button>
                {sort.key && <button type="button" onClick={() => setSort({ key: "", desc: false })}>{t("Revenir à l'ordre de la carte")}</button>}
              </div>
            )}
          </Menu>
        </span>
      </div>

      <div className="tv-scroll">
        <table className={`tasklist tv tint-${tint}`}>
          <thead>
            <tr>
              <th scope="col" className="c-check"><span className="sr-only">{t("Terminée")}</span></th>
              <HeadCell id="titre" label={t("Titre")} sort={sort} onSort={onHead} className="c-title" />
              {shown.map((c) => <HeadCell key={c.id} id={c.id as TreeSortKey} label={t(c.label)} tip={t(c.tip)} sort={sort} onSort={onHead} className={`c-${c.id}`} />)}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={shown.length + 2} className="note">{t("Aucune tâche ne correspond au filtre.")}</td></tr>}
            {rows.map((r) => {
              const n = r.node, p = prog.get(n.id), isParent = parents.has(n.id);
              const closed = folded.includes(n.id) && !filtered;
              const br = branch.get(n.id) ?? -1;
              const cls = [
                `s-${n.status}`, `k-${n.kind}`, isParent ? "parent" : "", r.hit ? "" : "ctx", selected === n.id ? "sel" : "",
                br >= 0 ? `br-${br % 8}` : "br-c", n.moscow ? `p-${n.moscow}` : "",
              ].filter(Boolean).join(" ");
              const late = isLate(n);
              const own = tinted.get(n.id) ?? null, tp = tintProps(own, "tinted-row");
              return (
                <Fragment key={n.id}>
                <tr onClick={() => onSelect(n.id)} aria-selected={selected === n.id} {...move.rowProps(n.id)} style={tp.style}
                  className={`${cls}${move.rowProps(n.id).className ? ` ${move.rowProps(n.id).className}` : ""}${tp.className ? ` ${tp.className}` : ""}`}>
                  <td className="c-check">
                    <input type="checkbox" checked={n.status === "termine"} disabled={!canStatus}
                      aria-label={n.status === "termine" ? t("Rouvrir « {title} »", { title: n.title }) : t("Terminer « {title} »", { title: n.title })}
                      onClick={(e) => e.stopPropagation()}
                      onChange={(e) => actions.onStatus(n.id, e.target.checked ? "termine" : "a_faire")} />
                  </td>
                  <th scope="row" className="c-title">
                    <span className="tv-title" style={{ ["--lvl" as string]: r.depth }}>
                      {canMove && <Grip />}
                      {isParent ? (
                        <button type="button" className="fold" aria-expanded={!closed} disabled={filtered}
                          aria-label={closed ? t("Déplier « {title} »", { title: n.title }) : t("Replier « {title} »", { title: n.title })}
                          onClick={(e) => { e.stopPropagation(); toggleFold(n.id); }}>
                          <span className={`chev${closed ? "" : " down"}`}><Icon name="caret" size={12} /></span>
                        </button>
                      ) : <span className="fold" aria-hidden="true" />}
                      <span onClick={(e) => e.stopPropagation()}>
                        <ColorButton value={n.color} inherited={own?.color} used={used} title={n.title} canEdit={canEdit}
                          onPick={(color) => actions.onPatch(n.id, { color })} />
                      </span>
                      {n.kind === "phase" && <span className="kindmark folder" title={t("Phase")} aria-hidden="true"><Icon name="folder" size={14} /></span>}
                      {n.kind === "jalon" && <span className="kindmark" title={t("Jalon")} aria-hidden="true">◆</span>}
                      <button type="button" className="tv-name" onClick={(e) => { e.stopPropagation(); onSelect(n.id); }}
                        title={closed && r.kids ? t("{title} ({n} sous-tâches repliées)", { title: n.title, n: r.kids }) : n.title}>
                        {n.title}
                      </button>
                      {n.is_key_point && <span className="keytag" title={t("Point clé")}>★</span>}
                      {closed && r.kids > 0 && <span className="seccount">{r.kids}</span>}
                      <ChecklistChip node={n} display={checklists} />
                      <AcceptanceBadge acc={n.acceptance} compact />
                      <MoveButtons node={n} data={data} move={move} />
                    </span>
                  </th>
                  {shown.map((c) => {
                    switch (c.id) {
                      case "id": return <td key={c.id} className="c-id num">{ids.get(n.id)}</td>;
                      case "prio": return (
                        <td key={c.id} className="c-prio" onClick={(e) => e.stopPropagation()}>
                          <PrioCell value={n.moscow ?? null} canEdit={canEdit} title={n.title} onSave={(moscow) => actions.onPatch(n.id, { moscow })} />
                        </td>
                      );
                      case "pct": return <td key={c.id} className={`c-pct num${p?.pct === 100 ? " full" : ""}`}>{p ? `${p.pct} %` : ""}</td>;
                      case "est": return (
                        <td key={c.id} className="c-est num" onClick={(e) => e.stopPropagation()}>
                          {isParent || !canEdit
                            ? <span className={n.duration_min === null && !isParent ? "muted" : undefined}>{fmtMin(est.get(n.id))}</span>
                            : <DurationCell value={n.duration_min} title={n.title} onSave={(duration_min) => actions.onPatch(n.id, { duration_min })} />}
                        </td>
                      );
                      case "passe": return <td key={c.id} className="c-passe num">{fmtMin(spent.get(n.id))}</td>;
                      case "debut": return <td key={c.id} className="c-debut num">{n.start_at ? fmtDateTime(n.start_at, short) : ""}</td>;
                      case "echeance": return (
                        <td key={c.id} className={`c-echeance num${late ? " late" : ""}`} onClick={(e) => e.stopPropagation()}>
                          {canEdit
                            ? <DueCell value={n.due_at} title={n.title} onSave={(due_at) => actions.onPatch(n.id, { due_at })} />
                            : n.due_at ? fmtDateTime(n.due_at, short) : ""}
                        </td>
                      );
                      case "personnes": {
                        const who = n.assignees.map((a) => ({ id: a.user_id, name: nameOf(a.user_id), lead: a.is_lead }));
                        return <td key={c.id} className="c-personnes"><Faces who={who} max={3} />{who.length === 1 && <span className="tv-who">{who[0].name}</span>}</td>;
                      }
                      case "statut": return (
                        <td key={c.id} className="c-statut" onClick={(e) => e.stopPropagation()}>
                          <StatusButton status={n.status} title={n.title} canStatus={canStatus} withLabel onPick={(s) => actions.onStatus(n.id, s)} />
                        </td>
                      );
                    }
                  })}
                </tr>
                <ChecklistRow node={n} span={shown.length + 2} depth={r.depth} canCheck={canStatus} display={checklists} />
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="tv-status" role="status">
        <span>{t("{n} / {total} tâches affichées", { n: hits.length, total: data.length })}</span>
        <span>{t("{n} terminée(s)", { n: done })}</span>
        <span title={t("Durée prévue des tâches affichées")}>{t("Prévu : {d}", { d: fmtMin(sum(est)) || "0 min" })}</span>
        {selected && ids.has(selected) && <span>{t("Sélection : n° {id}", { id: ids.get(selected)! })}</span>}
        {sort.key && canEdit && <span>{t("Trié par colonne : revenez à l'ordre de la carte pour déplacer les tâches")}</span>}
        {sort.key && !canEdit && <span>{t("Trié par colonne")}</span>}
        {canMove && <span>{t("Glisser une ligne ou Alt + flèches pour la déplacer")}</span>}
      </p>
    </div>
  );
}

const fmtMin = (m: number | null | undefined) => (m === null || m === undefined ? "" : fmtDuration(m));

function HeadCell({ id, label, tip, sort, onSort, className }: {
  id: TreeSortKey; label: string; tip?: string; sort: { key: TreeSortKey; desc: boolean }; onSort: (k: TreeSortKey) => void; className: string;
}) {
  const on = sort.key === id;
  return (
    <th scope="col" className={className} aria-sort={on ? (sort.desc ? "descending" : "ascending") : "none"} title={tip}>
      <button type="button" className="th-sort" onClick={() => onSort(id)}>
        {label}{on && <span aria-hidden="true">{sort.desc ? " ▼" : " ▲"}</span>}
      </button>
    </th>
  );
}

/** Carré de priorité numéroté ; un clic ouvre la liste quand on a le droit de modifier. */
function PrioCell({ value, canEdit, title, onSave }: { value: Moscow | null; canEdit: boolean; title: string; onSave: (v: Moscow | null) => void }) {
  const square = value ? <span className={`prioq p-${value}`} title={t(PRIORITY_LABEL[value])}>{PRIO_NUM[value]}</span> : null;
  if (!canEdit) return square;
  return (
    <label className="priosel">
      {square ?? <span className="prioq none" aria-hidden="true">–</span>}
      <select value={value ?? ""} aria-label={t("Priorité de « {title} »", { title })}
        onChange={(e) => onSave((e.target.value || null) as Moscow | null)}>
        <option value="">{t("Sans priorité")}</option>
        {PRIORITIES.map((p) => <option key={p} value={p}>{PRIO_NUM[p]} · {t(PRIORITY_LABEL[p])}</option>)}
      </select>
    </label>
  );
}

/** Échéance : la date en clair, un clic ouvre la saisie ; Entrée ou sortie du champ enregistre, Échap annule. */
function DueCell({ value, title, onSave }: { value: string | null; title: string; onSave: (v: string | null) => void }) {
  const [edit, setEdit] = useState<string | null>(null);
  if (edit === null) {
    return (
      <button type="button" className={`cellbtn${value ? "" : " muted"}`} onClick={() => setEdit(toLocalInput(value))}
        aria-label={t("Échéance de « {title} »", { title })}>
        {value ? fmtDateTime(value, short) : "—"}
      </button>
    );
  }
  const commit = () => {
    const v = fromLocalInput(edit);
    if (v !== value && !(v && value && Date.parse(v) === Date.parse(value))) onSave(v);
    setEdit(null);
  };
  return (
    <input autoFocus type="datetime-local" className="tv-date" value={edit} aria-label={t("Échéance de « {title} »", { title })}
      onChange={(e) => setEdit(e.target.value)} onBlur={commit}
      onKeyDown={(e: KeyboardEvent<HTMLInputElement>) => { if (e.key === "Enter") commit(); if (e.key === "Escape") setEdit(null); }} />
  );
}

/** Durée prévue modifiable sur place : « 1h30 », « 90 », « 2 h »… Entrée valide, Échap annule. */
function DurationCell({ value, title, onSave }: { value: number | null; title: string; onSave: (v: number | null) => void }) {
  const [edit, setEdit] = useState<string | null>(null);
  const [bad, setBad] = useState(false);
  if (edit === null) {
    return (
      <button type="button" className={`cellbtn${value === null ? " muted" : ""}`} onClick={() => { setEdit(value === null ? "" : fmtDuration(value)); setBad(false); }}
        aria-label={t("Durée prévue de « {title} » : {d}", { title, d: value === null ? t("non renseignée") : fmtDuration(value) })}>
        {value === null ? "—" : fmtDuration(value)}
      </button>
    );
  }
  const commit = () => {
    const v = edit.trim();
    if (!v) { onSave(null); setEdit(null); return; }
    const m = parseDuration(v);
    if (m === null) { setBad(true); return; }
    if (m !== value) onSave(m);
    setEdit(null);
  };
  return (
    <input autoFocus className={`tv-dur${bad ? " bad" : ""}`} value={edit} aria-invalid={bad} aria-label={t("Durée prévue de « {title} »", { title })}
      placeholder={t("1h30")} onChange={(e) => { setEdit(e.target.value); setBad(false); }} onBlur={commit}
      onKeyDown={(e: KeyboardEvent<HTMLInputElement>) => { if (e.key === "Enter") commit(); if (e.key === "Escape") setEdit(null); }} />
  );
}
