// Check-list d'une tâche dans les vues en lignes : bouton qui la déplie, puis la liste
// (ou le tableau collé, avec ses colonnes) et ses cases à cocher.
//
// Cocher ici fait exactement ce que fait la tuile : affichage immédiat, enregistrement,
// une étape Ctrl+Z dans l'historique de l'intervention. La vue fournit l'action par le
// contexte ChecklistActions, ce qui évite de la faire descendre de composant en composant.
import { createContext, type ReactNode, useContext, useMemo } from "react";
import type { ChecklistItem } from "../api";
import { cellText, type ChecklistDisplay, countDone, isDisplay, isShown, NO_DISPLAY, setAll, toggleOne } from "../checklistView";
import { t } from "../i18n";
import { useStored } from "../views/work/shared";
import { Icon } from "./Icon";

/** Ce qu'il faut d'une tâche pour montrer sa check-list. */
export interface ChecklistOwner {
  id: string;
  title: string;
  checklist: ChecklistItem[];
  checklist_columns?: string[] | null;
}

export interface ChecklistActions {
  /** Cocher ou décocher un point ; absent, les cases sont en lecture seule. */
  onCheck?: (nodeId: string, itemId: string, done: boolean) => void;
  /** Tâches dont la check-list vient d'être terminée : elles s'illuminent un instant. */
  cleared?: Set<string>;
}

const Ctx = createContext<ChecklistActions>({});
export const ChecklistProvider = ({ value, children }: { value: ChecklistActions; children: ReactNode }) =>
  <Ctx.Provider value={value}>{children}</Ctx.Provider>;

/** Réglage d'affichage, commun à toutes les vues d'une intervention (scope = id de l'intervention, ou « mes-taches »). */
export function useChecklistDisplay(scope: string) {
  const [d, save] = useStored<ChecklistDisplay>(`mm.checklists.${scope}`, NO_DISPLAY, isDisplay);
  return useMemo(() => ({
    all: d.all,
    shown: (id: string) => isShown(d, id),
    toggle: (id: string) => save(toggleOne(d, id)),
    setAll: (all: boolean) => save(setAll(all)),
  }), [d]); // eslint-disable-line react-hooks/exhaustive-deps
}
export type ChecklistDisplayApi = ReturnType<typeof useChecklistDisplay>;

/** Interrupteur global, pour la barre d'outils de la vue. */
export function ChecklistSwitch({ display, className = "" }: { display: ChecklistDisplayApi; className?: string }) {
  return (
    <button type="button" className={`btn ghost small clswitch${display.all ? " on" : ""} ${className}`} aria-pressed={display.all}
      title={display.all ? t("Replier toutes les check-lists") : t("Déplier toutes les check-lists sous leur tâche")}
      onClick={() => display.setAll(!display.all)}>
      <Icon name="check" size={14} /><span className="lbl">{t("Check-lists")}</span>
    </button>
  );
}

/** Pastille « ☑ 3/7 » qui déplie la check-list d'une tâche. Rien si la tâche n'en a pas. */
export function ChecklistChip({ node, display }: { node: ChecklistOwner; display: ChecklistDisplayApi }) {
  if (!node.checklist.length) return null;
  const { done, total } = countDone(node.checklist);
  const open = display.shown(node.id);
  return (
    <button type="button" className={`clchip${open ? " open" : ""}${done === total ? " full" : ""}`} aria-expanded={open}
      title={open ? t("Replier la check-list ({done}/{total} points cochés)", { done, total })
        : t("Déplier la check-list ({done}/{total} points cochés)", { done, total })}
      aria-label={open ? t("Replier la check-list de « {title} »", { title: node.title }) : t("Déplier la check-list de « {title} »", { title: node.title })}
      onClick={(e) => { e.stopPropagation(); display.toggle(node.id); }}>
      <span aria-hidden="true">☑</span> {done}/{total}
      <span className={`chev${open ? " down" : ""}`} aria-hidden="true"><Icon name="caret" size={10} /></span>
    </button>
  );
}

/** La check-list elle-même : liste simple, ou tableau avec les colonnes collées. */
export function ChecklistBlock({ node, canCheck }: { node: ChecklistOwner; canCheck: boolean }) {
  const { onCheck, cleared } = useContext(Ctx);
  const cols = node.checklist_columns?.length ? node.checklist_columns : null;
  const { done, total } = countDone(node.checklist);
  const can = canCheck && !!onCheck;
  const box = (c: ChecklistItem) => (
    <input type="checkbox" checked={c.is_done} disabled={!can}
      aria-label={t("{label} : traité", { label: c.label })}
      onChange={(e) => onCheck?.(node.id, c.id, e.target.checked)} />
  );
  const flash = cleared?.has(node.id) ? " cleared" : "";
  // Les clics restent dans le bloc : sinon la ligne en dessous se sélectionnerait ou s'ouvrirait.
  const stop = (e: { stopPropagation: () => void }) => e.stopPropagation();
  if (cols) {
    return (
      <div className={`wcl cltable${flash}`} onClick={stop} onDoubleClick={stop}>
        <table aria-label={t("Check-list de « {title} »", { title: node.title })}>
          <thead>
            <tr>
              <th scope="col" title={t("{done}/{total} cochés", { done, total })}>✓</th>
              {cols.map((h, k) => <th key={k} scope="col" title={h}>{h}</th>)}
            </tr>
          </thead>
          <tbody>
            {node.checklist.map((c) => (
              <tr key={c.id} className={c.is_done ? "done" : undefined}>
                <td>{box(c)}</td>
                {cols.map((_, k) => {
                  const v = cellText(c, k);
                  return <td key={k} title={v}>{v}{k === 0 && c.is_blocking && <em className="blk" title={t("bloquant")}>!</em>}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  return (
    <ul className={`wcl cllist${flash}`} aria-label={t("Check-list de « {title} »", { title: node.title })} onClick={stop} onDoubleClick={stop}>
      {node.checklist.map((c) => (
        <li key={c.id} className={c.is_done ? "done" : undefined}>
          <label title={c.label}>
            {box(c)}
            <span>{c.label}</span>
            {c.is_blocking && <em className="blk" title={t("bloquant")}>!</em>}
          </label>
        </li>
      ))}
    </ul>
  );
}

/** Ligne de tableau qui porte la check-list sous la ligne de sa tâche. */
export function ChecklistRow({ node, span, depth = 0, canCheck, display }: {
  node: ChecklistOwner; span: number; depth?: number; canCheck: boolean; display: ChecklistDisplayApi;
}) {
  if (!node.checklist.length || !display.shown(node.id)) return null;
  return (
    <tr className="clrow">
      <td colSpan={span}>
        <div className="clindent" style={{ ["--lvl" as string]: depth }}>
          <ChecklistBlock node={node} canCheck={canCheck} />
        </div>
      </td>
    </tr>
  );
}
