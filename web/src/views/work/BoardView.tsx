// Vue Tableau : une colonne par statut, des couloirs facultatifs par personne ou par phase.
// Glisser une carte dans une autre colonne change son statut (une étape d'annulation, Ctrl+Z).
// Chaque colonne peut avoir une limite de tâches, la même pour toute l'équipe.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type DragEvent, useMemo, useState } from "react";
import { api, type BoardSettings, type PlanNode, STATUS_LABEL, type Status } from "../../api";
import { ChecklistBlock, ChecklistChip, ChecklistSwitch, useChecklistDisplay } from "../../components/ChecklistBlock";
import { StatusButton } from "../../components/StatusButton";
import { t } from "../../i18n";
import type { Progress } from "../../progress";
import {
  boardItems, boardLanes, type Filter, isLanes, type Lanes, matches, NOBODY_KEY, pathOf, STATUS_ORDER, treeOrder, wipState,
} from "../../workViews";
import { Due, Faces, PriorityPill, useStored } from "./shared";
import { useExportScope } from "../../components/ExportMenu";
import { AcceptanceBadge } from "../../components/Acceptance";
import { TintDot, tintProps } from "../../components/ColorPicker";
import { tints } from "../../colors";

const CARD = "application/x-mind-mapper-task";
/** Chemin court sur une carte : la racine commune à toutes les tâches n'apprend rien, on garde la fin. */
const shortPath = (path: string[]) => (path.length > 2 ? `… › ${path.slice(-2).join(" › ")}` : path.join(" › "));

