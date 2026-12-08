// Diagrammes : les mêmes tâches que la carte, dessinées sous d'autres formes connues
// (organigramme, logigramme, couloirs, PERT, Ishikawa, frise, matrices, topologie…).
//
// Chaque fonction de ce fichier prend les données de l'intervention et rend une « scène » : des
// boîtes, des traits, des surfaces et des textes placés en pixels. La vue (views/work/DiagramView.tsx)
// ne fait que dessiner la scène en SVG. Rien n'est stocké : on recalcule à chaque changement.
// Pas de dépendance ici non plus, pour tester tel quel (tests/diagrammes.test.ts).

import { PILOTAGE_BUILDERS } from "./diagramsPilotage.ts";
import { PLANNING_BUILDERS } from "./diagramsPlanning.ts";
import { matches, type Filter, type Status, STATUS_ORDER, type ViewNode, NO_FILTER } from "./workViews.ts";

// --- Catalogue -----------------------------------------------------------------------------

export type DiagramKind =
  | "organigramme" | "arbre" | "radial" | "treemap" | "soleil"
  | "logigramme" | "couloirs" | "sequence" | "etats"
  | "pert" | "precedences" | "frise"
  | "ishikawa" | "raci" | "charge" | "phases_statuts" | "anneau"
  | "topologie"
  | "gantt_detail" | "gantt_phases" | "gantt_personnes" | "gantt_jalons" | "gantt_reel" | "roadmap"
  | "burndown" | "burnup" | "courbe_s" | "flux_cumules" | "histogramme" | "pareto"
  | "eisenhower" | "cycle_v"
  | "matrice_risques" | "parties_prenantes" | "swot" | "moscow" | "itil_changements" | "carte_applicative";

/** Familles du catalogue, dans l'ordre d'affichage. */
export type DiagramFamily = "structure" | "processus" | "gantt" | "planning" | "suivi" | "gouvernance" | "analyse" | "reseau";

export interface DiagramInfo {
  id: DiagramKind;
  family: DiagramFamily;
  label: string;
  /** Autres noms sous lesquels on connaît ce diagramme. */
  aka: string;
  tip: string;
}

/**
 * Les libellés sont en français et passent par t() dans la vue. Les vues déjà présentes
 * (carte mentale, liste, Kanban, calendrier, Gantt) sont rappelées par la vue, pas ici.
 */
export const DIAGRAMS: DiagramInfo[] = [
  { id: "organigramme", family: "structure", label: "Organigramme des tâches", aka: "WBS, arborescence", tip: "L'intervention découpée en phases puis en tâches, numérotées comme un WBS" },
  { id: "arbre", family: "structure", label: "Arbre horizontal", aka: "Arborescence, dendrogramme", tip: "Toute l'arborescence de gauche à droite, une tâche par ligne" },
  { id: "radial", family: "structure", label: "Arbre radial", aka: "Carte en étoile", tip: "L'intervention au centre, les phases puis les tâches en cercles autour" },
  { id: "treemap", family: "structure", label: "Carte proportionnelle", aka: "Treemap", tip: "Chaque phase occupe une surface à la mesure du nombre de tâches qu'elle contient" },
  { id: "soleil", family: "structure", label: "Diagramme en rayons de soleil", aka: "Sunburst", tip: "Des anneaux du centre vers l'extérieur : phases, tâches, sous-tâches, colorés par statut" },
  { id: "logigramme", family: "processus", label: "Logigramme", aka: "Flowchart, diagramme d'activité", tip: "Le déroulé de l'intervention, du début à la fin, phase par phase ; les jalons sont des losanges" },
  { id: "couloirs", family: "processus", label: "Diagramme en couloirs", aka: "Swimlane, couloirs de nage", tip: "Un couloir par personne et une colonne par phase : qui fait quoi, et quand ça passe de main en main" },
  { id: "sequence", family: "processus", label: "Diagramme de séquence", aka: "UML séquence", tip: "Une ligne de vie par personne, les tâches dans l'ordre et les passages de relais entre personnes" },
  { id: "etats", family: "processus", label: "Diagramme d'états", aka: "Machine à états", tip: "Les quatre statuts, les passages possibles de l'un à l'autre et le nombre de tâches dans chacun" },
  { id: "cycle_v", family: "processus", label: "Cycle en V", aka: "Modèle en V, conception et validation", tip: "Les phases de conception descendent à gauche, celles de vérification remontent à droite, chacune face à ce qu'elle vérifie" },
  { id: "gantt_detail", family: "gantt", label: "Gantt détaillé", aka: "Toutes les tâches, numérotées, avec dépendances", tip: "Chaque tâche sur sa ligne avec son numéro, les phases en accolade, les dépendances en flèches et le chemin critique en rouge" },
  { id: "gantt_phases", family: "gantt", label: "Gantt par phase", aka: "Gantt de synthèse", tip: "Une barre par phase, remplie selon son avancement, avec ses jalons" },
  { id: "gantt_personnes", family: "gantt", label: "Gantt par personne", aka: "Plan de charge, Gantt des ressources", tip: "Une ligne par personne et ses tâches dessus ; deux tâches en même temps sont bordées de rouge" },
  { id: "gantt_jalons", family: "gantt", label: "Gantt des jalons", aka: "Milestone chart", tip: "Les jalons et points clés à leur date prévue, avec l'échéance et l'écart quand elle est dépassée" },
  { id: "gantt_reel", family: "gantt", label: "Gantt prévu / réel", aka: "Suivi des écarts, Gantt de suivi", tip: "Pour chaque tâche, la barre prévue et la barre réelle, et l'avance ou le retard à l'arrivée" },
  { id: "roadmap", family: "planning", label: "Roadmap", aka: "Feuille de route", tip: "Un couloir par phase et ses grandes étapes dans le temps, pour présenter le planning sans le détail" },
  { id: "pert", family: "planning", label: "Réseau PERT", aka: "Diagramme de réseau, méthode des potentiels", tip: "Chaque tâche avec son début et sa fin au plus tôt, sa durée et sa marge ; le chemin critique en rouge" },
  { id: "precedences", family: "planning", label: "Graphe des dépendances", aka: "Diagramme de précédence", tip: "Seulement les tâches liées par une dépendance, rangées dans l'ordre où elles peuvent se faire" },
  { id: "frise", family: "planning", label: "Frise chronologique", aka: "Timeline", tip: "Les phases et les jalons sur un axe du temps" },
  { id: "burndown", family: "suivi", label: "Burndown", aka: "Reste à faire", tip: "Les heures de travail qui restent, prévu et réel, face à un rythme régulier" },
  { id: "burnup", family: "suivi", label: "Burnup", aka: "Travail fait et périmètre", tip: "Le nombre de tâches finies, prévu et réel, sous la ligne du périmètre" },
  { id: "courbe_s", family: "suivi", label: "Courbe en S et valeur acquise", aka: "EVM, VP / VA / CR", tip: "Travail prévu, travail réellement acquis et temps passé, avec les indices de délai et de coût" },
  { id: "flux_cumules", family: "suivi", label: "Diagramme de flux cumulés", aka: "CFD, Kanban", tip: "Combien de tâches sont à faire, en cours et terminées à chaque instant, d'après les changements de statut" },
  { id: "histogramme", family: "suivi", label: "Histogramme de charge", aka: "Charge par tranche de temps", tip: "Les heures prévues de chaque personne par tranche de temps ; au-dessus du trait, il faut travailler à plusieurs" },
  { id: "pareto", family: "suivi", label: "Diagramme de Pareto", aka: "Loi des 80/20", tip: "Le travail qui reste par personne, du plus chargé au moins chargé, et la part cumulée" },
  { id: "matrice_risques", family: "gouvernance", label: "Matrice des risques", aka: "Probabilité × impact, carte de chaleur", tip: "Les risques du registre placés selon leur probabilité et leur impact, du vert au rouge, avec la liste triée par criticité" },
  { id: "parties_prenantes", family: "gouvernance", label: "Carte des parties prenantes", aka: "Grille pouvoir / intérêt, matrice de Mendelow", tip: "Chaque partie prenante placée selon son pouvoir et son intérêt, avec la conduite à tenir dans chaque quart" },
  { id: "swot", family: "gouvernance", label: "Matrice SWOT", aka: "Forces, faiblesses, opportunités, menaces", tip: "Les forces et faiblesses internes face aux opportunités et menaces externes de l'intervention" },
  { id: "moscow", family: "gouvernance", label: "Priorités MoSCoW", aka: "Must, Should, Could, Won't", tip: "Les tâches rangées par priorité : indispensable, importante, souhaitable, pas cette fois. La priorité se choisit dans le panneau de la tâche" },
  { id: "itil_changements", family: "gouvernance", label: "Circuit des changements ITIL", aka: "Gestion des changements, CAB", tip: "Les étapes d'un changement de la demande à la clôture, qui en a la main, et où en est chaque changement de l'intervention" },
  { id: "eisenhower", family: "analyse", label: "Matrice d'Eisenhower", aka: "Urgent / important", tip: "Les tâches à faire rangées en quatre cases : important = point clé ou chemin critique, urgent = échéance proche ou dépassée" },
  { id: "ishikawa", family: "analyse", label: "Diagramme d'Ishikawa", aka: "Arête de poisson, causes et effet", tip: "L'intervention en tête, chaque phase est une arête et ses tâches les petites arêtes" },
  { id: "raci", family: "analyse", label: "Matrice d'affectation", aka: "RACI, matrice des responsabilités", tip: "Les tâches en lignes, les personnes en colonnes : R pour le responsable, P pour les participants" },
  { id: "charge", family: "analyse", label: "Carte de charge", aka: "Heatmap personnes × phases", tip: "Le nombre de tâches et d'heures de chaque personne dans chaque phase" },
  { id: "phases_statuts", family: "analyse", label: "Matrice phases × statuts", aka: "Tableau croisé", tip: "Pour chaque phase, combien de tâches sont à faire, en cours, bloquées ou terminées" },
  { id: "anneau", family: "analyse", label: "Diagramme en anneau", aka: "Camembert, donut", tip: "La répartition par statut des tâches à réaliser, celles qui n'ont pas de sous-tâche" },
  { id: "carte_applicative", family: "reseau", label: "Carte des dépendances applicatives", aka: "Cartographie applicative, schéma d'architecture", tip: "Les applications, bases et services touchés par l'intervention, et ce dont chacun dépend" },
  { id: "topologie", family: "reseau", label: "Schéma réseau", aka: "Topologie, plan d'adressage", tip: "Les réseaux du plan d'adressage et leurs équipements, colorés selon l'avancement de la bascule" },
];

