// Vue Liste : les tâches de la carte en tableau, une section par phase.
//
// Chaque ligne se modifie sur place : la coche ronde termine la tâche, un clic sur le nom le
// renomme, les cellules Personnes, Échéance et Priorité ouvrent un petit choix. Les sous-tâches
// restent repliées derrière leur tâche (la flèche et le compteur les ouvrent). On peut ajouter
// une tâche en bas de chaque section et une sous-tâche sous chaque tâche ouverte.
// Tri, regroupement et colonnes affichées sont des choix de chacun, gardés par le navigateur.
import { type FormEvent, Fragment, type KeyboardEvent, type ReactNode, useMemo, useState } from "react";
import { type Kind, type Moscow, type NodeChanges, type PlanNode, STATUS_LABEL, type Status } from "../../api";
import { ChecklistChip, type ChecklistDisplayApi, ChecklistRow, ChecklistSwitch, useChecklistDisplay } from "../../components/ChecklistBlock";
import { Icon, type IconName } from "../../components/Icon";
import { Popover, usePop } from "../../components/Popover";
import { ProgressRing } from "../../components/ProgressRing";
import { StatusButton } from "../../components/StatusButton";
import { fromLocalInput, toLocalInput } from "../../duration";
import { fmtDateTime, t } from "../../i18n";
import { isLate, type Progress } from "../../progress";
import {
  type Bucket, type Filter, isFiltered, isListGroup, isListSort, type ListGroup, listSections, type ListSort, LOOSE_KEY,
  NOBODY_KEY, PRIORITIES, type Row,
} from "../../workViews";
import { Faces, PRIORITY_LABEL, useStored } from "./shared";
import { useExportScope } from "../../components/ExportMenu";
import { exportColumns, LIST_TO_EXPORT, uniqueIds } from "../../exportScope";
import { Grip, MoveButtons, type MoveFn, type TreeMove, useTreeMove } from "./treeMove";
import { AcceptanceBadge } from "../../components/Acceptance";
import { ColorButton, tintProps } from "../../components/ColorPicker";
import { type Tint, tints, usedColors } from "../../colors";

/** Colonnes qu'on peut afficher en plus du nom, dans l'ordre du tableau. */
type Col = "personnes" | "echeance" | "priorite" | "statut" | "debut" | "avancement" | "checklist";
const COLS: { id: Col; label: string }[] = [
  { id: "personnes", label: "Intervenants" },
  { id: "echeance", label: "Échéance" },
  { id: "priorite", label: "Priorité" },
  { id: "statut", label: "Statut" },
  { id: "debut", label: "Début" },
  { id: "avancement", label: "Avancement" },
  { id: "checklist", label: "Check-list" },
];
const DEFAULT_COLS: Col[] = ["personnes", "echeance", "priorite"];
const isCols = (v: unknown): v is Col[] => Array.isArray(v) && v.every((x) => COLS.some((c) => c.id === x));
const isIds = (v: unknown): v is string[] => Array.isArray(v) && v.every((x) => typeof x === "string");

const GROUP_LABEL: Record<ListGroup, string> = { phase: "Phase", personne: "Intervenant", statut: "Statut", priorite: "Priorité", echeance: "Échéance" };
const SORT_LABEL: Record<ListSort, string> = { carte: "Ordre de la carte", echeance: "Échéance", priorite: "Priorité", nom: "Nom", statut: "Statut" };
const BUCKET_LABEL: Record<Bucket, string> = {
  retard: "En retard", aujourdhui: "Aujourd'hui", semaine: "Cette semaine", plus_tard: "Plus tard", sans_date: "Sans date", termine: "Terminées",
};
const short = { day: "numeric", month: "short" } as const;

export interface ListActions {
  onStatus: (id: string, s: Status) => void;
  onPatch: (id: string, changes: NodeChanges) => void;
  onAssign: (id: string, person: string, on: boolean) => void;
  onAdd: (parent: string | null, title: string, kind: Kind) => Promise<unknown>;
  /** Reclasser : absent, les lignes ne se déplacent pas. */
  onMove?: MoveFn;
}

