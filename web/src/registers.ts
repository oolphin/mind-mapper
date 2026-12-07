// Registres de pilotage : risques, parties prenantes, SWOT, changements, applications.
// Une seule table côté serveur (project_entry) ; ce fichier dit, pour chaque registre, ce que
// veulent dire les champs génériques et quelles valeurs ils prennent. Les libellés sont en
// français et passent par t() à l'affichage (tests/diagrammes.test.ts vérifie qu'ils sont traduits).

export type RegisterKind = "risque" | "partie_prenante" | "swot" | "changement" | "application";

export interface Choice { id: string; label: string }

export interface RegisterDef {
  kind: RegisterKind;
  /** Titre du registre, et libellé d'une ligne. */
  name: string;
  one: string;
  titleLabel: string;
  placeholder: string;
  category?: { label: string; choices: Choice[] };
  state?: { label: string; choices: Choice[] };
  scoreA?: string;
  scoreB?: string;
  owner?: string;
  due?: string;
  notes: string;
  links?: string;
}

export const RISK_CATEGORIES: Choice[] = [
  { id: "menace", label: "Menace" },
  { id: "opportunite", label: "Opportunité" },
];
export const RISK_STATES: Choice[] = [
  { id: "ouvert", label: "Ouvert" },
  { id: "surveille", label: "Sous surveillance" },
  { id: "traite", label: "Traité" },
  { id: "clos", label: "Clos" },
];
export const ATTITUDES: Choice[] = [
  { id: "favorable", label: "Favorable" },
  { id: "neutre", label: "Neutre" },
  { id: "reserve", label: "Réservée" },
  { id: "opposant", label: "Opposée" },
];
export const SWOT: Choice[] = [
  { id: "forces", label: "Forces" },
  { id: "faiblesses", label: "Faiblesses" },
  { id: "opportunites", label: "Opportunités" },
  { id: "menaces", label: "Menaces" },
];
export const CHANGE_TYPES: Choice[] = [
  { id: "standard", label: "Standard (pré-approuvé)" },
  { id: "normal", label: "Normal" },
  { id: "urgent", label: "Urgent" },
];
/** Étapes du circuit, dans l'ordre ; « refusé » sort du circuit après le CAB. */
export const CHANGE_STEPS: Choice[] = [
  { id: "soumis", label: "Demande soumise" },
  { id: "evalue", label: "Évalué" },
  { id: "approuve", label: "Approuvé par le CAB" },
  { id: "planifie", label: "Planifié" },
  { id: "realise", label: "Réalisé" },
  { id: "revu", label: "Revue post-implémentation" },
  { id: "clos", label: "Clos" },
  { id: "refuse", label: "Refusé" },
];
export const APP_KINDS: Choice[] = [
  { id: "application", label: "Application" },
  { id: "base", label: "Base de données" },
  { id: "service", label: "Service ou API" },
  { id: "infra", label: "Infrastructure" },
  { id: "externe", label: "Service externe" },
];

export const REGISTERS: Record<RegisterKind, RegisterDef> = {
  risque: {
    kind: "risque", name: "Registre des risques", one: "risque", titleLabel: "Risque", placeholder: "Ex. : coupure électrique pendant la bascule",
    category: { label: "Nature", choices: RISK_CATEGORIES }, state: { label: "État", choices: RISK_STATES },
    scoreA: "Probabilité", scoreB: "Impact", owner: "Responsable", notes: "Parade ou plan d'action",
  },
  partie_prenante: {
    kind: "partie_prenante", name: "Parties prenantes", one: "partie prenante", titleLabel: "Nom", placeholder: "Ex. : Direction financière",
    category: { label: "Attitude", choices: ATTITUDES }, scoreA: "Pouvoir", scoreB: "Intérêt", owner: "Rôle ou organisation",
    notes: "Attentes et façon de communiquer",
  },
  swot: {
    kind: "swot", name: "Éléments du SWOT", one: "élément", titleLabel: "Élément", placeholder: "Ex. : équipe rodée aux bascules de nuit",
    category: { label: "Case", choices: SWOT }, notes: "Précisions",
  },
  changement: {
    kind: "changement", name: "Demandes de changement", one: "changement", titleLabel: "Changement", placeholder: "Ex. : bascule DNS vers le nouveau site",
    category: { label: "Type", choices: CHANGE_TYPES }, state: { label: "Étape", choices: CHANGE_STEPS },
    scoreA: "Niveau de risque", owner: "Demandeur", due: "Date prévue", notes: "Description et retour arrière",
  },
  application: {
    kind: "application", name: "Applications et dépendances", one: "application", titleLabel: "Application", placeholder: "Ex. : ERP, annuaire, PostgreSQL",
    category: { label: "Nature", choices: APP_KINDS }, scoreA: "Criticité", owner: "Propriétaire", notes: "Remarques", links: "Dépend de",
  },
};

export const choiceLabel = (choices: Choice[] | undefined, id: string | null | undefined) =>
  choices?.find((c) => c.id === id)?.label ?? id ?? "";

/** Niveau d'un risque (probabilité × impact) : 0 faible, 1 modéré, 2 élevé, 3 critique. */
export function riskLevel(p: number, i: number): 0 | 1 | 2 | 3 {
  const v = p * i;
  return v >= 15 ? 3 : v >= 10 ? 2 : v >= 5 ? 1 : 0;
}
export const RISK_LEVELS = ["Faible", "Modéré", "Élevé", "Critique"];

export const MOSCOW: Choice[] = [
  { id: "must", label: "Must : indispensable" },
  { id: "should", label: "Should : important" },
  { id: "could", label: "Could : souhaitable" },
  { id: "wont", label: "Won't : pas cette fois" },
];

/** Toutes les phrases à traduire de ce fichier (vérifié par les tests). */
export function registerPhrases(): string[] {
  const out = [...RISK_LEVELS, ...MOSCOW.map((c) => c.label)];
  for (const r of Object.values(REGISTERS)) {
    out.push(r.name, r.one, r.titleLabel, r.placeholder, r.notes);
    for (const x of [r.scoreA, r.scoreB, r.owner, r.due, r.links, r.category?.label, r.state?.label]) if (x) out.push(x);
    for (const c of [...(r.category?.choices ?? []), ...(r.state?.choices ?? [])]) out.push(c.label);
  }
  return [...new Set(out)];
}