export const DIAGRAM_KINDS = DIAGRAMS.map((d) => d.id);
export const isDiagramKind = (v: unknown): v is DiagramKind => typeof v === "string" && (DIAGRAM_KINDS as string[]).includes(v);

export const FAMILY_LABEL: Record<DiagramFamily, string> = {
  structure: "Structure",
  processus: "Processus",
  gantt: "Gantt",
  planning: "Planning",
  suivi: "Suivi et pilotage",
  gouvernance: "Risques et gouvernance",
  analyse: "Analyse",
  reseau: "Réseau et applications",
};

// --- Scène ---------------------------------------------------------------------------------

/** Couleur d'un élément : un statut, ou un rôle dans le dessin. */
/** c0 à c7 : couleurs de série, pour distinguer des personnes sur un même graphique. */
/** r0 à r3 : niveaux de risque, du vert au rouge. */
export type Tone = Status | "root" | "phase" | "neutral" | "lane" | "muted" | "plan" | "accent" | `c${0 | 1 | 2 | 3 | 4 | 5 | 6 | 7}`
  | `r${0 | 1 | 2 | 3}`;
export type Shape = "rect" | "round" | "pill" | "diamond" | "circle" | "note";

export interface Box {
  id: string;
  /** Tâche de la carte que la boîte représente : un clic l'ouvre dans le panneau. */
  node?: string;
  x: number; y: number; w: number; h: number;
  shape: Shape;
  tone: Tone;
  /** Lignes de texte, la première en gras. */
  lines: string[];
  /** Sur le chemin critique (bord rouge). */
  critical?: boolean;
  /** Jalon ou point clé (bord de la couleur principale). */
  key?: boolean;
  /** Texte d'info-bulle, en entier (les lignes peuvent être coupées). */
  title?: string;
  /** Intensité du fond, de 0 à 1, pour les cartes de chaleur. */
  heat?: number;
  /** Texte en haut de la boîte plutôt qu'au milieu (boîte qui en contient d'autres). */
  top?: boolean;
}

export type LineKind = "tree" | "flow" | "dep" | "crit" | "axis" | "grid" | "bone" | "life" | "handoff"
  | "plan" | "real" | "now" | "total" | "ac";
export interface Line { id: string; d: string; kind: LineKind; arrow?: boolean }

export interface Area { id: string; d: string; tone: Tone; node?: string; title?: string; heat?: number }

export interface Label {
  id: string; x: number; y: number; text: string;
  anchor?: "start" | "middle" | "end";
  size?: number; bold?: boolean; muted?: boolean; rotate?: number;
}

export interface Scene {
  w: number; h: number;
  areas: Area[];
  lines: Line[];
  boxes: Box[];
  labels: Label[];
  /** Message quand il n'y a rien à dessiner, et la raison. */
  empty?: string;
}

export const scene = (): Scene => ({ w: 0, h: 0, areas: [], lines: [], boxes: [], labels: [] });

/** Fixe la taille de la scène d'après son contenu, avec une marge. */
export function fit(s: Scene, pad = 24): Scene {
  let w = 0, h = 0;
  for (const b of s.boxes) { w = Math.max(w, b.x + b.w); h = Math.max(h, b.y + b.h); }
  for (const l of s.labels) { w = Math.max(w, l.x + (l.anchor === "end" ? 0 : l.text.length * (l.size ?? 12) * 0.6)); h = Math.max(h, l.y + 6); }
  s.w = Math.max(s.w, Math.ceil(w + pad));
  s.h = Math.max(s.h, Math.ceil(h + pad));
  return s;
}

/** Coupe un texte pour qu'il tienne dans une largeur (estimation à 0,58 em par caractère). */
export function clip(text: string, width: number, size = 12): string {
  const max = Math.max(3, Math.floor(width / (size * 0.58)));
  return text.length <= max ? text : `${text.slice(0, max - 1).trimEnd()}…`;
}

export const r1 = (n: number) => Math.round(n * 10) / 10;
export const curveH = (x1: number, y1: number, x2: number, y2: number) => {
  const mx = r1((x1 + x2) / 2);
  return `M${r1(x1)},${r1(y1)} C${mx},${r1(y1)} ${mx},${r1(y2)} ${r1(x2)},${r1(y2)}`;
};
const curveV = (x1: number, y1: number, x2: number, y2: number) => {
  const my = r1((y1 + y2) / 2);
  return `M${r1(x1)},${r1(y1)} C${r1(x1)},${my} ${r1(x2)},${my} ${r1(x2)},${r1(y2)}`;
};
export const seg = (...pts: [number, number][]) => pts.map(([x, y], i) => `${i ? "L" : "M"}${r1(x)},${r1(y)}`).join(" ");

// --- Données d'entrée ----------------------------------------------------------------------

export interface DiagramNode extends ViewNode {
  duration_min?: number | null;
  weight?: number;
  /** Priorité MoSCoW, si elle est choisie. */
  moscow?: string | null;
}

/** Ligne d'un registre de pilotage (risque, partie prenante, SWOT, changement, application). */
export interface DiagramEntry {
  id: string; kind: string; title: string; notes: string | null; owner: string | null;
  category: string | null; state: string | null; score_a: number | null; score_b: number | null;
  due_at: string | null; links: string[];
}

export interface ScheduleRow {
  id: string; start: string; end: string; duration_min: number; slack_min: number; critical: boolean; estimated?: boolean;
}

export interface NetPlan { id: string; label: string; new_cidr: string; old_cidr: string | null; new_vlan: number | null; old_vlan: number | null; new_gateway: string | null }
export interface NetMapping { id: string; hostname: string; kind: string; subnet_plan_id: string; old_ip: string; new_ip: string; status: string }

export interface DiagramInput {
  nodes: DiagramNode[];
  deps: { node_id: string; depends_on_id: string }[];
  /** Nom à afficher pour une personne. */
  nameOf: (id: string) => string;
  /** Titre de l'intervention (tête de l'Ishikawa, centre de l'arbre radial…). */
  title: string;
  filter?: Filter;
  /** Avancement en % par tâche, s'il est connu. */
  pct?: Map<string, number>;
  schedule?: ScheduleRow[] | null;
  plans?: NetPlan[] | null;
  /** Début et fin réels notés à chaque changement de statut. */
  actuals?: { node_id: string; started_at: string | null; finished_at: string | null }[] | null;
  /** Instant présent, en millisecondes (fixé dans les tests). */
  now?: number;
  mappings?: NetMapping[] | null;
  /** Registres de pilotage de l'intervention. */
  entries?: DiagramEntry[] | null;
  /** Traduction des quelques mots posés par le dessin. */
  t: (fr: string, vars?: Record<string, string | number>) => string;
  /** Libellé d'un statut, tel que personnalisé. */
  statusLabel: (s: Status) => string;
  /** Date et heure courtes, dans la langue de l'utilisateur. */
  fmtTime: (iso: string) => string;
  fmtDay: (iso: string) => string;
}

// --- Arbre commun --------------------------------------------------------------------------

export interface T {
  node: DiagramNode | null;
  id: string;
  title: string;
  kids: T[];
  depth: number;
  leaves: number;
  code: string;
}

/**
 * Arbre des tâches retenues par le filtre (une tâche retenue garde ses ancêtres), sous une racine
 * virtuelle qui porte le nom de l'intervention.
 */
export function buildTree(input: Pick<DiagramInput, "nodes" | "filter" | "title">): T {
  const all = input.nodes;
  const byId = new Map(all.map((n) => [n.id, n]));
  const filter = input.filter ?? NO_FILTER;
  const keep = new Set<string>();
  for (const n of all) {
    if (!matches(n, filter)) continue;
    for (let c: DiagramNode | undefined = n; c && !keep.has(c.id); c = c.parent_id ? byId.get(c.parent_id) : undefined) keep.add(c.id);
  }
  const kids = new Map<string | null, DiagramNode[]>();
  for (const n of all) {
    if (!keep.has(n.id)) continue;
    const p = n.parent_id && keep.has(n.parent_id) ? n.parent_id : null;
    kids.set(p, [...(kids.get(p) ?? []), n]);
  }
  for (const l of kids.values()) l.sort((a, b) => a.position - b.position || a.title.localeCompare(b.title));
  const seen = new Set<string>();
  const make = (n: DiagramNode | null, depth: number, code: string): T => {
    const t: T = { node: n, id: n?.id ?? "__racine__", title: n?.title ?? input.title, kids: [], depth, leaves: 0, code };
    let i = 0;
    for (const k of kids.get(n?.id ?? null) ?? []) {
      if (seen.has(k.id)) continue;
      seen.add(k.id);
      i++;
      t.kids.push(make(k, depth + 1, code ? `${code}.${i}` : String(i)));
    }
    t.leaves = t.kids.length ? t.kids.reduce((s, k) => s + k.leaves, 0) : 1;
    return t;
  };
  return make(null, 0, "");
}

/**
 * Racine à dessiner : quand toute la carte pend sous une seule tâche (le nom du site, du projet…),
 * c'est elle qui sert de racine, plutôt que de répéter le nom de l'intervention au-dessus.
 */
export function trunk(root: T): T {
  if (root.kids.length !== 1 || !root.kids[0].kids.length) return root;
  const only = root.kids[0];
  const shift = (t: T, d: number) => { t.depth -= d; t.kids.forEach((k) => shift(k, d)); };
  shift(only, 1);
  return only;
}