export function ListView({ projectId, data, prog, filter, nameOf, people, selected, onSelect, canEdit, canStatus, actions }: {
  projectId: string; data: PlanNode[]; prog: Map<string, Progress>; filter: Filter; nameOf: (id: string) => string;
  people: { id: string; name: string }[]; selected: string | null; onSelect: (id: string) => void;
  canEdit: boolean; canStatus: boolean; actions: ListActions;
}) {
  const [group, setGroup] = useStored<ListGroup>("mm.liste.groupe", "phase", isListGroup);
  const [sort, setSort] = useStored<ListSort>("mm.liste.tri", "carte", isListSort);
  const [cols, setCols] = useStored<Col[]>("mm.liste.colonnes", DEFAULT_COLS, isCols);
  const [folded, setFolded] = useStored<string[]>(`mm.liste.replies.${projectId}`, [], isIds);
  const [opened, setOpened] = useStored<string[]>(`mm.liste.ouverts.${projectId}`, [], isIds);
  const checklists = useChecklistDisplay(projectId);
  const open = useMemo(() => new Set(opened), [opened]);
  const closedSecs = useMemo(() => new Set(folded), [folded]);
  const [adding, setAdding] = useState<string | null>(null);
  const filtered = isFiltered(filter);
  // Reclasser à la main n'a de sens que rangé par phase, dans l'ordre de la carte.
  const move = useTreeMove({
    data, canMove: canEdit && !!actions.onMove && group === "phase" && sort === "carte", selected,
    onMove: (id, to, label) => actions.onMove?.(id, to, label),
    onOpen: (id) => { if (!opened.includes(id)) setOpened([...opened, id]); },
  });

  const peopleKey = people.map((p) => p.id).join(",");
  const sections = useMemo(
    () => listSections(data, { group, sort, filter, open, people: peopleKey.split(",") }),
    [data, group, sort, filter, open, peopleKey],
  );
  // Export : les lignes du filtre dans l'ordre de la liste, sous-tâches comprises même repliées.
  const everything = useMemo(
    () => listSections(data, { group, sort, filter, open: new Set(data.map((n) => n.id)), people: peopleKey.split(",") }),
    [data, group, sort, filter, peopleKey],
  );
  useExportScope({
    view: "liste", ids: uniqueIds(everything.flatMap((sec) => sec.rows.map((r) => r.node.id))),
    filtered: filtered || sort !== "carte" || group !== "phase",
    columns: exportColumns(cols, LIST_TO_EXPORT, ["title", "phase"]),
  });
  const shown = COLS.filter((c) => cols.includes(c.id));
  const span = shown.length + 2;
  const tinted = useMemo(() => tints(data), [data]);
  const used = useMemo(() => usedColors(data), [data]);
  const toggleOpen = (id: string) => setOpened(open.has(id) ? opened.filter((x) => x !== id) : [...opened, id]);
  const openTask = (id: string) => { if (!open.has(id)) setOpened([...opened, id]); };
  const toggleSec = (key: string) => setFolded(closedSecs.has(key) ? folded.filter((x) => x !== key) : [...folded, key]);
  const expandAll = () => { setOpened(data.map((n) => n.id)); setFolded([]); };
  const collapseAll = () => setOpened([]);

  const secLabel = (key: string, node: PlanNode | null): string => {
    if (node) return node.title;
    if (key === LOOSE_KEY) return t("Hors phase");
    if (group === "personne") return key === NOBODY_KEY ? t("Sans intervenant") : nameOf(key);
    if (group === "statut") return STATUS_LABEL[key as Status] ?? key;
    if (group === "priorite") return key === "none" ? t("Sans priorité") : t(PRIORITY_LABEL[key as Moscow]);
    if (group === "echeance") return t(BUCKET_LABEL[key as Bucket]);
    return key;
  };
  const byId = useMemo(() => new Map(data.map((n) => [n.id, n])), [data]);
  const pathOf = (n: PlanNode) => {
    const out: string[] = [];
    for (let p = n.parent_id ? byId.get(n.parent_id) : undefined; p && out.length < 6; p = p.parent_id ? byId.get(p.parent_id) : undefined) out.unshift(p.title);
    return out.join(" › ");
  };
  const firstSection = sections.find((s) => s.node)?.key ?? null;
  // Une carte qui a un centre (le nom de l'intervention) range ses phases dessous : on y ajoute aussi.
  const phaseParent = sections.find((s) => s.node)?.node?.parent_id ?? null;

  if (!data.length) {
    return (
      <div className="card workview empty">
        <p>{t("La carte est vide. Commencez par une première phase.")}</p>
        {canEdit && <AddLine kind="phase" onAdd={(title) => actions.onAdd(null, title, "phase")} onCancel={() => undefined} />}
      </div>
    );
  }

  return (
    <div className="card workview listview">
      <div className="lv-bar" role="toolbar" aria-label={t("Outils de la liste")}>
        {canEdit && group === "phase" && (
          <span className="split">
            <button type="button" className="btn small" onClick={() => setAdding(firstSection ? `sec:${firstSection}` : "__phase__")}
              title={t("Ajouter une tâche dans la première section")}>
              <Icon name="plus" /><span>{t("Ajouter une tâche")}</span>
            </button>
            <Menu icon="more" label={t("Autres ajouts")} iconOnly>
              {(close) => (
                <div className="menu">
                  <button type="button" onClick={() => { close(); setAdding("__phase__"); }}>{t("Ajouter une phase")}</button>
                  <button type="button" onClick={() => { close(); setAdding(firstSection ? `jalon:${firstSection}` : "__phase__"); }}>{t("Ajouter un jalon")}</button>
                </div>
              )}
            </Menu>
          </span>
        )}
        <span className="grow" />
        <Menu icon="sort" label={t("Trier")} on={sort !== "carte"} value={sort !== "carte" ? t(SORT_LABEL[sort]) : undefined}>
          {(close) => (
            <div className="menu" role="radiogroup" aria-label={t("Trier")}>
              {(Object.keys(SORT_LABEL) as ListSort[]).map((s) => (
                <button key={s} type="button" role="radio" aria-checked={sort === s} onClick={() => { setSort(s); close(); }}>
                  <span className="tick">{sort === s && <Icon name="check" />}</span>{t(SORT_LABEL[s])}
                </button>
              ))}
            </div>
          )}
        </Menu>
        <Menu icon="group" label={t("Grouper")} on={group !== "phase"} value={group !== "phase" ? t(GROUP_LABEL[group]) : undefined}>
          {(close) => (
            <div className="menu" role="radiogroup" aria-label={t("Grouper")}>
              {(Object.keys(GROUP_LABEL) as ListGroup[]).map((g) => (
                <button key={g} type="button" role="radio" aria-checked={group === g} onClick={() => { setGroup(g); close(); }}>
                  <span className="tick">{group === g && <Icon name="check" />}</span>{t(GROUP_LABEL[g])}
                </button>
              ))}
              <p className="note small">{t("Hors phase, les tâches maîtres s'effacent : on voit les tâches qui se font vraiment.")}</p>
            </div>
          )}
        </Menu>
        <ChecklistSwitch display={checklists} />
        <Menu icon="columns" label={t("Options")}>
          {() => (
            <div className="menu">
              <p className="mh">{t("Colonnes")}</p>
              {COLS.map((c) => (
                <label key={c.id} className="mcheck">
                  <input type="checkbox" checked={cols.includes(c.id)}
                    onChange={(e) => setCols(e.target.checked ? COLS.map((x) => x.id).filter((x) => x === c.id || cols.includes(x)) : cols.filter((x) => x !== c.id))} />
                  <span>{t(c.label)}</span>
                </label>
              ))}
              <hr />
              <button type="button" onClick={expandAll}>{t("Tout déplier")}</button>
              <button type="button" onClick={collapseAll}>{t("Replier les sous-tâches")}</button>
            </div>
          )}
        </Menu>
      </div>

      <table className="tasklist lv">
        <thead>
          <tr>
            <th scope="col" className="c-title">{t("Nom")}</th>
            {shown.map((c) => <th key={c.id} scope="col" className={`c-${c.id}`}>{t(c.label)}</th>)}
            <th scope="col" className="c-plus">
              <Menu icon="plus" label={t("Ajouter une colonne")} iconOnly align="end">
                {(close) => {
                  const hidden = COLS.filter((c) => !cols.includes(c.id));
                  return (
                    <div className="menu">
                      {hidden.length === 0 && <p className="note small">{t("Toutes les colonnes sont affichées.")}</p>}
                      {hidden.map((c) => (
                        <button key={c.id} type="button" onClick={() => { setCols(COLS.map((x) => x.id).filter((x) => x === c.id || cols.includes(x))); close(); }}>
                          {t(c.label)}
                        </button>
                      ))}
                    </div>
                  );
                }}
              </Menu>
            </th>
          </tr>
        </thead>
        {sections.length === 0 && (
          <tbody><tr><td colSpan={span} className="note">{t("Aucune tâche ne correspond au filtre.")}</td></tr></tbody>
        )}
        {sections.map((sec) => {
          const closed = closedSecs.has(sec.key) && !filtered;
          const phase = sec.node;
          const p = phase ? prog.get(phase.id) : undefined;
          const label = secLabel(sec.key, phase);
          // Après la dernière sous-tâche d'une tâche ouverte : la ligne « Ajouter une sous-tâche ».
          const subAdd = new Map<number, Row<PlanNode>[]>();
          if (canEdit && group === "phase" && !filtered) {
            sec.rows.forEach((r, i) => {
              if (!(r.kids > 0 && open.has(r.node.id)) && adding !== `sub:${r.node.id}`) return;
              let end = i;
              while (end + 1 < sec.rows.length && sec.rows[end + 1].depth > r.depth) end++;
              subAdd.set(end, [...(subAdd.get(end) ?? []), r]);
            });
            for (const list of subAdd.values()) list.reverse();
          }
          return (
            <tbody key={sec.key} className={`lsec${closed ? " closed" : ""}`}>
              <tr {...(phase ? move.rowProps(phase.id) : {})} className={`sechead${phase && selected === phase.id ? " sel" : ""}${phase ? ` ${move.rowProps(phase.id).className}` : ""}${phase && tinted.get(phase.id) ? ` ${tintProps(tinted.get(phase.id), "tinted-row").className}` : ""}`}
                style={phase ? tintProps(tinted.get(phase.id), "tinted-row").style : undefined}>
                <td colSpan={span}>
                  <div className="secline">
                    <button type="button" className="fold big" aria-expanded={!closed} disabled={filtered}
                      aria-label={closed ? t("Déplier « {title} »", { title: label }) : t("Replier « {title} »", { title: label })}
                      onClick={() => toggleSec(sec.key)}>
                      <span className={`chev${closed ? "" : " down"}`}><Icon name="caret" size={14} /></span>
                    </button>
                    {phase && (
                      <ColorButton value={phase.color} inherited={tinted.get(phase.id)?.color} used={used} title={phase.title}
                        canEdit={canEdit} onPick={(color) => actions.onPatch(phase.id, { color })} />
                    )}
                    {phase ? (
                      <InlineTitle node={phase} canEdit={canEdit} className="sectitle" onSave={(title) => actions.onPatch(phase.id, { title })} />
                    ) : <h3 className="sectitle">{label}</h3>}
                    <span className="seccount" title={t("{done} terminée(s) sur {n}", { done: sec.done, n: sec.count })}>
                      {t("{done}/{n}", { done: sec.done, n: sec.count })}
                    </span>
                    {p && <ProgressRing pct={p.pct} state={p.state} size={18} label={t("{title} : {pct} % d'avancement", { title: label, pct: p.pct })} />}
                    {phase && <button type="button" className="link small details" onClick={() => onSelect(phase.id)}>{t("Détails")}</button>}
                    {phase && <MoveButtons node={phase} data={data} move={move} />}
                  </div>
                </td>
              </tr>
              {!closed && sec.rows.map((r, i) => (
                <Fragment key={r.node.id}>
                  <TaskRow row={r} cols={shown.map((c) => c.id)} prog={prog.get(r.node.id)} nameOf={nameOf} people={people}
                    path={group !== "phase" ? pathOf(r.node) : ""} selected={selected === r.node.id} open={open.has(r.node.id) || filtered}
                    canEdit={canEdit} canStatus={canStatus} actions={actions} onSelect={onSelect} onToggle={() => toggleOpen(r.node.id)} move={move} data={data}
                    onAddSub={group === "phase" && !filtered ? () => { openTask(r.node.id); setAdding(`sub:${r.node.id}`); } : undefined}
                    checklists={checklists} tint={tinted.get(r.node.id) ?? null} used={used} />
                  <ChecklistRow node={r.node} span={span} depth={r.depth} canCheck={canStatus} display={checklists} />
                  {(subAdd.get(i) ?? []).map((parent) => (
                    <tr key={`sub:${parent.node.id}`} className="addrow">
                      <td colSpan={span}>
                        <span className="indent" style={{ ["--lvl" as string]: parent.depth + 1 }}>
                          {adding === `sub:${parent.node.id}`
                            ? <AddLine kind="sub" onCancel={() => setAdding(null)} onAdd={(title) => actions.onAdd(parent.node.id, title, "tache")} />
                            : <button type="button" className="addlink" onClick={() => setAdding(`sub:${parent.node.id}`)}>{t("Ajouter une sous-tâche")}</button>}
                        </span>
                      </td>
                    </tr>
                  ))}
                </Fragment>
              ))}
              {!closed && canEdit && group === "phase" && !filtered && (
                <tr className="addrow">
                  <td colSpan={span}>
                    <span className="indent">
                      {adding === `sec:${sec.key}` || adding === `jalon:${sec.key}`
                        ? <AddLine kind={adding.startsWith("jalon:") ? "jalon" : "task"} onCancel={() => setAdding(null)}
                          onAdd={(title) => actions.onAdd(phase ? phase.id : (sec.rows.find((r) => r.depth === 0)?.node.parent_id ?? phaseParent), title,
                            adding.startsWith("jalon:") ? "jalon" : "tache")} />
                        : <button type="button" className="addlink" onClick={() => setAdding(`sec:${sec.key}`)}>{t("Ajouter une tâche")}</button>}
                    </span>
                  </td>
                </tr>
              )}
            </tbody>
          );
        })}
      </table>
      {canEdit && group === "phase" && !filtered && (
        <div className="addphase">
          {adding === "__phase__"
            ? <AddLine kind="phase" onCancel={() => setAdding(null)} onAdd={(title) => actions.onAdd(phaseParent, title, "phase")} />
            : <button type="button" className="addlink sec" onClick={() => setAdding("__phase__")}><Icon name="plus" /> {t("Ajouter une phase")}</button>}
        </div>
      )}
    </div>
  );
}