export function BoardView({ projectId, data, prog, filter, nameOf, people, selected, onSelect, canEdit, canStatus, onStatus, onError }: {
  projectId: string; data: PlanNode[]; prog: Map<string, Progress>; filter: Filter; nameOf: (id: string) => string;
  people: string[]; selected: string | null; onSelect: (id: string) => void; canEdit: boolean; canStatus: boolean;
  onStatus: (id: string, s: Status) => void; onError: (e: Error) => void;
}) {
  const qc = useQueryClient();
  const checklists = useChecklistDisplay(projectId);
  const [lanes, setLanes] = useStored<Lanes>("mm.tableau.couloirs", "aucun", isLanes);
  const board = useQuery({ queryKey: ["board", projectId], queryFn: () => api.board(projectId) });
  const wip = board.data?.wip ?? {};
  const [editing, setEditing] = useState(false);
  const [dragId, setDragId] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);

  const byId = useMemo(() => new Map(data.map((n) => [n.id, n])), [data]);
  const tinted = useMemo(() => tints(data), [data]);
  const items = useMemo(() => boardItems(data).filter((n) => matches(n, filter)), [data, filter]);
  const treeIds = useMemo(() => treeOrder(data).map((r) => r.node.id), [data]);
  // Export : les cartes du tableau, colonne par colonne, dans l'ordre de la carte.
  useExportScope({
    view: "tableau", filtered: true,
    ids: [...items].sort((a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status)
      || treeIds.indexOf(a.id) - treeIds.indexOf(b.id)).map((n) => n.id),
    columns: ["wbs", "title", "phase", "status", "pct", "priority", "assignees", "due", "checklist"],
  });
  const grid = useMemo(() => boardLanes(items, data, lanes, lanes === "phase" ? treeIds : people), [items, data, lanes, people, treeIds]);
  // Le compte de chaque colonne porte sur tout le tableau (filtre compris), tous couloirs confondus.
  const totals = useMemo(() => {
    const c: Record<Status, number> = { a_faire: 0, en_cours: 0, bloque: 0, termine: 0 };
    for (const n of boardItems(data)) c[n.status] += 1;
    return c;
  }, [data]);

  const laneName = (key: string) => key === NOBODY_KEY ? (lanes === "phase" ? t("Hors phase") : t("Sans intervenant"))
    : lanes === "personne" ? nameOf(key) : byId.get(key)?.title ?? "?";

  function drop(e: DragEvent, status: Status) {
    e.preventDefault();
    setOver(null);
    const id = e.dataTransfer.getData(CARD) || dragId;
    setDragId(null);
    const n = id ? byId.get(id) : undefined;
    if (!n || n.status === status) return;
    const limit = wip[status];
    if (limit && totals[status] >= limit && !confirm(t("La colonne « {status} » est déjà à sa limite ({n}). La déplacer quand même ?", { status: STATUS_LABEL[status], n: limit }))) return;
    onStatus(n.id, status);
  }
  const accept = (e: DragEvent, key: string) => {
    if (!canStatus || !e.dataTransfer.types.includes(CARD)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (over !== key) setOver(key);
  };

  async function saveWip(next: BoardSettings) {
    try {
      const out = await api.saveBoard(projectId, next);
      qc.setQueryData(["board", projectId], out);
      setEditing(false);
    } catch (e) { onError(e as Error); }
  }

  return (
    <div className="card workview boardview">
      <div className="boardhead">
        <label className="lanesel">
          <span>{t("Couloirs")}</span>
          <select value={lanes} onChange={(e) => setLanes(e.target.value as Lanes)}>
            <option value="aucun">{t("Aucun")}</option>
            <option value="personne">{t("Par intervenant")}</option>
            <option value="phase">{t("Par phase")}</option>
          </select>
        </label>
        <span className="note small spacer">
          {canStatus ? t("Glissez une carte dans une autre colonne pour changer son statut (Ctrl+Z pour revenir).")
            : t("Lecture seule : votre rôle ne permet pas de changer les statuts.")}
        </span>
        <ChecklistSwitch display={checklists} />
        {canEdit && <button type="button" className={`btn ghost small${editing ? " on" : ""}`} aria-expanded={editing} onClick={() => setEditing((v) => !v)}
          title={t("Nombre maximum de tâches par colonne, pour toute l'équipe")}>{t("Limites des colonnes")}</button>}
      </div>
      {editing && <WipEditor wip={wip} onSave={saveWip} onCancel={() => setEditing(false)} />}
      <div className="board" role="grid" aria-label={t("Tableau des tâches par statut")}>
        <div className="brow bhead" role="row">
          {lanes !== "aucun" && <span className="lanecol" role="columnheader" />}
          {STATUS_ORDER.map((s) => {
            const state = wipState(totals[s], wip[s]);
            return (
              <div key={s} role="columnheader" className={`bcolhead s-${s} w-${state}`}>
                <i className={`dot s-${s}`} aria-hidden="true" />
                <span className="bname">{STATUS_LABEL[s]}</span>
                <span className="bcount" title={wip[s] ? t("{n} tâche(s) pour une limite de {max}", { n: totals[s], max: wip[s]! }) : t("{n} tâche(s)", { n: totals[s] })}>
                  {wip[s] ? `${totals[s]} / ${wip[s]}` : totals[s]}
                </span>
                {state === "depasse" && <span className="wipwarn">{t("limite dépassée")}</span>}
              </div>
            );
          })}
        </div>
        {grid.map((lane) => (
          <div key={lane.key || "tout"} className="brow" role="row">
            {lanes !== "aucun" && (
              <div className="lanecol" role="rowheader"><strong>{laneName(lane.key)}</strong><span className="note small">{t("{n} tâche(s)", { n: lane.count })}</span></div>
            )}
            {STATUS_ORDER.map((s) => {
              const key = `${lane.key}:${s}`;
              return (
                <div key={s} role="gridcell" className={`bcell s-${s}${over === key ? " over" : ""}`}
                  aria-label={lanes === "aucun" ? STATUS_LABEL[s] : `${laneName(lane.key)}, ${STATUS_LABEL[s]}`}
                  onDragOver={(e) => accept(e, key)} onDragEnter={(e) => accept(e, key)}
                  onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(null); }}
                  onDrop={(e) => drop(e, s)}>
                  {lane.cells[s].map((n) => {
                    const p = prog.get(n.id);
                    const path = pathOf(n.id, byId);
                    const tp = tintProps(tinted.get(n.id), "tinted-card");
                    return (
                      <article key={n.id} className={`bcard s-${n.status}${selected === n.id ? " sel" : ""}${dragId === n.id ? " lifting" : ""} ${tp.className}`}
                        style={tp.style}
                        draggable={canStatus} aria-grabbed={dragId === n.id}
                        onDragStart={(e) => { e.dataTransfer.setData(CARD, n.id); e.dataTransfer.effectAllowed = "move"; setDragId(n.id); }}
                        onDragEnd={() => { setDragId(null); setOver(null); }}>
                        <div className="bctop">
                          <StatusButton status={n.status} title={n.title} canStatus={canStatus} onPick={(st) => onStatus(n.id, st)} />
                          <button type="button" className="bctitle" onClick={() => onSelect(n.id)} title={t("Ouvrir le détail de « {title} »", { title: n.title })}>
                            <TintDot tint={tinted.get(n.id)} />
                            {n.kind === "jalon" && <span className="mk" title={t("Jalon")}>◆ </span>}
                            {n.is_key_point && <span className="mk key" title={t("Point clé")}>★ </span>}
                            {n.title}
                          </button>
                        </div>
                        {path.length > 0 && <p className="bcpath" title={path.join(" › ")}>{shortPath(path)}</p>}
                        <div className="bcmeta">
                          <PriorityPill value={n.moscow} />
                          <Due node={n} />
                          <ChecklistChip node={n} display={checklists} />
                          <AcceptanceBadge acc={n.acceptance} compact />
                          <span className="spacer" />
                          <Faces who={n.assignees.map((a) => ({ id: a.user_id, name: nameOf(a.user_id), lead: a.is_lead }))} />
                        </div>
                        {p && n.checklist.length > 0 && <div className={`bar r-${p.state}`}><b style={{ width: `${p.pct}%` }} /></div>}
                        {checklists.shown(n.id) && n.checklist.length > 0 && <ChecklistBlock node={n} canCheck={canStatus} />}
                      </article>
                    );
                  })}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

function WipEditor({ wip, onSave, onCancel }: { wip: Partial<Record<Status, number | null>>; onSave: (b: BoardSettings) => void; onCancel: () => void }) {
  const [draft, setDraft] = useState<Record<Status, string>>(() => ({
    a_faire: String(wip.a_faire ?? ""), en_cours: String(wip.en_cours ?? ""), bloque: String(wip.bloque ?? ""), termine: String(wip.termine ?? ""),
  }));
  const parsed = Object.fromEntries(STATUS_ORDER.map((s) => [s, draft[s].trim() ? Number(draft[s]) : null])) as Record<Status, number | null>;
  const bad = STATUS_ORDER.some((s) => parsed[s] !== null && (!Number.isInteger(parsed[s]) || parsed[s]! < 1 || parsed[s]! > 999));
  return (
    <form className="wipedit" onSubmit={(e) => { e.preventDefault(); if (!bad) onSave({ wip: parsed }); }}>
      <p className="note small">{t("Laissez vide pour ne pas limiter une colonne. Une colonne pleine se signale, et on demande confirmation avant d'y ajouter une carte.")}</p>
      <div className="wipfields">
        {STATUS_ORDER.map((s) => (
          <label key={s}>
            <span><i className={`dot s-${s}`} aria-hidden="true" /> {STATUS_LABEL[s]}</span>
            <input type="number" min={1} max={999} inputMode="numeric" value={draft[s]} placeholder={t("sans limite")}
              onChange={(e) => setDraft({ ...draft, [s]: e.target.value })} />
          </label>
        ))}
      </div>
      {bad && <p className="err small">{t("Une limite est un nombre entier de 1 à 999.")}</p>}
      <div className="row">
        <button className="btn small" disabled={bad}>{t("Enregistrer")}</button>
        <button type="button" className="link small" onClick={onCancel}>{t("Annuler")}</button>
      </div>
    </form>
  );
}