export const walk = (t: T, f: (x: T) => void) => { f(t); for (const k of t.kids) walk(k, f); };
export const leavesOf = (t: T): T[] => (t.kids.length ? t.kids.flatMap(leavesOf) : t.node ? [t] : []);

/** Les sections du dessin : les phases, sinon les enfants de la tâche racine unique, sinon les tâches de premier niveau. */
export function sections(root: T): T[] {
  const phases: T[] = [];
  const find = (t: T) => { for (const k of t.kids) { if (k.node?.kind === "phase") phases.push(k); else find(k); } };
  find(root);
  if (phases.length) return phases;
  if (root.kids.length === 1 && root.kids[0].kids.length) return root.kids[0].kids;
  return root.kids;
}

const toneOf = (t: T): Tone => (!t.node ? "root" : t.node.kind === "phase" ? "phase" : t.node.status);
export const tip = (n: DiagramNode | null, input: DiagramInput) => (n ? `${n.title} · ${input.statusLabel(n.status)}` : input.title);

/** Personne d'une tâche pour les couloirs : son responsable, sinon la première personne affectée. */
export function ownerOf(n: Pick<ViewNode, "assignees">): string | null {
  return (n.assignees.find((a) => a.is_lead) ?? n.assignees[0])?.user_id ?? null;
}
export const NOBODY = "__personne__";

// --- Structure ---------------------------------------------------------------------------