/** Une ligne de tâche : coche, nom modifiable, sous-tâches, puis les colonnes choisies. */
function TaskRow({ row, cols, prog, nameOf, people, path, selected, open, canEdit, canStatus, actions, onSelect, onToggle, onAddSub, move, data, checklists, tint, used }: {
  row: Row<PlanNode>; cols: Col[]; prog?: Progress; nameOf: (id: string) => string; people: { id: string; name: string }[];
  path: string; selected: boolean; open: boolean; canEdit: boolean; canStatus: boolean; actions: ListActions;
  onSelect: (id: string) => void; onToggle: () => void; onAddSub?: () => void; move: TreeMove; data: PlanNode[];
  checklists: ChecklistDisplayApi; tint: Tint | null; used: string[];
}) {
  const tp = tintProps(tint, "tinted-row");
  const n = row.node;
  const done = n.status === "termine";
  const who = n.assignees.map((a) => ({ id: a.user_id, name: nameOf(a.user_id), lead: a.is_lead }));
  const cell = (c: Col): ReactNode => {
    switch (c) {
      case "personnes":
        return <PeopleCell node={n} who={who} people={people} canEdit={canEdit} onAssign={(p, on) => actions.onAssign(n.id, p, on)} />;
      case "echeance":
        return <DateCell node={n} field="due_at" canEdit={canEdit} onSave={(v) => actions.onPatch(n.id, { due_at: v })} />;
      case "debut":
        return <DateCell node={n} field="start_at" canEdit={canEdit} onSave={(v) => actions.onPatch(n.id, { start_at: v })} />;
      case "priorite":
        return <PriorityCell node={n} canEdit={canEdit} onSave={(v) => actions.onPatch(n.id, { moscow: v })} />;
      case "statut":
        return <StatusButton status={n.status} title={n.title} canStatus={canStatus} onPick={(s) => actions.onStatus(n.id, s)} withLabel />;
      case "avancement":
        return prog ? (
          <span className="pctcell">
            <ProgressRing pct={prog.pct} state={prog.state} size={20} label={t("{title} : {pct} % d'avancement", { title: n.title, pct: prog.pct })} />
            <span>{t("{pct} %", { pct: prog.pct })}</span>
          </span>
        ) : null;
      case "checklist":
        return <ChecklistChip node={n} display={checklists} />;
    }
  };
  return (
    <tr {...move.rowProps(n.id)} className={`lrow${selected ? " sel" : ""} s-${n.status} ${move.rowProps(n.id).className} ${tp.className}`} style={tp.style} aria-selected={selected}>
      <td className="c-title">
        <span className="indent" style={{ ["--lvl" as string]: row.depth }}>
          {move.canMove && <Grip />}
          {row.kids > 0 ? (
            <button type="button" className="fold" aria-expanded={open}
              aria-label={open ? t("Replier « {title} »", { title: n.title }) : t("Déplier « {title} »", { title: n.title })} onClick={onToggle}>
              <span className={`chev${open ? " down" : ""}`}><Icon name="caret" size={12} /></span>
            </button>
          ) : <span className="fold" aria-hidden="true" />}
          <button type="button" className={`roundcheck${done ? " on" : ""}${n.status === "bloque" ? " blocked" : ""}`} disabled={!canStatus}
            aria-pressed={done}
            aria-label={done ? t("Rouvrir « {title} »", { title: n.title }) : t("Marquer « {title} » terminée", { title: n.title })}
            title={done ? t("Rouvrir la tâche") : n.status === "bloque" ? t("Bloquée : cliquer pour la marquer terminée") : t("Marquer terminée")}
            onClick={() => actions.onStatus(n.id, done ? "a_faire" : "termine")}>
            <Icon name="check" size={12} />
          </button>
          <ColorButton value={n.color} inherited={tint?.color} used={used} title={n.title} canEdit={canEdit}
            onPick={(color) => actions.onPatch(n.id, { color })} />
          {n.kind === "jalon" && <span className="mk" title={t("Jalon")}>◆</span>}
          {n.is_key_point && <span className="mk key" title={t("Point clé")}>★</span>}
          <InlineTitle node={n} canEdit={canEdit} className="rowtitle" onSave={(title) => actions.onPatch(n.id, { title })}
            onOpen={() => onSelect(n.id)} />
          {row.kids > 0 && (
            <button type="button" className="subcount" onClick={onToggle} title={t("{n} sous-tâche(s)", { n: row.kids })}
              aria-label={t("{n} sous-tâche(s)", { n: row.kids })}>
              {row.kids}<Icon name="subtasks" size={13} />
            </button>
          )}
          {!cols.includes("checklist") && <ChecklistChip node={n} display={checklists} />}
          <AcceptanceBadge acc={n.acceptance} compact />
          {path && <span className="rowpath" title={path}>{path}</span>}
          <span className="rowtools">
            <MoveButtons node={n} data={data} move={move} />
            {canEdit && onAddSub && (
              <button type="button" className="ghosticon" onClick={onAddSub} title={t("Ajouter une sous-tâche")} aria-label={t("Ajouter une sous-tâche à « {title} »", { title: n.title })}>
                <Icon name="subtasks" size={14} />
              </button>
            )}
            <button type="button" className="detailsbtn" onClick={() => onSelect(n.id)} title={t("Ouvrir le détail de « {title} »", { title: n.title })}>
              {t("Détails")}<Icon name="caret" size={12} />
            </button>
          </span>
        </span>
      </td>
      {cols.map((c) => <td key={c} className={`c-${c}`}>{cell(c)}</td>)}
      <td className="c-plus" />
    </tr>
  );
}

