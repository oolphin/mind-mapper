// Reclasser les tâches dans toutes les vues en arbre (Arbre, Liste, colonne de la Chronologie) :
// glisser une ligne au-dessus ou en dessous d'une autre pour la placer avant ou après, au milieu
// pour en faire une sous-tâche ; ou les petites flèches de la ligne, ou Alt + flèches sur la tâche
// sélectionnée. La tâche part toujours avec ses sous-tâches, et Ctrl+Z annule.
import { type DragEvent, useEffect, useMemo, useState } from "react";
import type { PlanNode } from "../../api";
import { Icon } from "../../components/Icon";
import { t } from "../../i18n";
import { type DropZone, dropSpot, type Spot, stepMove } from "../../treeGrid";

export type Step = "haut" | "bas" | "droite" | "gauche";
const STEP_LABEL: Record<Step, string> = { haut: "monter {title}", bas: "descendre {title}", droite: "indenter {title}", gauche: "désindenter {title}" };
const DRAG = "application/x-mind-mapper-tache";
const typing = (el: EventTarget | null) => el instanceof HTMLElement && (el.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName));
const qt = (s: string) => `« ${s} »`;

export type MoveFn = (id: string, to: Spot, label: string) => void;

export interface TreeMove {
  canMove: boolean;
  /** Attributs à poser sur la ligne (tr ou div) qu'on peut glisser et sur laquelle on dépose. */
  rowProps: (id: string) => {
    draggable: boolean; className: string;
    onDragStart?: (e: DragEvent<HTMLElement>) => void; onDragEnd?: () => void;
    onDragOver?: (e: DragEvent<HTMLElement>) => void; onDrop?: (e: DragEvent<HTMLElement>) => void;
  };
  step: (id: string, dir: Step) => void;
}

/**
 * onOpen : la branche qui reçoit une sous-tâche est dépliée, pour qu'on voie où elle est allée.
 * keys : Alt + flèches sur la tâche sélectionnée (une seule vue à la fois l'active).
 */
export function useTreeMove({ data, canMove, selected, onMove, onOpen, keys = true }: {
  data: PlanNode[]; canMove: boolean; selected: string | null; onMove: MoveFn; onOpen?: (id: string) => void; keys?: boolean;
}): TreeMove {
  const [dragged, setDragged] = useState<string | null>(null);
  const [hint, setHint] = useState<{ id: string; zone: DropZone } | null>(null);
  const byId = useMemo(() => new Map(data.map((n) => [n.id, n])), [data]);

  const step = (id: string, dir: Step) => {
    const n = byId.get(id), to = stepMove(data, id, dir);
    if (!n || !to) return;
    if (dir === "droite" && to.parent) onOpen?.(to.parent);
    onMove(id, to, t(STEP_LABEL[dir], { title: qt(n.title) }));
  };

  useEffect(() => {
    if (!canMove || !selected || !keys) return;
    const onKey = (e: KeyboardEvent) => {
      if (!e.altKey || e.ctrlKey || e.metaKey || typing(e.target)) return;
      const dir = ({ ArrowUp: "haut", ArrowDown: "bas", ArrowRight: "droite", ArrowLeft: "gauche" } as Record<string, Step>)[e.key];
      if (!dir) return;
      e.preventDefault();
      step(selected, dir);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }); // eslint-disable-line react-hooks/exhaustive-deps

  const zoneOf = (e: DragEvent<HTMLElement>): DropZone => {
    const r = e.currentTarget.getBoundingClientRect(), y = (e.clientY - r.top) / r.height;
    return y < 0.3 ? "avant" : y > 0.7 ? "apres" : "dans";
  };

  const rowProps = (id: string) => {
    const cls = `${dragged === id ? " dragging" : ""}${hint?.id === id ? ` drop-${hint.zone}` : ""}`;
    if (!canMove) return { draggable: false, className: cls };
    return {
      draggable: true,
      className: `movable${cls}`,
      onDragStart: (e: DragEvent<HTMLElement>) => {
        e.stopPropagation();
        e.dataTransfer.setData(DRAG, id);
        e.dataTransfer.effectAllowed = "move";
        setDragged(id);
      },
      onDragEnd: () => { setDragged(null); setHint(null); },
      onDragOver: (e: DragEvent<HTMLElement>) => {
        if (!dragged) return;
        const zone = zoneOf(e);
        if (!dropSpot(data, dragged, id, zone)) { if (hint?.id === id) setHint(null); return; }
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        if (hint?.id !== id || hint.zone !== zone) setHint({ id, zone });
      },
      onDrop: (e: DragEvent<HTMLElement>) => {
        e.preventDefault();
        const from = e.dataTransfer.getData(DRAG) || dragged;
        const zone = zoneOf(e);
        setHint(null); setDragged(null);
        const n = from ? byId.get(from) : undefined, tg = byId.get(id);
        const to = from ? dropSpot(data, from, id, zone) : null;
        if (!n || !tg || !to) return;
        if (zone === "dans") onOpen?.(id);
        onMove(n.id, to, zone === "dans" ? t("rattacher {a} à {b}", { a: qt(n.title), b: qt(tg.title) }) : t("déplacer {title}", { title: qt(n.title) }));
      },
    };
  };

  return { canMove, rowProps, step };
}

/** Poignée de glisser, discrète tant qu'on ne survole pas la ligne. */
export function Grip() {
  return (
    <span className="grip" aria-hidden="true"
      title={t("Glisser pour déplacer : sur le haut ou le bas d'une ligne pour la placer avant ou après, au milieu pour en faire une sous-tâche")}>
      <Icon name="grip" size={14} />
    </span>
  );
}

/** Les quatre flèches d'une ligne : monter, descendre, remonter d'un niveau, passer sous la tâche du dessus. */
export function MoveButtons({ node, data, move }: { node: PlanNode; data: PlanNode[]; move: TreeMove }) {
  if (!move.canMove) return null;
  const tips: Record<Step, string> = {
    haut: t("Monter (Alt+↑)"), bas: t("Descendre (Alt+↓)"),
    gauche: t("Remonter d'un niveau (Alt+←)"), droite: t("En faire une sous-tâche de la tâche du dessus (Alt+→)"),
  };
  const icons = { haut: "arrowup", bas: "arrowdown", gauche: "outdent", droite: "indent" } as const;
  return (
    <span className="rowmoves" onClick={(e) => e.stopPropagation()}>
      {(["haut", "bas", "gauche", "droite"] as Step[]).map((dir) => (
        <button key={dir} type="button" className="mv" disabled={!stepMove(data, node.id, dir)} title={tips[dir]}
          aria-label={`${tips[dir]} : ${node.title}`} onClick={() => move.step(node.id, dir)}>
          <Icon name={icons[dir]} size={13} />
        </button>
      ))}
    </span>
  );
}
