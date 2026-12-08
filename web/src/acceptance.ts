// Recette : libellés, couleurs et petites règles d'affichage, communes à toutes les vues.
//
// Fichier sans dépendance (ni React, ni traduction) : testé tel quel par `npm test`.
// Les libellés sont en français ; l'appelant les passe à t().

export type AcceptanceState = "a_recetter" | "valide" | "reserves" | "refuse";

export interface Brief {
  state: AcceptanceState;
  round?: number;
  reserves_open?: number;
  reserves_total?: number;
}

export const ACCEPTANCE_LABEL: Record<AcceptanceState, string> = {
  a_recetter: "À recetter",
  valide: "Recette validée",
  reserves: "Validé avec réserves",
  refuse: "Recette refusée",
};

/** Libellé court pour une pastille étroite (tuile de la carte, carte du tableau). */
export const ACCEPTANCE_SHORT: Record<AcceptanceState, string> = {
  a_recetter: "À recetter",
  valide: "Validé",
  reserves: "Réserves",
  refuse: "Refusé",
};

export const ACCEPTANCE_STATES: AcceptanceState[] = ["a_recetter", "valide", "reserves", "refuse"];

/** Libellés de l'historique d'une recette (action enregistrée par le serveur). */
export const STEP_LABEL: Record<string, string> = {
  request: "Recette demandée",
  rerequest: "Recette demandée à nouveau",
  validators: "Valideurs modifiés",
  cancel: "Demande retirée",
  valide: "Validée",
  reserves: "Validée avec réserves",
  refuse: "Refusée",
  reopen: "Rouverte",
  reserve_add: "Réserve ajoutée",
  reserve_update: "Réserve modifiée",
  reserve_lift: "Réserve levée",
  reserve_unlift: "Réserve remise",
  reserve_delete: "Réserve retirée",
  reserves_lifted: "Toutes les réserves levées",
};

/** Ce que la pastille affiche en plus de l'état : les réserves encore à lever. */
export function openReserves(b: Brief | null | undefined): number {
  return b && b.state === "reserves" ? b.reserves_open ?? 0 : 0;
}

/** Une recette attend quelque chose : une décision, ou des réserves à lever. */
export function needsAction(b: Brief | null | undefined): boolean {
  return !!b && (b.state === "a_recetter" || openReserves(b) > 0);
}

/** Recettes acquises (validées, avec ou sans réserves) sur un ensemble, pour un indicateur « 3/5 ». */
export function countAccepted(items: (Brief | null | undefined)[]): { accepted: number; total: number; pending: number; refused: number; open: number } {
  let accepted = 0, total = 0, pending = 0, refused = 0, open = 0;
  for (const b of items) {
    if (!b) continue;
    total++;
    if (b.state === "valide" || b.state === "reserves") accepted++;
    if (b.state === "a_recetter") pending++;
    if (b.state === "refuse") refused++;
    open += openReserves(b);
  }
  return { accepted, total, pending, refused, open };
}

/** Une tâche se recette une fois terminée ; une phase et l'intervention à tout moment. */
export function canAsk(kind: "projet" | "phase" | "jalon" | "tache", status: string | null | undefined): boolean {
  return kind === "projet" || kind === "phase" || status === "termine";
}

/** Filtre de la vue Recette. */
export type AcceptanceFilter = "tout" | "attente" | AcceptanceState;

export function matchFilter(b: Brief, f: AcceptanceFilter): boolean {
  if (f === "tout") return true;
  if (f === "attente") return needsAction(b);
  return b.state === f;
}