/** Nom qu'on modifie en cliquant dessus (Entrée enregistre, Échap annule). Sans droit : ouvre le détail. */
function InlineTitle({ node, canEdit, className, onSave, onOpen }: {
  node: PlanNode; canEdit: boolean; className: string; onSave: (title: string) => void; onOpen?: () => void;
}) {
  const [edit, setEdit] = useState<string | null>(null);
  const done = () => {
    const v = (edit ?? "").trim();
    setEdit(null);
    if (v && v !== node.title) onSave(v);
  };
  if (edit !== null) {
    return (
      <input className={`${className} editing`} autoFocus value={edit} maxLength={200} aria-label={t("Nom de la tâche")}
        onChange={(e) => setEdit(e.target.value)} onBlur={done}
        onKeyDown={(e: KeyboardEvent<HTMLInputElement>) => {
          e.stopPropagation();
          if (e.key === "Enter") { e.preventDefault(); done(); }
          if (e.key === "Escape") { e.preventDefault(); setEdit(null); }
        }} />
    );
  }
  return (
    <button type="button" className={className} title={canEdit ? t("Cliquer pour renommer") : t("Ouvrir le détail de « {title} »", { title: node.title })}
      onClick={() => (canEdit ? setEdit(node.title) : onOpen?.())}>
      {node.title}
    </button>
  );
}