/** Organigramme façon WBS : racine et phases à plat, le reste empilé en retrait sous sa phase. */
function organigramme(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  if (!root.kids.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const W = 168, H = 46, GAP = 18, IND = 18, ROW = 54;
  const head = trunk(root);
  const top = head.kids;
  // Largeur de chaque colonne de premier niveau : sa boîte plus le retrait de sa sous-arborescence.
  const deepest = (t: T): number => (t.kids.length ? 1 + Math.max(...t.kids.map(deepest)) : 0);
  const colW = top.map((k) => W + Math.max(0, deepest(k) - 1) * IND);
  const total = colW.reduce((a, b) => a + b, 0) + GAP * (top.length - 1);
  const x0 = 24, yRoot = 24, yTop = yRoot + H + 56;
  const rootX = x0 + Math.max(0, total / 2 - W / 2);
  s.boxes.push({
    id: "racine", node: head.node?.id, x: rootX, y: yRoot, w: W, h: H, shape: "round", tone: "root",
    lines: [clip(head.title, W - 16, 13), head.node ? `${head.code}${input.pct?.has(head.id) ? ` · ${input.pct.get(head.id)} %` : ""}` : input.t("Intervention")],
    title: tip(head.node, input),
  });
  let x = x0;
  const busY = yRoot + H + 28;
  if (top.length > 1) s.lines.push({ id: "bus", d: seg([x0 + W / 2, busY], [x0 + total - colW[colW.length - 1] + W / 2, busY]), kind: "tree" });
  s.lines.push({ id: "tronc", d: seg([rootX + W / 2, yRoot + H], [rootX + W / 2, busY]), kind: "tree" });
  top.forEach((k, i) => {
    const bx = x;
    s.lines.push({ id: `l-${k.id}`, d: seg([bx + W / 2, busY], [bx + W / 2, yTop]), kind: "tree" });
    let y = yTop;
    const place = (t: T, depth: number, px: number | null, py: number | null) => {
      const bxx = bx + depth * IND;
      const n = t.node!;
      s.boxes.push({
        id: t.id, node: t.id, x: bxx, y, w: W, h: H, shape: n.kind === "jalon" ? "pill" : depth === 0 ? "round" : "rect",
        tone: toneOf(t), lines: [clip(n.title, W - 16, depth === 0 ? 13 : 12), `${t.code}${input.pct?.has(t.id) ? ` · ${input.pct.get(t.id)} %` : ""}`],
        title: tip(n, input), key: n.is_key_point,
      });
      if (px !== null && py !== null) s.lines.push({ id: `l-${t.id}`, d: seg([px, py], [px, y + H / 2], [bxx, y + H / 2]), kind: "tree" });
      const myX = bxx + 8, myY = y + H;
      y += ROW;
      for (const c of t.kids) place(c, depth + 1, myX, myY);
    };
    place(k, 0, null, null);
    x += colW[i] + GAP;
  });
  return fit(s);
}

/** Arbre de gauche à droite, une feuille par ligne, parents centrés sur leurs enfants. */
function arbre(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  if (!root.kids.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const W = 180, H = 32, COL = W + 56, ROW = H + 10;
  const top = trunk(root);
  let next = 0;
  const pos = new Map<string, { x: number; y: number }>();
  const place = (t: T): number => {
    let y: number;
    if (!t.kids.length) { y = 20 + next * ROW; next++; }
    else { const ys = t.kids.map(place); y = (ys[0] + ys[ys.length - 1]) / 2; }
    pos.set(t.id, { x: 20 + t.depth * COL, y });
    return y;
  };
  place(top);
  walk(top, (t) => {
    const p = pos.get(t.id)!;
    s.boxes.push({
      id: t.id, node: t.node?.id, x: p.x, y: p.y, w: W, h: H,
      shape: !t.node ? "round" : t.node.kind === "jalon" ? "pill" : t.node.kind === "phase" ? "round" : "rect",
      tone: toneOf(t), lines: [clip(t.title, W - 16)], title: tip(t.node, input), key: t.node?.is_key_point,
    });
    for (const k of t.kids) {
      const c = pos.get(k.id)!;
      s.lines.push({ id: `l-${k.id}`, d: curveH(p.x + W, p.y + H / 2, c.x, c.y + H / 2), kind: "tree" });
    }
  });
  return fit(s);
}

/** Arbre radial : chaque niveau sur un cercle, chaque branche dans un secteur à la mesure de ses feuilles. */
function radial(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  if (!root.kids.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  return radialOf(trunk(root), input);
}

function radialOf(root: T, input: DiagramInput): Scene {
  const s = scene();
  let depth = 0;
  walk(root, (t) => { depth = Math.max(depth, t.depth); });
  // Le dernier cercle doit laisser environ 34 px par feuille.
  const step = Math.max(150, Math.ceil((root.leaves * 34) / (2 * Math.PI) / Math.max(1, depth)));
  const R = step * depth;
  const W = 132, H = 28;
  const cx = R + W / 2 + 30, cy = R + H + 30;
  const at = new Map<string, { x: number; y: number }>();
  const place = (t: T, a0: number, a1: number) => {
    const a = (a0 + a1) / 2, r = t.depth * step;
    at.set(t.id, { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) });
    let cur = a0;
    for (const k of t.kids) { const span = ((a1 - a0) * k.leaves) / t.leaves; place(k, cur, cur + span); cur += span; }
  };
  place(root, -Math.PI / 2, (3 * Math.PI) / 2);
  for (let d = 1; d <= depth; d++) {
    const r = d * step;
    s.areas.push({ id: `ring-${d}`, d: `M${cx - r},${cy} a${r},${r} 0 1,0 ${2 * r},0 a${r},${r} 0 1,0 ${-2 * r},0`, tone: "muted" });
  }
  walk(root, (t) => {
    const p = at.get(t.id)!;
    for (const k of t.kids) { const c = at.get(k.id)!; s.lines.push({ id: `l-${k.id}`, d: seg([p.x, p.y], [c.x, c.y]), kind: "tree" }); }
  });
  walk(root, (t) => {
    const p = at.get(t.id)!;
    const centre = t.depth === 0;
    const w = centre ? 170 : W, h = centre ? 44 : H;
    s.boxes.push({
      id: t.id, node: t.node?.id, x: p.x - w / 2, y: p.y - h / 2, w, h, shape: centre ? "round" : "pill", tone: centre ? "root" : toneOf(t),
      lines: [clip(t.title, w - 18, centre ? 13 : 11)], title: tip(t.node, input), key: t.node?.is_key_point,
    });
  });
  return fit(s);
}

/** Découpe « squarified » : des rectangles aussi proches du carré que possible. */
export function squarify(values: number[], x: number, y: number, w: number, h: number): { x: number; y: number; w: number; h: number }[] {
  const total = values.reduce((a, b) => a + b, 0);
  const out: { x: number; y: number; w: number; h: number }[] = values.map(() => ({ x, y, w: 0, h: 0 }));
  if (!total || w <= 0 || h <= 0) return out;
  const scale = (w * h) / total;
  const items = values.map((v, i) => ({ i, a: v * scale })).filter((it) => it.a > 0);
  let rx = x, ry = y, rw = w, rh = h;
  const worst = (row: { a: number }[], side: number) => {
    const sum = row.reduce((s, r) => s + r.a, 0);
    const mx = Math.max(...row.map((r) => r.a)), mn = Math.min(...row.map((r) => r.a));
    return Math.max((side * side * mx) / (sum * sum), (sum * sum) / (side * side * mn));
  };
  let row: { i: number; a: number }[] = [];
  const flush = () => {
    const sum = row.reduce((s, r) => s + r.a, 0);
    if (rw >= rh) {
      const cw = sum / rh;
      let cy = ry;
      for (const r of row) { const ch = r.a / cw; out[r.i] = { x: rx, y: cy, w: cw, h: ch }; cy += ch; }
      rx += cw; rw -= cw;
    } else {
      const ch = sum / rw;
      let cx = rx;
      for (const r of row) { const cw = r.a / ch; out[r.i] = { x: cx, y: ry, w: cw, h: ch }; cx += cw; }
      ry += ch; rh -= ch;
    }
    row = [];
  };
  for (const it of items) {
    const side = Math.min(rw, rh);
    if (row.length && worst([...row, it], side) > worst(row, side)) flush();
    row.push(it);
  }
  if (row.length) flush();
  return out;
}

/** Carte proportionnelle : une surface par phase à la mesure de ses tâches, découpée en tâches. */
function treemap(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  if (!root.kids.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const W = 1100, H = 660, HEAD = 22;
  const weightOf = (t: T): number => (t.kids.length ? t.kids.reduce((a, k) => a + weightOf(k), 0) : Math.max(1, t.node?.duration_min ? Math.sqrt(t.node.duration_min / 60) : 1));
  const draw = (t: T, x: number, y: number, w: number, h: number) => {
    const r = squarify(t.kids.map(weightOf), x, y, w, h);
    t.kids.forEach((k, i) => {
      const b = r[i];
      if (b.w < 2 || b.h < 2) return;
      const pad = 2;
      const inner = { x: b.x + pad, y: b.y + pad, w: b.w - 2 * pad, h: b.h - 2 * pad };
      if (k.kids.length && inner.h > HEAD + 14 && inner.w > 40) {
        s.boxes.push({ id: k.id, node: k.id, ...inner, shape: "rect", tone: k.node?.kind === "phase" ? "phase" : "neutral", lines: [clip(k.title, inner.w - 12, 12)], title: tip(k.node, input), top: true });
        draw(k, inner.x + 3, inner.y + HEAD, inner.w - 6, inner.h - HEAD - 3);
      } else {
        s.boxes.push({
          id: k.id, node: k.id, ...inner, shape: "rect", tone: k.node!.status,
          lines: inner.h > 16 && inner.w > 30 ? [clip(k.title, inner.w - 10, 11)] : [], title: tip(k.node, input), key: k.node!.is_key_point,
        });
      }
    });
  };
  draw(trunk(root), 20, 20, W, H);
  return fit(s, 20);
}

/** Rayons de soleil : un anneau par niveau, chaque tâche sur un arc à la mesure de ses feuilles. */
function soleil(input: DiagramInput): Scene {
  const s = scene();
  const all = buildTree(input);
  if (!all.kids.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const root = trunk(all);
  let depth = 0;
  walk(root, (t) => { depth = Math.max(depth, t.depth); });
  const R0 = 70, RING = Math.max(60, Math.min(110, 300 / depth));
  const R = R0 + RING * depth;
  const cx = R + 30, cy = R + 30;
  const pt = (r: number, a: number) => [r1(cx + r * Math.cos(a)), r1(cy + r * Math.sin(a))] as const;
  const arc = (r0: number, r1_: number, a0: number, a1: number): string => {
    const large = a1 - a0 > Math.PI ? 1 : 0;
    if (a1 - a0 >= 2 * Math.PI - 1e-6) {
      // Anneau complet : deux demi-arcs.
      const m = a0 + Math.PI;
      return `${arc(r0, r1_, a0, m)} ${arc(r0, r1_, m, a1)}`;
    }
    const [x1, y1] = pt(r1_, a0), [x2, y2] = pt(r1_, a1), [x3, y3] = pt(r0, a1), [x4, y4] = pt(r0, a0);
    return `M${x1},${y1} A${r1_},${r1_} 0 ${large},1 ${x2},${y2} L${x3},${y3} A${r0},${r0} 0 ${large},0 ${x4},${y4} Z`;
  };
  const place = (t: T, a0: number, a1: number) => {
    if (t.depth > 0 && t.node) {
      const ri = R0 + RING * (t.depth - 1), ro = ri + RING - 2;
      s.areas.push({ id: t.id, node: t.id, d: arc(ri, ro, a0 + 0.004, a1 - 0.004), tone: t.node.kind === "phase" && t.kids.length ? "phase" : t.node.status, title: tip(t.node, input) });
      const span = (a1 - a0) * (ri + RING / 2);
      if (span > 26) {
        const a = (a0 + a1) / 2;
        const [lx, ly] = pt(ri + RING / 2, a);
        let deg = (a * 180) / Math.PI;
        // Texte posé le long du rayon, jamais la tête en bas.
        if (deg > 90 && deg < 270) deg -= 180;
        s.labels.push({ id: `t-${t.id}`, x: lx, y: ly + 4, text: clip(t.title, RING - 10, 10), anchor: "middle", size: 10, rotate: r1(deg) });
      }
    }
    let cur = a0;
    for (const k of t.kids) { const span = ((a1 - a0) * k.leaves) / t.leaves; place(k, cur, cur + span); cur += span; }
  };
  place(root, -Math.PI / 2, (3 * Math.PI) / 2);
  s.boxes.push({ id: "centre", x: cx - R0 + 8, y: cy - R0 + 8, w: 2 * R0 - 16, h: 2 * R0 - 16, shape: "circle", tone: "root", lines: [clip(root.title, 2 * R0 - 34, 12)], node: root.node?.id, title: tip(root.node, input) });
  s.w = 2 * cx; s.h = 2 * cy;
  return s;
}

// --- Processus ---------------------------------------------------------------------------

/** Logigramme : Début, puis une colonne par phase avec ses tâches dans l'ordre, puis Fin. */
function logigramme(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const secs = sections(root);
  if (!secs.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const W = 170, H = 40, COL = W + 50, top = 24;
  const x0 = 24 + 90 + 30;
  s.boxes.push({ id: "debut", x: 24, y: top, w: 90, h: H, shape: "pill", tone: "root", lines: [input.t("Début")] });
  const where = new Map<string, { x: number; y: number; w: number; h: number }>();
  let prevRight = 24 + 90;
  secs.forEach((sec, i) => {
    const x = x0 + i * COL;
    s.boxes.push({ id: sec.id, node: sec.node?.id, x, y: top, w: W, h: H, shape: "rect", tone: "phase", lines: [clip(sec.title, W - 16, 13)], title: tip(sec.node, input) });
    s.lines.push({ id: `seq-${sec.id}`, d: seg([prevRight, top + H / 2], [x, top + H / 2]), kind: "flow", arrow: true });
    prevRight = x + W;
    let y = top + H;
    for (const leaf of leavesOf(sec)) {
      if (leaf === sec) continue;
      const n = leaf.node!;
      const diamond = n.kind === "jalon";
      const h = diamond ? 56 : H, w = diamond ? 150 : W;
      const bx = x + (W - w) / 2, by = y + 26;
      s.lines.push({ id: `f-${leaf.id}`, d: seg([x + W / 2, y], [x + W / 2, by]), kind: "flow", arrow: true });
      s.boxes.push({ id: leaf.id, node: leaf.id, x: bx, y: by, w, h, shape: diamond ? "diamond" : "rect", tone: n.status, lines: [clip(n.title, diamond ? w - 56 : w - 16, 11)], title: tip(n, input), key: n.is_key_point });
      where.set(leaf.id, { x: bx, y: by, w, h });
      y = by + h;
    }
  });
  s.boxes.push({ id: "fin", x: prevRight + 30, y: top, w: 90, h: H, shape: "pill", tone: "root", lines: [input.t("Fin")] });
  s.lines.push({ id: "seq-fin", d: seg([prevRight, top + H / 2], [prevRight + 30, top + H / 2]), kind: "flow", arrow: true });
  // Dépendances entre tâches de colonnes différentes, en pointillés.
  for (const d of input.deps) {
    const a = where.get(d.depends_on_id), b = where.get(d.node_id);
    if (!a || !b || a.x === b.x) continue;
    const fwd = a.x < b.x;
    s.lines.push({ id: `d-${d.depends_on_id}-${d.node_id}`, d: curveH(fwd ? a.x + a.w : a.x, a.y + a.h / 2, fwd ? b.x : b.x + b.w, b.y + b.h / 2), kind: "dep", arrow: true });
  }
  return fit(s);
}

/** Couloirs : une bande par personne, une colonne par phase, les tâches dans la case qui les croise. */
function couloirs(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const secs = sections(root);
  const work = secs.map((sec) => ({ sec, tasks: leavesOf(sec).filter((l) => l !== sec) }));
  const tasks = work.flatMap((w) => w.tasks);
  if (!tasks.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const owners: string[] = [];
  for (const l of tasks) { const o = ownerOf(l.node!) ?? NOBODY; if (!owners.includes(o)) owners.push(o); }
  owners.sort((a, b) => (a === NOBODY ? 1 : b === NOBODY ? -1 : input.nameOf(a).localeCompare(input.nameOf(b))));
  const LANE = 150, COL = 196, W = 176, H = 36, GAP = 8, HEAD = 40, x0 = 20, y0 = 20;
  const cell = new Map<string, T[]>();
  for (const w of work) for (const l of w.tasks) {
    const k = `${ownerOf(l.node!) ?? NOBODY}|${w.sec.id}`;
    cell.set(k, [...(cell.get(k) ?? []), l]);
  }
  const width = LANE + COL * work.length;
  work.forEach((w, i) => {
    s.boxes.push({ id: `h-${w.sec.id}`, node: w.sec.node?.id, x: x0 + LANE + i * COL + 4, y: y0, w: COL - 8, h: HEAD - 8, shape: "round", tone: "phase", lines: [clip(w.sec.title, COL - 24, 12)], title: tip(w.sec.node, input) });
  });
  const where = new Map<string, { x: number; y: number }>();
  let y = y0 + HEAD;
  owners.forEach((o, li) => {
    const rows = Math.max(1, ...work.map((w) => cell.get(`${o}|${w.sec.id}`)?.length ?? 0));
    const lh = rows * (H + GAP) + GAP;
    s.areas.push({ id: `lane-${o}`, d: `M${x0},${y} h${width} v${lh} h${-width} Z`, tone: li % 2 ? "lane" : "muted" });
    s.labels.push({ id: `ln-${o}`, x: x0 + 10, y: y + lh / 2 + 4, text: clip(o === NOBODY ? input.t("Sans intervenant") : input.nameOf(o), LANE - 20, 12), bold: true });
    work.forEach((w, i) => {
      (cell.get(`${o}|${w.sec.id}`) ?? []).forEach((l, j) => {
        const n = l.node!;
        const bx = x0 + LANE + i * COL + (COL - W) / 2, by = y + GAP + j * (H + GAP);
        const more = n.assignees.length > 1 ? ` +${n.assignees.length - 1}` : "";
        s.boxes.push({ id: l.id, node: l.id, x: bx, y: by, w: W, h: H, shape: n.kind === "jalon" ? "pill" : "rect", tone: n.status, lines: [clip(n.title, W - 16 - more.length * 7, 11) + more], title: tip(n, input), key: n.is_key_point });
        where.set(l.id, { x: bx, y: by });
      });
    });
    y += lh;
  });
  for (let i = 0; i <= work.length; i++) s.lines.push({ id: `g-${i}`, d: seg([x0 + LANE + i * COL, y0 + HEAD - 4], [x0 + LANE + i * COL, y]), kind: "grid" });
  for (const d of input.deps) {
    const a = where.get(d.depends_on_id), b = where.get(d.node_id);
    if (!a || !b) continue;
    s.lines.push({ id: `d-${d.depends_on_id}-${d.node_id}`, d: a.x === b.x ? curveV(a.x + W / 2, a.y + H, b.x + W / 2, b.y) : curveH(a.x < b.x ? a.x + W : a.x, a.y + H / 2, a.x < b.x ? b.x : b.x + W, b.y + H / 2), kind: "dep", arrow: true });
  }
  return fit(s);
}

/** Ordre des tâches feuilles : début prévu par la chronologie, sinon dates posées, sinon ordre de la carte. */
function chronoLeaves(input: DiagramInput, root: T): T[] {
  const leaves = leavesOf(root);
  const sched = new Map((input.schedule ?? []).map((r) => [r.id, r]));
  const idx = new Map(leaves.map((l, i) => [l.id, i]));
  const when = (l: T) => {
    const r = sched.get(l.id);
    const iso = r?.start ?? l.node!.start_at ?? l.node!.due_at;
    return iso ? new Date(iso).getTime() : Number.POSITIVE_INFINITY;
  };
  return [...leaves].sort((a, b) => when(a) - when(b) || idx.get(a.id)! - idx.get(b.id)!);
}

/** Séquence : une ligne de vie par personne, les tâches de haut en bas, les relais en flèches. */
function sequence(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const steps = chronoLeaves(input, root);
  if (!steps.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const owners: string[] = [];
  for (const l of steps) { const o = ownerOf(l.node!) ?? NOBODY; if (!owners.includes(o)) owners.push(o); }
  const COL = 200, W = 168, H = 30, ROW = 46, x0 = 20, y0 = 20, HEAD = 44;
  const cx = (o: string) => x0 + owners.indexOf(o) * COL + COL / 2;
  const bottom = y0 + HEAD + 20 + steps.length * ROW + 10;
  owners.forEach((o) => {
    const x = cx(o);
    s.boxes.push({ id: `p-${o}`, x: x - W / 2, y: y0, w: W, h: HEAD - 6, shape: "round", tone: "root", lines: [clip(o === NOBODY ? input.t("Sans intervenant") : input.nameOf(o), W - 16, 12)] });
    s.lines.push({ id: `life-${o}`, d: seg([x, y0 + HEAD - 6], [x, bottom]), kind: "life" });
  });
  const preds = new Map<string, string[]>();
  for (const d of input.deps) preds.set(d.node_id, [...(preds.get(d.node_id) ?? []), d.depends_on_id]);
  const rowOf = new Map<string, number>();
  const ownerAt = new Map<string, string>();
  const ancestorsOf = (n: DiagramNode) => {
    const out: string[] = [];
    const byId = new Map(input.nodes.map((x) => [x.id, x]));
    for (let p = n.parent_id ? byId.get(n.parent_id) : undefined; p && out.length < 50; p = p.parent_id ? byId.get(p.parent_id) : undefined) out.push(p.id);
    return out;
  };
  steps.forEach((l, i) => {
    const n = l.node!;
    const o = ownerOf(n) ?? NOBODY;
    const y = y0 + HEAD + 20 + i * ROW;
    const x = cx(o);
    s.boxes.push({ id: l.id, node: l.id, x: x - W / 2, y, w: W, h: H, shape: n.kind === "jalon" ? "pill" : "rect", tone: n.status, lines: [clip(`${i + 1}. ${n.title}`, W - 14, 11)], title: tip(n, input), key: n.is_key_point });
    rowOf.set(l.id, i);
    ownerAt.set(l.id, o);
    // Relais : la dépendance d'une tâche (ou d'une de ses phases) tenue par quelqu'un d'autre.
    const from = [...new Set([n.id, ...ancestorsOf(n)].flatMap((id) => preds.get(id) ?? []))]
      .flatMap((p) => (rowOf.has(p) ? [p] : steps.filter((st) => rowOf.has(st.id) && ancestorsOf(st.node!).includes(p)).map((st) => st.id)))
      .filter((p) => ownerAt.get(p) !== o);
    const src = from.length ? [...new Set(from.map((p) => ownerAt.get(p)!))] : i > 0 && ownerAt.get(steps[i - 1].id) !== o ? [ownerAt.get(steps[i - 1].id)!] : [];
    for (const so of src) {
      const sx = cx(so), ty = y + H / 2;
      const tx = sx < x ? x - W / 2 : x + W / 2;
      s.lines.push({ id: `m-${l.id}-${so}`, d: seg([sx, ty], [tx, ty]), kind: from.length ? "flow" : "handoff", arrow: true });
    }
  });
  return fit(s);
}

/** Diagramme d'états : les statuts, leurs passages et le nombre de tâches dans chacun. */
function etats(input: DiagramInput): Scene {
  const s = scene();
  const leaves = leavesOf(buildTree(input));
  const count = (st: Status) => leaves.filter((l) => l.node!.status === st).length;
  const W = 170, H = 62;
  const at: Record<Status, { x: number; y: number }> = {
    a_faire: { x: 110, y: 40 }, en_cours: { x: 400, y: 40 }, termine: { x: 690, y: 40 }, bloque: { x: 400, y: 230 },
  };
  s.boxes.push({ id: "init", x: 30, y: 40 + H / 2 - 10, w: 20, h: 20, shape: "circle", tone: "root", lines: [] });
  s.lines.push({ id: "init-l", d: seg([50, 40 + H / 2], [at.a_faire.x, 40 + H / 2]), kind: "flow", arrow: true });
  for (const st of STATUS_ORDER) {
    const p = at[st], n = count(st);
    s.boxes.push({ id: `st-${st}`, x: p.x, y: p.y, w: W, h: H, shape: "round", tone: st, lines: [input.statusLabel(st), input.t("{n} tâche(s)", { n })], heat: leaves.length ? n / leaves.length : 0 });
  }
  const mid = (st: Status) => ({ x: at[st].x + W / 2, y: at[st].y + H / 2 });
  const arrow = (id: string, d: string, text: string, lx: number, ly: number) => {
    s.lines.push({ id, d, kind: "flow", arrow: true });
    s.labels.push({ id: `${id}-t`, x: lx, y: ly, text, anchor: "middle", size: 11, muted: true });
  };
  arrow("demarrer", seg([at.a_faire.x + W, 40 + 22], [at.en_cours.x, 40 + 22]), input.t("démarrer"), (at.a_faire.x + W + at.en_cours.x) / 2, 40 + 14);
  arrow("terminer", seg([at.en_cours.x + W, 40 + 22], [at.termine.x, 40 + 22]), input.t("terminer"), (at.en_cours.x + W + at.termine.x) / 2, 40 + 14);
  arrow("rouvrir", `M${at.termine.x + W / 2},${40 + H} C${at.termine.x + W / 2},${40 + H + 60} ${mid("en_cours").x + 40},${40 + H + 60} ${mid("en_cours").x + 40},${40 + H}`, input.t("rouvrir"), (at.termine.x + mid("en_cours").x) / 2 + 60, 40 + H + 62);
  arrow("bloquer", seg([mid("en_cours").x - 30, 40 + H], [mid("bloque").x - 30, at.bloque.y]), input.t("bloquer"), mid("en_cours").x - 72, (40 + H + at.bloque.y) / 2 + 4);
  arrow("debloquer", seg([mid("bloque").x + 10, at.bloque.y], [mid("en_cours").x + 10, 40 + H]), input.t("débloquer"), mid("en_cours").x + 18, (40 + H + at.bloque.y) / 2 + 4);
  s.labels[s.labels.length - 1].anchor = "start";
  const ax = mid("a_faire").x, by = at.bloque.y + H / 2;
  arrow("bloquer-avant", `M${ax},${40 + H} C${ax},${by} ${ax},${by} ${at.bloque.x},${by}`, input.t("bloquer"), ax - 6, at.bloque.y + 10);
  s.labels[s.labels.length - 1].anchor = "end";
  return fit(s, 30);
}

// --- Planning ----------------------------------------------------------------------------

/**
 * Précédences entre tâches feuilles, comme la chronologie les calcule : une dépendance posée sur
 * une phase vaut pour toutes ses tâches. On retire les liens qu'une autre précédence couvre déjà.
 */
export function leafPreds(nodes: DiagramNode[], deps: DiagramInput["deps"]): Map<string, Set<string>> {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const kids = new Map<string, string[]>();
  for (const n of nodes) if (n.parent_id && byId.has(n.parent_id)) kids.set(n.parent_id, [...(kids.get(n.parent_id) ?? []), n.id]);
  const leavesUnder = (id: string): string[] => (kids.get(id)?.length ? kids.get(id)!.flatMap(leavesUnder) : [id]);
  const waits = new Map<string, string[]>();
  for (const d of deps) if (byId.has(d.node_id) && byId.has(d.depends_on_id)) waits.set(d.node_id, [...(waits.get(d.node_id) ?? []), d.depends_on_id]);
  const preds = new Map<string, Set<string>>();
  for (const n of nodes) {
    if (kids.get(n.id)?.length) continue;
    const set = new Set<string>();
    for (let h: DiagramNode | undefined = n; h; h = h.parent_id ? byId.get(h.parent_id) : undefined) {
      for (const b of waits.get(h.id) ?? []) for (const x of leavesUnder(b)) if (x !== n.id) set.add(x);
    }
    preds.set(n.id, set);
  }
  // Réduction : p → n est inutile si une autre précédence q de n attend déjà p.
  const reach = new Map<string, Set<string>>();
  const ancestors = (id: string, seen = new Set<string>()): Set<string> => {
    if (reach.has(id)) return reach.get(id)!;
    const out = new Set<string>();
    if (seen.has(id)) return out;
    seen.add(id);
    for (const p of preds.get(id) ?? []) { out.add(p); for (const x of ancestors(p, seen)) out.add(x); }
    reach.set(id, out);
    return out;
  };
  const reduced = new Map<string, Set<string>>();
  for (const [id, ps] of preds) {
    reduced.set(id, new Set([...ps].filter((p) => ![...ps].some((q) => q !== p && ancestors(q).has(p)))));
  }
  return reduced;
}

/** Rang de chaque tâche : la plus longue chaîne de précédences qui y mène (les boucles sont coupées). */
export function ranks(ids: string[], preds: Map<string, Set<string>>): Map<string, number> {
  const out = new Map<string, number>();
  const busy = new Set<string>();
  const rank = (id: string): number => {
    if (out.has(id)) return out.get(id)!;
    if (busy.has(id)) return 0;
    busy.add(id);
    let r = 0;
    for (const p of preds.get(id) ?? []) if (ids.includes(p)) r = Math.max(r, rank(p) + 1);
    busy.delete(id);
    out.set(id, r);
    return r;
  };
  for (const id of ids) rank(id);
  return out;
}

/** Disposition en colonnes par rang, commune au PERT et au graphe des dépendances. */
function layered(s: Scene, ids: string[], preds: Map<string, Set<string>>, W: number, H: number, order: (a: string, b: string) => number) {
  const rk = ranks(ids, preds);
  const cols: string[][] = [];
  for (const id of ids) (cols[rk.get(id)!] ??= []).push(id);
  const pos = new Map<string, { x: number; y: number }>();
  cols.forEach((col, c) => {
    col.sort(order);
    col.forEach((id, r) => pos.set(id, { x: 30 + c * (W + 60), y: 30 + r * (H + 22) }));
  });
  for (const id of ids) for (const p of preds.get(id) ?? []) {
    const a = pos.get(p), b = pos.get(id);
    if (!a || !b) continue;
    s.lines.push({ id: `e-${p}-${id}`, d: curveH(a.x + W, a.y + H / 2, b.x, b.y + H / 2), kind: "flow", arrow: true });
  }
  return pos;
}

/** Réseau PERT (antécédents sur nœuds) : dates au plus tôt, durée, marge, chemin critique. */
function pert(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const leaves = leavesOf(root);
  if (!leaves.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  if (!input.schedule) return { ...s, empty: input.t("Le calcul de la chronologie n'est pas encore disponible.") };
  const sched = new Map(input.schedule.map((r) => [r.id, r]));
  const ids = leaves.map((l) => l.id).filter((id) => sched.has(id));
  const preds = leafPreds(input.nodes, input.deps);
  const W = 196, H = 74;
  const byId = new Map(input.nodes.map((n) => [n.id, n]));
  const startOf = (id: string) => new Date(sched.get(id)!.start).getTime();
  const pos = layered(s, ids, preds, W, H, (a, b) => startOf(a) - startOf(b));
  for (const id of ids) {
    const r = sched.get(id)!, n = byId.get(id)!, p = pos.get(id)!;
    s.boxes.push({
      id, node: id, x: p.x, y: p.y, w: W, h: H, shape: n.kind === "jalon" ? "round" : "rect", tone: n.status, critical: r.critical,
      lines: [
        clip(n.title, W - 16, 12),
        `${input.fmtTime(r.start)} → ${input.fmtTime(r.end)}`,
        `${input.t("Durée {d}", { d: fmtMin(r.duration_min, input.t("j")) })}${r.estimated ? "*" : ""} · ${r.critical ? input.t("critique") : input.t("marge {d}", { d: fmtMin(r.slack_min, input.t("j")) })}`,
      ],
      title: tip(n, input),
    });
    for (const q of preds.get(id) ?? []) {
      const l = s.lines.find((x) => x.id === `e-${q}-${id}`);
      if (l && r.critical && sched.get(q)?.critical) l.kind = "crit";
    }
  }
  return fit(s);
}

/** Durée courte (1h30, 2j4h…) ; day est l'abréviation du jour dans la langue affichée. */
export function fmtMin(m: number, day = "j"): string {
  if (m <= 0) return "0";
  const d = Math.floor(m / 1440), h = Math.floor((m % 1440) / 60), mi = m % 60;
  return [d ? `${d}${day}` : "", h ? `${h}h` : "", mi ? `${String(mi).padStart(h || d ? 2 : 1, "0")}${h || d ? "" : "min"}` : ""].filter(Boolean).join("").replace(/h(\d\d)$/, "h$1");
}

/** Graphe des dépendances : seulement les tâches liées, telles qu'elles sont posées sur la carte. */
function precedences(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const shown = new Set<string>();
  walk(root, (t) => { if (t.node) shown.add(t.id); });
  const deps = input.deps.filter((d) => shown.has(d.node_id) && shown.has(d.depends_on_id));
  if (!deps.length) return { ...s, empty: input.t("Aucune dépendance. Sur la carte, tirez un lien entre deux tuiles et choisissez « dépendance ».") };
  const ids = [...new Set(deps.flatMap((d) => [d.depends_on_id, d.node_id]))];
  const preds = new Map<string, Set<string>>();
  for (const d of deps) preds.set(d.node_id, new Set([...(preds.get(d.node_id) ?? []), d.depends_on_id]));
  const byId = new Map(input.nodes.map((n) => [n.id, n]));
  const W = 180, H = 44;
  const order = new Map(input.nodes.map((n, i) => [n.id, i]));
  const pos = layered(s, ids, preds, W, H, (a, b) => order.get(a)! - order.get(b)!);
  for (const id of ids) {
    const n = byId.get(id)!, p = pos.get(id)!;
    s.boxes.push({ id, node: id, x: p.x, y: p.y, w: W, h: H, shape: n.kind === "phase" ? "round" : n.kind === "jalon" ? "pill" : "rect", tone: n.kind === "phase" ? "phase" : n.status, lines: [clip(n.title, W - 16, 12), n.kind === "phase" ? input.t("Phase") : input.statusLabel(n.status)], title: tip(n, input), key: n.is_key_point });
  }
  return fit(s);
}

/** Pas de graduation de la frise, en minutes. */
export const TICKS = [15, 30, 60, 120, 180, 360, 720, 1440, 2880, 10080, 20160, 43200];

/** Frise : les phases en bandes sur l'axe du temps, les jalons et points clés en repères. */
function frise(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const sched = new Map((input.schedule ?? []).map((r) => [r.id, r]));
  const dateOf = (n: DiagramNode): [number, number] | null => {
    const r = sched.get(n.id);
    if (r) return [new Date(r.start).getTime(), new Date(r.end).getTime()];
    const iso = n.due_at ?? n.start_at;
    return iso ? [new Date(iso).getTime(), new Date(iso).getTime()] : null;
  };
  const secs = sections(root).filter((x) => x.node);
  let marks = leavesOf(root).filter((l) => (l.node!.kind === "jalon" || l.node!.is_key_point || l.node!.due_at) && dateOf(l.node!));
  if (marks.length < 3) marks = leavesOf(root).filter((l) => dateOf(l.node!));
  const bands = secs.map((x) => ({ t: x, d: dateOf(x.node!) })).filter((b) => b.d && b.d[1] > b.d[0]) as { t: T; d: [number, number] }[];
  const times = [...marks.map((m) => dateOf(m.node!)![0]), ...bands.flatMap((b) => b.d)];
  if (!times.length) return { ...s, empty: input.t("Aucune date : posez des échéances ou une fenêtre d'intervention pour voir la frise.") };
  let t0 = Math.min(...times), t1 = Math.max(...times);
  if (t1 - t0 < 3600e3) { t0 -= 1800e3; t1 += 1800e3; }
  const pad = (t1 - t0) * 0.04;
  t0 -= pad; t1 += pad;
  const WIDTH = Math.max(900, Math.min(2400, marks.length * 70)), x0 = 30;
  const X = (t: number) => x0 + ((t - t0) / (t1 - t0)) * WIDTH;
  const LH = 30;
  // Niveaux des repères : on empile tant que deux étiquettes se chevauchent.
  const W = 150;
  marks.sort((a, b) => dateOf(a.node!)![0] - dateOf(b.node!)![0]);
  const ends: number[] = [];
  const level = new Map<string, number>();
  for (const m of marks) {
    const x = X(dateOf(m.node!)![0]);
    let lv = ends.findIndex((e) => e < x - 4);
    if (lv < 0) { lv = ends.length; ends.push(0); }
    ends[lv] = x + W;
    level.set(m.id, lv);
  }
  const axisY = 40 + Math.max(1, ends.length) * LH + 20;
  // Bandes des phases sous l'axe.
  bands.forEach((b, i) => {
    const x = X(b.d[0]), w = Math.max(4, X(b.d[1]) - x), y = axisY + 18 + (i % 3) * 26;
    if (w <= 50) s.labels.push({ id: `bl-${b.t.id}`, x: x + w + 4, y: y + 15, text: b.t.title, size: 11 });
    s.boxes.push({ id: b.t.id, node: b.t.id, x, y, w, h: 22, shape: "rect", tone: "phase", lines: w > 50 ? [clip(b.t.title, w - 10, 11)] : [], title: `${b.t.title} · ${input.fmtTime(new Date(b.d[0]).toISOString())} → ${input.fmtTime(new Date(b.d[1]).toISOString())}` });
  });
  // Graduation.
  const span = (t1 - t0) / 60000;
  const step = TICKS.find((m) => (m / span) * WIDTH >= 110) ?? TICKS[TICKS.length - 1];
  const first = Math.ceil(t0 / (step * 60000)) * step * 60000;
  s.lines.push({ id: "axe", d: seg([x0, axisY], [x0 + WIDTH, axisY]), kind: "axis", arrow: true });
  for (let t = first; t <= t1; t += step * 60000) {
    const x = X(t);
    s.lines.push({ id: `tick-${t}`, d: seg([x, axisY - 4], [x, axisY + 4]), kind: "axis" });
    s.labels.push({ id: `tl-${t}`, x, y: axisY + 16 + (bands.length ? Math.min(3, bands.length) * 26 + 10 : 0), text: step >= 1440 ? input.fmtDay(new Date(t).toISOString()) : input.fmtTime(new Date(t).toISOString()), anchor: "middle", size: 10, muted: true });
  }
  // Repères au-dessus de l'axe, chacun sur son niveau.
  marks.forEach((m) => {
    const n = m.node!, x = X(dateOf(n)![0]);
    const lv = level.get(m.id)!;
    const y = axisY - 26 - lv * LH - 20;
    s.lines.push({ id: `m-${n.id}`, d: seg([x, axisY], [x, y + 22]), kind: "grid" });
    s.boxes.push({ id: `dot-${n.id}`, node: n.id, x: x - 5, y: axisY - 5, w: 10, h: 10, shape: n.kind === "jalon" ? "diamond" : "circle", tone: n.status, lines: [] });
    s.boxes.push({ id: n.id, node: n.id, x, y, w: W, h: 22, shape: n.kind === "jalon" ? "pill" : "rect", tone: n.status, lines: [clip(n.title, W - 12, 11)], title: tip(n, input), key: n.is_key_point });
  });
  // Le premier niveau peut sortir par le haut : on décale tout vers le bas si besoin.
  const minY = Math.min(...s.boxes.map((b) => b.y), ...s.labels.map((l) => l.y - 12));
  if (minY < 20) {
    const dy = 20 - minY;
    for (const b of s.boxes) b.y += dy;
    for (const l of s.labels) l.y += dy;
    s.lines = s.lines.map((l) => ({ ...l, d: l.d.replace(/(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/g, (_m, a: string, b: string) => `${a},${r1(Number(b) + dy)}`) }));
  }
  return fit(s);
}

// --- Analyse -----------------------------------------------------------------------------

/** Ishikawa : l'intervention en tête, une arête par phase en alternance haut et bas. */
function ishikawa(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const secs = sections(root);
  if (!secs.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const ROW = 24, SLOPE = 0.55;
  const bones = secs.map((sec) => ({ sec, tasks: leavesOf(sec).filter((l) => l !== sec) }));
  const len = (n: number) => Math.max(110, n * ROW + 50);
  const up = bones.filter((_, i) => i % 2 === 0);
  const hUp = Math.max(0, ...up.map((b) => len(b.tasks.length)));
  const pairs = Math.ceil(bones.length / 2);
  const SPACE = 300;
  const spineY = 40 + hUp;
  const x0 = 40, spineEnd = x0 + 60 + pairs * SPACE;
  s.lines.push({ id: "spine", d: seg([x0, spineY], [spineEnd, spineY]), kind: "bone", arrow: true });
  s.boxes.push({ id: "tete", x: spineEnd + 8, y: spineY - 32, w: 200, h: 64, shape: "note", tone: "root", lines: [clip(input.title, 180, 13), input.t("Intervention")], title: input.title });
  bones.forEach((b, i) => {
    const sign = i % 2 === 0 ? -1 : 1;
    const L = len(b.tasks.length);
    const bx = x0 + 60 + Math.floor(i / 2) * SPACE + SPACE - 40; // point d'attache sur l'épine
    const tx = bx - L * SLOPE, ty = spineY + sign * L;
    s.lines.push({ id: `b-${b.sec.id}`, d: seg([tx, ty], [bx, spineY]), kind: "bone" });
    s.boxes.push({ id: b.sec.id, node: b.sec.node?.id, x: tx - 80, y: sign < 0 ? ty - 34 : ty + 4, w: 160, h: 30, shape: "round", tone: "phase", lines: [clip(b.sec.title, 144, 12)], title: tip(b.sec.node, input) });
    b.tasks.forEach((tk, j) => {
      const along = 30 + j * ROW;
      const py = ty - sign * along, px = tx + (along / L) * (bx - tx);
      s.lines.push({ id: `sb-${tk.id}`, d: seg([px - 110, py], [px, py]), kind: "tree" });
      s.labels.push({ id: `st-${tk.id}`, x: px - 122, y: py - 4, text: clip(tk.title, 170, 11), anchor: "end", size: 11 });
      s.boxes.push({ id: tk.id, node: tk.id, x: px - 116, y: py - 4, w: 8, h: 8, shape: tk.node!.kind === "jalon" ? "diamond" : "circle", tone: tk.node!.status, lines: [], title: tip(tk.node!, input) });
    });
  });
  // Les libellés des petites arêtes sortent par la gauche : on décale tout si besoin.
  const minX = Math.min(...s.labels.map((l) => l.x - l.text.length * 6.2), ...s.boxes.map((b) => b.x));
  if (minX < 20) shift(s, 20 - minX, 0);
  return fit(s, 30);
}

/** Décale toute la scène (boîtes, textes, surfaces et traits). */
function shift(s: Scene, dx: number, dy: number) {
  for (const b of s.boxes) { b.x += dx; b.y += dy; }
  for (const l of s.labels) { l.x += dx; l.y += dy; }
  const move = (d: string) => {
    // Les chemins n'utilisent que des coordonnées absolues (M, L, C) sauf les surfaces : on décale chaque couple x,y.
    return d.replace(/(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/g, (_m, a: string, b: string) => `${r1(Number(a) + dx)},${r1(Number(b) + dy)}`);
  };
  s.lines = s.lines.map((l) => ({ ...l, d: move(l.d) }));
  s.areas = s.areas.map((a) => ({ ...a, d: move(a.d) }));
}

/** Matrice générique : une tête de colonnes, des lignes, une case par croisement. */
function matrix(
  s: Scene,
  cols: { id: string; label: string; tone?: Tone }[],
  rows: { id: string; label: string; node?: string; head?: boolean; title?: string }[],
  cell: (row: string, col: string) => { text: string; tone: Tone; heat?: number; title?: string } | null,
  opts: { first?: number; colW?: number; rowH?: number } = {},
) {
  const FIRST = opts.first ?? 280, CW = opts.colW ?? 96, RH = opts.rowH ?? 28, x0 = 20, y0 = 20, HEAD = 46;
  cols.forEach((c, i) => s.boxes.push({ id: `c-${c.id}`, x: x0 + FIRST + i * CW + 2, y: y0, w: CW - 4, h: HEAD - 6, shape: "round", tone: c.tone ?? "root", lines: [clip(c.label, CW - 12, 11)], title: c.label }));
  rows.forEach((r, j) => {
    const y = y0 + HEAD + j * RH;
    if (r.head) s.areas.push({ id: `rh-${r.id}`, d: `M${x0},${y} h${FIRST + cols.length * CW} v${RH} h${-(FIRST + cols.length * CW)} Z`, tone: "lane" });
    s.boxes.push({ id: `r-${r.id}`, node: r.node, x: x0, y: y + 2, w: FIRST - 6, h: RH - 4, shape: "rect", tone: r.head ? "phase" : "neutral", lines: [clip(r.label, FIRST - 20, r.head ? 12 : 11)], title: r.title ?? r.label });
    cols.forEach((c, i) => {
      const v = cell(r.id, c.id);
      if (!v) return;
      s.boxes.push({ id: `x-${r.id}-${c.id}`, node: r.node, x: x0 + FIRST + i * CW + 2, y: y + 2, w: CW - 4, h: RH - 4, shape: "rect", tone: v.tone, heat: v.heat, lines: v.text ? [v.text] : [], title: v.title });
    });
    s.lines.push({ id: `rl-${r.id}`, d: seg([x0, y + RH], [x0 + FIRST + cols.length * CW, y + RH]), kind: "grid" });
  });
  return fit(s);
}

/** Matrice d'affectation : R pour le responsable, P pour les autres personnes affectées. */
function raci(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const secs = sections(root);
  const people = new Set<string>();
  walk(root, (t) => t.node?.assignees.forEach((a) => people.add(a.user_id)));
  if (!people.size) return { ...s, empty: input.t("Personne n'est encore affecté aux tâches.") };
  const cols = [...people].sort((a, b) => input.nameOf(a).localeCompare(input.nameOf(b))).map((id) => ({ id, label: input.nameOf(id) }));
  const rows: { id: string; label: string; node?: string; head?: boolean }[] = [];
  for (const sec of secs) {
    rows.push({ id: sec.id, label: sec.title, node: sec.node?.id, head: true });
    for (const l of leavesOf(sec)) if (l !== sec) rows.push({ id: l.id, label: l.title, node: l.id });
  }
  const byId = new Map(input.nodes.map((n) => [n.id, n]));
  return matrix(s, cols, rows, (r, c) => {
    const n = byId.get(r);
    const a = n?.assignees.find((x) => x.user_id === c);
    if (!n || !a) return null;
    return { text: a.is_lead ? "R" : "P", tone: a.is_lead ? "accent" : "neutral", title: `${input.nameOf(c)} · ${a.is_lead ? input.t("responsable") : input.t("participant")}` };
  });
}

/** Carte de charge : tâches et heures prévues par personne et par phase. */
function charge(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const secs = sections(root);
  const load = new Map<string, { n: number; min: number }>();
  const people = new Set<string>();
  for (const sec of secs) for (const l of leavesOf(sec)) {
    if (l === sec) continue;
    const n = l.node!;
    const who = n.assignees.length ? n.assignees.map((a) => a.user_id) : [NOBODY];
    for (const p of who) {
      people.add(p);
      const k = `${p}|${sec.id}`;
      const cur = load.get(k) ?? { n: 0, min: 0 };
      load.set(k, { n: cur.n + 1, min: cur.min + (n.duration_min ?? (n.kind === "jalon" ? 0 : 60)) });
    }
  }
  if (!load.size) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const max = Math.max(...[...load.values()].map((v) => v.min), 1);
  const rows = [...people].sort((a, b) => (a === NOBODY ? 1 : b === NOBODY ? -1 : input.nameOf(a).localeCompare(input.nameOf(b))))
    .map((p) => ({ id: p, label: p === NOBODY ? input.t("Sans intervenant") : input.nameOf(p) }));
  const cols = secs.map((sec) => ({ id: sec.id, label: sec.title, tone: "phase" as Tone }));
  return matrix(s, cols, rows, (r, c) => {
    const v = load.get(`${r}|${c}`);
    if (!v) return null;
    return { text: `${v.n} · ${fmtMin(v.min, input.t("j"))}`, tone: "accent", heat: 0.15 + (0.85 * v.min) / max, title: input.t("{n} tâche(s), {d} prévues", { n: v.n, d: fmtMin(v.min, input.t("j")) }) };
  }, { first: 200, colW: 130, rowH: 34 });
}

/** Matrice phases × statuts, plus le total et l'avancement de chaque phase. */
function phasesStatuts(input: DiagramInput): Scene {
  const s = scene();
  const root = buildTree(input);
  const secs = sections(root);
  if (!secs.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const counts = new Map<string, Record<Status, number>>();
  let max = 1;
  for (const sec of secs) {
    const c: Record<Status, number> = { a_faire: 0, en_cours: 0, termine: 0, bloque: 0 };
    for (const l of leavesOf(sec)) if (l !== sec || !sec.kids.length) c[l.node!.status]++;
    counts.set(sec.id, c);
    max = Math.max(max, ...Object.values(c));
  }
  const cols: { id: string; label: string; tone?: Tone }[] = [
    ...STATUS_ORDER.map((st) => ({ id: st, label: input.statusLabel(st), tone: st as Tone })),
    { id: "total", label: input.t("Total") }, { id: "pct", label: input.t("Avancement") },
  ];
  const rows = secs.map((sec) => ({ id: sec.id, label: sec.title, node: sec.node?.id }));
  return matrix(s, cols, rows, (r, c) => {
    const v = counts.get(r)!;
    if (c === "total") return { text: String(STATUS_ORDER.reduce((a, st) => a + v[st], 0)), tone: "neutral" };
    if (c === "pct") { const p = input.pct?.get(r); return { text: p === undefined ? "" : `${p} %`, tone: "neutral" }; }
    const n = v[c as Status];
    return n ? { text: String(n), tone: c as Status, heat: 0.15 + (0.85 * n) / max } : null;
  }, { first: 260, colW: 104, rowH: 32 });
}

/** Anneau : la répartition des tâches feuilles par statut, avec la légende. */
function anneau(input: DiagramInput): Scene {
  const s = scene();
  const leaves = leavesOf(buildTree(input));
  if (!leaves.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const R = 150, r0 = 92, cx = 40 + R, cy = 40 + R;
  const total = leaves.length;
  let a = -Math.PI / 2;
  const pt = (r: number, ang: number) => `${r1(cx + r * Math.cos(ang))},${r1(cy + r * Math.sin(ang))}`;
  STATUS_ORDER.forEach((st, i) => {
    const n = leaves.filter((l) => l.node!.status === st).length;
    const y = 60 + i * 44;
    s.boxes.push({ id: `lg-${st}`, x: cx + R + 50, y, w: 18, h: 18, shape: "round", tone: st, lines: [], heat: 1 });
    s.labels.push({ id: `lt-${st}`, x: cx + R + 78, y: y + 14, text: `${input.statusLabel(st)} : ${n} (${Math.round((100 * n) / total)} %)`, size: 13 });
    if (!n) return;
    const b = a + (2 * Math.PI * n) / total - (n === total ? 1e-4 : 0);
    const large = b - a > Math.PI ? 1 : 0;
    s.areas.push({ id: `arc-${st}`, d: `M${pt(R, a)} A${R},${R} 0 ${large},1 ${pt(R, b)} L${pt(r0, b)} A${r0},${r0} 0 ${large},0 ${pt(r0, a)} Z`, tone: st, title: `${input.statusLabel(st)} : ${n}` });
    a = b;
  });
  const done = leaves.filter((l) => l.node!.status === "termine").length;
  s.labels.push({ id: "c1", x: cx, y: cy - 4, text: `${Math.round((100 * done) / total)} %`, anchor: "middle", size: 30, bold: true });
  s.labels.push({ id: "c2", x: cx, y: cy + 20, text: input.t("{done}/{total} tâches terminées", { done, total }), anchor: "middle", size: 11, muted: true });
  s.w = cx + R + 380; s.h = cy + R + 40;
  return s;
}

// --- Réseau ------------------------------------------------------------------------------

const MAP_TONE: Record<string, Tone> = { a_faire: "a_faire", bascule: "en_cours", valide: "termine", rollback: "bloque" };

/** Schéma réseau : un cœur, les réseaux du plan d'adressage, leurs équipements dessous. */
function topologie(input: DiagramInput): Scene {
  const s = scene();
  const plans = input.plans ?? [];
  if (!plans.length) return { ...s, empty: input.t("Aucun réseau dans le plan d'adressage de cette intervention.") };
  const maps = input.mappings ?? [];
  const W = 210, COL = W + 30, EH = 40, MAX = 14, x0 = 20;
  const total = plans.length * COL - 30;
  const coreX = x0 + total / 2 - 110, coreY = 20;
  s.boxes.push({ id: "coeur", x: Math.max(x0, coreX), y: coreY, w: 220, h: 56, shape: "round", tone: "root", lines: [clip(input.title, 200, 12), input.t("Cœur de réseau")], title: input.title });
  const busY = coreY + 56 + 30;
  if (plans.length > 1) s.lines.push({ id: "bus", d: seg([x0 + W / 2, busY], [x0 + (plans.length - 1) * COL + W / 2, busY]), kind: "tree" });
  s.lines.push({ id: "tronc", d: seg([Math.max(x0, coreX) + 110, coreY + 56], [Math.max(x0, coreX) + 110, busY]), kind: "tree" });
  plans.forEach((p, i) => {
    const x = x0 + i * COL, y = busY + 30;
    const vlan = p.new_vlan !== null ? `VLAN ${p.old_vlan !== null && p.old_vlan !== p.new_vlan ? `${p.old_vlan} → ` : ""}${p.new_vlan}` : "";
    s.lines.push({ id: `l-${p.id}`, d: seg([x + W / 2, busY], [x + W / 2, y]), kind: "tree" });
    s.boxes.push({ id: `plan-${p.id}`, x, y, w: W, h: 66, shape: "rect", tone: "plan",
      lines: [clip(p.label, W - 16, 12), `${p.old_cidr && p.old_cidr !== p.new_cidr ? `${p.old_cidr} → ` : ""}${p.new_cidr}`, [vlan, p.new_gateway ? `GW ${p.new_gateway}` : ""].filter(Boolean).join(" · ")],
      title: p.label });
    const mine = maps.filter((m) => m.subnet_plan_id === p.id).sort((a, b) => a.hostname.localeCompare(b.hostname));
    const shown = mine.slice(0, MAX);
    let ey = y + 66 + 18;
    shown.forEach((m) => {
      s.lines.push({ id: `el-${m.id}`, d: seg([x + 10, ey - 18 + (m === shown[0] ? 0 : 0)], [x + 10, ey + EH / 2], [x + 22, ey + EH / 2]), kind: "tree" });
      s.boxes.push({ id: `eq-${m.id}`, x: x + 22, y: ey, w: W - 22, h: EH - 6, shape: "rect", tone: MAP_TONE[m.status] ?? "a_faire",
        lines: [clip(`${m.hostname}${m.kind ? ` · ${m.kind}` : ""}`, W - 40, 11), clip(`${m.old_ip} → ${m.new_ip}`, W - 40, 10)], title: `${m.hostname} ${m.old_ip} → ${m.new_ip}` });
      ey += EH;
    });
    if (mine.length > MAX) s.labels.push({ id: `more-${p.id}`, x: x + 22, y: ey + 12, text: input.t("+ {n} autres équipements", { n: mine.length - MAX }), size: 11, muted: true });
    if (!mine.length) s.labels.push({ id: `none-${p.id}`, x: x + W / 2, y: ey + 8, text: input.t("Aucun équipement"), anchor: "middle", size: 11, muted: true });
  });
  return fit(s);
}

// --- Point d'entrée ----------------------------------------------------------------------

// Construit à la demande : diagramsPlanning.ts et diagramsPilotage.ts importent ce fichier, et
// peuvent être chargés avant lui (import circulaire).
let BUILDERS: Record<DiagramKind, (input: DiagramInput) => Scene> | null = null;
const builders = (): Record<DiagramKind, (input: DiagramInput) => Scene> => (BUILDERS ??= {
  organigramme, arbre, radial, treemap, soleil,
  logigramme, couloirs, sequence, etats,
  pert, precedences, frise,
  ishikawa, raci, charge, phases_statuts: phasesStatuts, anneau,
  topologie,
  ...PLANNING_BUILDERS,
  ...PILOTAGE_BUILDERS,
});

/** Dessine les données dans la forme demandée. */
export function buildDiagram(kind: DiagramKind, input: DiagramInput): Scene {
  return builders()[kind](input);
}

/** Ce dont un diagramme a besoin en plus des tâches, pour ne charger que l'utile. */
export const NEEDS: Partial<Record<DiagramKind, ("schedule" | "network" | "actuals" | "entries")[]>> = {
  pert: ["schedule"], frise: ["schedule"], sequence: ["schedule"], topologie: ["network"],
  gantt_detail: ["schedule"], gantt_phases: ["schedule"], gantt_personnes: ["schedule"], gantt_jalons: ["schedule"], roadmap: ["schedule"],
  gantt_reel: ["schedule", "actuals"], burndown: ["schedule", "actuals"], burnup: ["schedule", "actuals"], courbe_s: ["schedule", "actuals"],
  flux_cumules: ["schedule", "actuals"], histogramme: ["schedule"], pareto: ["schedule"], eisenhower: ["schedule"],
  matrice_risques: ["entries"], parties_prenantes: ["entries"], swot: ["entries"], itil_changements: ["entries"], carte_applicative: ["entries"],
};

/** Registre que l'on remplit sous le diagramme, pour ceux qui en dessinent un. */
export const REGISTER_OF: Partial<Record<DiagramKind, string>> = {
  matrice_risques: "risque", parties_prenantes: "partie_prenante", swot: "swot", itil_changements: "changement", carte_applicative: "application",
};
