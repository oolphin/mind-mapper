// Ce qu'une vue envoie au serveur quand on exporte : les tâches affichées, dans l'ordre de
// l'écran, et les colonnes visibles, traduites dans les noms de colonnes de l'export.
//
// Fichier sans dépendance (ni React, ni traduction) : testé tel quel par `npm test`.

/** Vue qui exporte (les vues de l'intervention, plus la chronologie). */
export type ExportView = "carte" | "arbre" | "liste" | "tableau" | "calendrier" | "diagramme" | "charge" | "chrono";

export interface ExportScope {
  view: ExportView;
  /** Tâches affichées, dans l'ordre de l'écran ; absent = toute l'intervention. */
  ids?: string[];
  /** Colonnes de l'export (noms du serveur) ; absent = colonnes par défaut. */
  columns?: string[];
  /** Un filtre réduit ce qui est affiché. */
  filtered: boolean;
}

/** Colonnes de la vue Arbre -> colonnes de l'export. */
export const TREE_TO_EXPORT: Record<string, string[]> = {
  id: ["n", "wbs"], prio: ["priority"], pct: ["pct"], est: ["duration"], passe: ["elapsed"], debut: ["start"],
  echeance: ["due"], personnes: ["assignees"], statut: ["status"],
};
/** Colonnes de la vue Liste -> colonnes de l'export (la liste montre aussi la phase de chaque tâche). */
export const LIST_TO_EXPORT: Record<string, string[]> = {
  personnes: ["assignees"], echeance: ["due"], priorite: ["priority"], statut: ["status"], debut: ["start"],
  avancement: ["pct"], checklist: ["checklist"],
};

/** Colonnes de l'export pour une vue : le nom de la tâche d'abord, puis les colonnes visibles, sans doublon. */
export function exportColumns(visible: string[], map: Record<string, string[]>, lead: string[] = ["title"], tail: string[] = []): string[] {
  const out: string[] = [];
  const add = (c: string) => { if (!out.includes(c)) out.push(c); };
  // Le N° de l'arbre se place avant le nom, comme à l'écran.
  if (visible.includes("id")) for (const c of map.id ?? []) add(c);
  lead.forEach(add);
  for (const v of visible) if (v !== "id") for (const c of map[v] ?? []) add(c);
  tail.forEach(add);
  return out;
}

/** Corps de la requête : tout, ou seulement ce qui est affiché. */
export function exportBody(scope: ExportScope | null, onlyShown: boolean): { view?: string; ids?: string[]; columns?: string[] } {
  if (!scope) return {};
  const body: { view?: string; ids?: string[]; columns?: string[] } = { view: scope.view };
  if (scope.columns?.length) body.columns = scope.columns;
  if (onlyShown && scope.ids) body.ids = scope.ids;
  return body;
}

/** Identifiants dans l'ordre d'affichage, sans doublon (une tâche peut apparaître sous deux personnes). */
export function uniqueIds(ids: Iterable<string>): string[] {
  return [...new Set(ids)];
}