function PeopleCell({ node, who, people, canEdit, onAssign }: {
  node: PlanNode; who: { id: string; name: string; lead: boolean }[]; people: { id: string; name: string }[];
  canEdit: boolean; onAssign: (person: string, on: boolean) => void;
}) {
  const [at, toggle, close] = usePop();
  const [q, setQ] = useState("");
  const list = people.filter((p) => p.name.toLowerCase().includes(q.trim().toLowerCase()));
  const content = who.length ? <Faces who={who} /> : <span className="ph" aria-hidden="true"><Icon name="user" size={14} /></span>;
  if (!canEdit) return content;
  return (
    <>
      <button type="button" className="cellbtn" onClick={toggle} aria-haspopup="dialog" aria-expanded={!!at}
        aria-label={who.length ? t("Intervenants de « {title} » : {names}", { title: node.title, names: who.map((w) => w.name).join(", ") })
          : t("Affecter un intervenant à « {title} »", { title: node.title })}>
        {content}
      </button>
      {at && (
        <Popover anchor={at} onClose={close} label={t("Intervenants de « {title} »", { title: node.title })} className="peoplepop">
          <input type="search" autoFocus value={q} placeholder={t("Chercher un intervenant")} aria-label={t("Chercher un intervenant")}
            onChange={(e) => setQ(e.target.value)} />
          <div className="menu scroll">
            {list.map((p) => {
              const on = node.assignees.some((a) => a.user_id === p.id);
              return (
                <label key={p.id} className="mcheck">
                  <input type="checkbox" checked={on} onChange={() => onAssign(p.id, !on)} />
                  <span>{p.name}</span>
                </label>
              );
            })}
            {list.length === 0 && <p className="note small">{t("Personne ne correspond.")}</p>}
          </div>
        </Popover>
      )}
    </>
  );
}

