// Vue Liste : toutes les tâches de la carte en lignes, rangées par phase, avec les sous-tâches
// en retrait. Les phases se replient comme des sections ; on ajoute une tâche en bas de chacune.
import { type FormEvent, useMemo, useState } from "react";
import type { PlanNode, Status } from "../../api";
import { ProgressRing } from "../../components/ProgressRing";
import { StatusButton } from "../../components/StatusButton";
import { fmtDateTime, t } from "../../i18n";
import type { Progress } from "../../progress";
import { type Filter, filterRows, hideCollapsed, isFiltered, treeOrder } from "../../workViews";
import { Due, Faces, useStored } from "./shared";

const isIds = (v: unknown): v is string[] => Array.isArray(v) && v.every((x) => typeof x === "string");

export function ListView({ projectId, data, prog, filter, nameOf, selected, onSelect, canEdit, canStatus, onStatus, onAdd }: {
  projectId: string; data: PlanNode[]; prog: Map<string, Progress>; filter: Filter; nameOf: (id: string) => string;
  selected: string | null; onSelect: (id: string) => void; canEdit: boolean; canStatus: boolean;
  onStatus: (id: string, s: Status) => void; onAdd: (parent: string | null, title: string) => Promise<unknown>;
}) {
  const [folded, setFolded] = useStored<string[]>(`mm.liste.replies.${projectId}`, [], isIds);
  const collapsed = useMemo(() => new Set(folded), [folded]);
  const all = useMemo(() => filterRows(treeOrder(data), filter), [data, filter]);
  // Avec un filtre, tout est déplié : on veut voir ce qui correspond.
  const rows = useMemo(() => (isFiltered(filter) ? all : hideCollapsed(all, collapsed)), [all, collapsed, filter]);
  const toggle = (id: string) => setFolded(collapsed.has(id) ? folded.filter((x) => x !== id) : [...folded, id]);
  const [adding, setAdding] = useState<string | null>(null);
  // Lignes de section : les phases, ou à défaut les tâches de premier niveau qui ont des enfants.
  const hasPhase = useMemo(() => data.some((n) => n.kind === "phase"), [data]);
  const isSection = (r: { node: PlanNode; depth: number; kids: number }) => (hasPhase ? r.node.kind === "phase" : r.depth === 0 && r.kids > 0);
  // Après la dernière ligne d'une section, une ligne pour y ajouter une tâche (la plus profonde d'abord).
  const addAfter = useMemo(() => {
    const out = new Map<number, string[]>();
    if (!canEdit || isFiltered(filter)) return out;
    rows.forEach((r, i) => {
      if (!isSection(r) || (collapsed.has(r.node.id) && r.kids > 0)) return;
      let end = i;
      while (end + 1 < rows.length && rows[end + 1].depth > r.depth) end++;
      out.set(end, [...(out.get(end) ?? []), r.node.id]);
    });
    for (const list of out.values()) list.reverse();
    return out;
  }, [rows, canEdit, filter, collapsed, hasPhase]); // eslint-disable-line react-hooks/exhaustive-deps
  const titleOf = (id: string) => data.find((x) => x.id === id)?.title ?? "";

  if (!data.length) return <div className="card workview empty"><p>{t("La carte est vide. Commencez par une première phase.")}</p></div>;
  return (
    <div className="card workview listview">
      <table className="tasklist">
        <thead>
          <tr>
            <th scope="col">{t("Tâche")}</th>
            <th scope="col" className="c-who">{t("Personnes")}</th>
            <th scope="col" className="c-date">{t("Début")}</th>
            <th scope="col" className="c-date">{t("Échéance")}</th>
            <th scope="col" className="c-pct">{t("Avancement")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && <tr><td colSpan={5} className="note">{t("Aucune tâche ne correspond au filtre.")}</td></tr>}
          {rows.map((r, i) => {
            const n = r.node, p = prog.get(n.id);
            const section = isSection(r);
            const who = n.assignees.map((a) => ({ id: a.user_id, name: nameOf(a.user_id), lead: a.is_lead }));
            return (
              <FragmentRows key={n.id}>
                <tr className={`${section ? "sec" : ""}${r.depth === 0 ? " top" : ""}${selected === n.id ? " sel" : ""} s-${n.status}`} aria-selected={selected === n.id}>
                  <td className="c-title">
                    <span className="indent" style={{ ["--lvl" as string]: r.depth }}>
                      {r.kids > 0 ? (
                        <button type="button" className="fold" aria-expanded={!collapsed.has(n.id) || isFiltered(filter)}
                          aria-label={collapsed.has(n.id) ? t("Déplier « {title} »", { title: n.title }) : t("Replier « {title} »", { title: n.title })}
                          onClick={() => toggle(n.id)} disabled={isFiltered(filter)}>{collapsed.has(n.id) && !isFiltered(filter) ? "▸" : "▾"}</button>
                      ) : <span className="fold" aria-hidden="true" />}
                      <StatusButton status={n.status} title={n.title} canStatus={canStatus} onPick={(s) => onStatus(n.id, s)} />
                      <button type="button" className="rowtitle" onClick={() => onSelect(n.id)} title={t("Ouvrir le détail de « {title} »", { title: n.title })}>
                        {n.kind === "jalon" && <span className="mk" title={t("Jalon")}>◆</span>}
                        {n.is_key_point && <span className="mk key" title={t("Point clé")}>★</span>}
                        {n.title}
                      </button>
                      {r.kids > 0 && <span className="kids">{t("{n} sous-tâche(s)", { n: r.kids })}</span>}
                      {n.checklist.length > 0 && (
                        <span className="pts" title={t("Check-list")}>☑ {n.checklist.filter((c) => c.is_done).length}/{n.checklist.length}</span>
                      )}
                    </span>
                  </td>
                  <td className="c-who"><Faces who={who} /></td>
                  <td className="c-date">{n.start_at ? fmtDateTime(n.start_at, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : ""}</td>
                  <td className="c-date"><Due node={n} /></td>
                  <td className="c-pct">
                    {p && <span className="pctcell"><ProgressRing pct={p.pct} state={p.state} size={22} label={t("{title} : {pct} % d'avancement", { title: n.title, pct: p.pct })} /><span>{t("{pct} %", { pct: p.pct })}</span></span>}
                  </td>
                </tr>
                {(addAfter.get(i) ?? []).map((sec) => (
                  <tr key={`add:${sec}`} className="addrow">
                    <td colSpan={5}>
                      <span className="indent" style={{ ["--lvl" as string]: (rows.find((x) => x.node.id === sec)?.depth ?? 0) + 1 }}>
                        {adding === sec
                          ? <AddTask onCancel={() => setAdding(null)} onAdd={(title) => onAdd(sec, title)} />
                          : <button type="button" className="link small addlink" onClick={() => setAdding(sec)}>
                            {t("+ Ajouter une tâche dans « {title} »", { title: titleOf(sec) })}</button>}
                      </span>
                    </td>
                  </tr>
                ))}
              </FragmentRows>
            );
          })}
        </tbody>
      </table>
      {canEdit && !isFiltered(filter) && (
        <div className="addphase">
          {adding === "__phase__"
            ? <AddTask phase onCancel={() => setAdding(null)} onAdd={(title) => onAdd(null, title)} />
            : <button type="button" className="btn ghost small" onClick={() => setAdding("__phase__")}>{t("+ Ajouter une phase")}</button>}
        </div>
      )}
    </div>
  );
}

const FragmentRows = ({ children }: { children: React.ReactNode }) => <>{children}</>;

/** Saisie rapide d'une tâche : Entrée ajoute et laisse le champ ouvert pour la suivante, Échap ferme. */
function AddTask({ onAdd, onCancel, phase = false }: { onAdd: (title: string) => Promise<unknown>; onCancel: () => void; phase?: boolean }) {
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    const v = title.trim();
    if (!v) return;
    setBusy(true);
    try { await onAdd(v); setTitle(""); } finally { setBusy(false); }
  }
  return (
    <form className="addtask" onSubmit={submit}>
      <input autoFocus value={title} maxLength={200} disabled={busy} onChange={(e) => setTitle(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") onCancel(); }}
        placeholder={phase ? t("Nom de la phase") : t("Nom de la tâche, puis Entrée")} aria-label={phase ? t("Nom de la phase") : t("Nom de la tâche")} />
      <button className="btn small" disabled={busy || !title.trim()}>{t("Ajouter")}</button>
      <button type="button" className="link small" onClick={onCancel}>{t("Fermer")}</button>
    </form>
  );
}
