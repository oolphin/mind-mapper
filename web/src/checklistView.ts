// Check-lists montrées dans les vues en lignes (Arbre, Liste, Tableau, Charge, Mes tâches).
// Même contenu que sur les tuiles de la carte : colonnes collées, coches, bloquants.
//
// L'affichage se règle à deux niveaux : un interrupteur global (tout montrer ou tout cacher)
// et, par tâche, une exception à cet interrupteur. Basculer le global efface les exceptions,
// sinon on ne saurait plus ce que « tout montrer » veut dire.

/** Réglage d'affichage, gardé dans le navigateur. */
export interface ChecklistDisplay {
  /** true : toutes les check-lists sont dépliées, sauf celles de ids. */
  all: boolean;
  /** Exceptions : tâches dépliées quand all est faux, repliées quand all est vrai. */
  ids: string[];
}

export const NO_DISPLAY: ChecklistDisplay = { all: false, ids: [] };

export function isDisplay(v: unknown): v is ChecklistDisplay {
  if (!v || typeof v !== "object") return false;
  const d = v as Partial<ChecklistDisplay>;
  return typeof d.all === "boolean" && Array.isArray(d.ids) && d.ids.every((x) => typeof x === "string");
}

/** La check-list de cette tâche est-elle dépliée ? */
export function isShown(d: ChecklistDisplay, id: string): boolean {
  return d.all !== d.ids.includes(id);
}

/** Déplie ou replie une seule tâche. */
export function toggleOne(d: ChecklistDisplay, id: string): ChecklistDisplay {
  return { all: d.all, ids: d.ids.includes(id) ? d.ids.filter((x) => x !== id) : [...d.ids, id] };
}

/** Tout déplier ou tout replier : les exceptions tombent. */
export function setAll(all: boolean): ChecklistDisplay {
  return { all, ids: [] };
}

/**
 * Texte d'une cellule du tableau collé. Sans cellules enregistrées (élément ajouté à la main),
 * l'intitulé va dans la première colonne, comme sur la tuile.
 */
export function cellText(item: { label: string; cells?: string[] | null }, k: number): string {
  return item.cells ? (item.cells[k] ?? "") : k === 0 ? item.label : "";
}

/** Points cochés et total, pour le bouton qui déplie la check-list. */
export function countDone(items: { is_done: boolean }[]): { done: number; total: number } {
  return { done: items.filter((c) => c.is_done).length, total: items.length };
}