function DateCell({ node, field, canEdit, onSave }: {
  node: PlanNode; field: "due_at" | "start_at"; canEdit: boolean; onSave: (v: string | null) => void;
}) {
  const [at, toggle, close] = usePop();
  const value = node[field];
  const late = field === "due_at" && isLate(node);
  const text = value ? fmtDateTime(value, { ...short, hour: "2-digit", minute: "2-digit" }) : "";
  const content = value
    ? <time className={`due${late ? " late" : ""}`} dateTime={value}>{text}</time>
    : <span className="ph" aria-hidden="true"><Icon name="calendar" size={14} /></span>;
  if (!canEdit) return content;
  const quick = (days: number) => {
    const d = new Date();
    d.setDate(d.getDate() + days);
    d.setHours(17, 0, 0, 0);
    onSave(d.toISOString());
    close();
  };
  const label = field === "due_at" ? t("Échéance de « {title} »", { title: node.title }) : t("Début de « {title} »", { title: node.title });
  return (
    <>
      <button type="button" className="cellbtn" onClick={toggle} aria-haspopup="dialog" aria-expanded={!!at}
        aria-label={value ? `${label} : ${text}` : label}>
        {content}
      </button>
      {at && (
        <Popover anchor={at} onClose={close} label={label} className="datepop">
          <input type="datetime-local" autoFocus defaultValue={toLocalInput(value)} aria-label={label}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); onSave(fromLocalInput(e.currentTarget.value)); close(); } }}
            onBlur={(e) => { const v = fromLocalInput(e.currentTarget.value); if (v !== value && e.currentTarget.value) onSave(v); }} />
          <div className="quick">
            <button type="button" className="btn ghost small" onClick={() => quick(0)}>{t("Aujourd'hui")}</button>
            <button type="button" className="btn ghost small" onClick={() => quick(1)}>{t("Demain")}</button>
            <button type="button" className="btn ghost small" onClick={() => quick(7)}>{t("Dans une semaine")}</button>
            {value && <button type="button" className="link small" onClick={() => { onSave(null); close(); }}>{t("Retirer la date")}</button>}
          </div>
        </Popover>
      )}
    </>
  );
}

function PriorityCell({ node, canEdit, onSave }: { node: PlanNode; canEdit: boolean; onSave: (v: Moscow | null) => void }) {
  const [at, toggle, close] = usePop();
  const p = node.moscow ?? null;
  const pill = p ? <span className={`prio p-${p}`}>{t(PRIORITY_LABEL[p])}</span> : null;
  if (!canEdit) return pill;
  return (
    <>
      <button type="button" className="cellbtn" onClick={toggle} aria-haspopup="dialog" aria-expanded={!!at}
        aria-label={p ? t("Priorité de « {title} » : {p}", { title: node.title, p: t(PRIORITY_LABEL[p]) }) : t("Choisir la priorité de « {title} »", { title: node.title })}>
        {pill ?? <span className="ph blank" aria-hidden="true" />}
      </button>
      {at && (
        <Popover anchor={at} onClose={close} label={t("Priorité de « {title} »", { title: node.title })}>
          <div className="menu">
            {PRIORITIES.map((x) => (
              <button key={x} type="button" aria-pressed={p === x} onClick={() => { close(); if (p !== x) onSave(x); }}>
                <span className={`prio p-${x}`}>{t(PRIORITY_LABEL[x])}</span>
              </button>
            ))}
            {p && <button type="button" onClick={() => { close(); onSave(null); }}>{t("Sans priorité")}</button>}
          </div>
        </Popover>
      )}
    </>
  );
}

/** Bouton de la barre de la liste qui ouvre un petit menu. */
export function Menu({ icon, label, children, iconOnly = false, on = false, value, align = "start" }: {
  icon: IconName; label: string; children: (close: () => void) => ReactNode; iconOnly?: boolean; on?: boolean; value?: string; align?: "start" | "end";
}) {
  const [at, toggle, close] = usePop();
  return (
    <>
      <button type="button" className={`btn ghost small tb${on || at ? " on" : ""}${iconOnly ? " iconly" : ""}`} onClick={toggle}
        aria-haspopup="dialog" aria-expanded={!!at} aria-label={value ? `${label} : ${value}` : label} title={label}>
        <Icon name={icon} />{!iconOnly && <span className="lbl">{value ? `${label} : ${value}` : label}</span>}
      </button>
      {at && <Popover anchor={at} onClose={close} label={label} align={align}>{children(close)}</Popover>}
    </>
  );
}

/** Saisie rapide : Entrée ajoute et laisse le champ ouvert pour la suivante, Échap ferme. */
function AddLine({ onAdd, onCancel, kind }: { onAdd: (title: string) => Promise<unknown>; onCancel: () => void; kind: "task" | "sub" | "phase" | "jalon" }) {
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const label = kind === "phase" ? t("Nom de la phase") : kind === "jalon" ? t("Nom du jalon") : kind === "sub" ? t("Nom de la sous-tâche") : t("Nom de la tâche");
  async function submit(e: FormEvent) {
    e.preventDefault();
    const v = title.trim();
    if (!v) return;
    setBusy(true);
    try { await onAdd(v); setTitle(""); } finally { setBusy(false); }
  }
  return (
    <form className="addtask" onSubmit={submit}>
      <span className="roundcheck ghost" aria-hidden="true"><Icon name="check" size={12} /></span>
      <input autoFocus value={title} maxLength={200} disabled={busy} onChange={(e) => setTitle(e.target.value)}
        onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Escape") onCancel(); }}
        onBlur={() => { if (!title.trim()) onCancel(); }}
        placeholder={t("{label}, puis Entrée", { label })} aria-label={label} />
    </form>
  );
}
