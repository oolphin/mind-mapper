// Logique de la vue Arbre : toutes les tâches en arborescence, avec des colonnes et des filtres
// plus fins que ceux des autres vues (échéance, priorité minimale, statut, type, texte cherché
// aussi dans la check-list).
//
// Une tâche retenue par les filtres garde ses ancêtres, affichés en retrait, pour qu'on sache
// toujours où elle se trouve. Pas de dépendance ici : testé tel quel (tests/arbre.test.ts).
import { NOBODY_KEY, PRIORITIES, type Row, type Status, STATUS_ORDER, type ViewNode } from "./workViews.ts";

export interface TreeNode extends ViewNode {
  duration_min?: number | null;
  checklist?: { label: string; is_done: boolean }[];
}

/** Ce que montre la liste déroulante « Afficher ». */
export type TreeShow = "toutes" | "ouvertes" | "terminees" | "retard" | "bloquees" | "cles";
export const TREE_SHOWS: TreeShow[] = ["toutes", "ouvertes", "terminees", "retard", "bloquees", "cles"];
/** Fenêtre d'échéance. */
export type TreeDue = "" | "depassee" | "aujourdhui" | "semaine" | "mois" | "sans";
export const TREE_DUES: TreeDue[] = ["", "depassee", "aujourdhui", "semaine", "mois", "sans"];

export interface TreeFilter {
  show: TreeShow;
  /** Cherché dans le nom et dans les points de check-list. */
  text: string;
  due: TreeDue;
  /** Priorité minimale : must, should ou could ; vide pour toutes. */
  prio: string;
  /** Une personne, NOBODY_KEY pour les tâches sans personne, vide pour tout le monde. */
  person: string;
  status: Status | "";
  kind: ViewNode["kind"] | "";
}
export const NO_TREE_FILTER: TreeFilter = { show: "toutes", text: "", due: "", prio: "", person: "", status: "", kind: "" };

export function isTreeFilter(v: unknown): v is TreeFilter {
  if (!v || typeof v !== "object") return false;
  const f = v as Record<string, unknown>;
  return TREE_SHOWS.includes(f.show as TreeShow) && typeof f.text === "string" && TREE_DUES.includes(f.due as TreeDue)
    && typeof f.prio === "string" && typeof f.person === "string"
    && (f.status === "" || STATUS_ORDER.includes(f.status as Status))
    && (f.kind === "" || f.kind === "phase" || f.kind === "tache" || f.kind === "jalon");
}

export const isTreeFiltered = (f: TreeFilter) =>
  f.show !== "toutes" || !!f.text.trim() || !!f.due || !!f.prio || !!f.person || !!f.status || !!f.kind;

const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());

function dueOk(n: ViewNode, due: TreeDue, now: Date): boolean {
  if (!due) return true;
  if (due === "sans") return !n.due_at;
  if (!n.due_at) return false;
  const at = Date.parse(n.due_at);
  if (due === "depassee") return at < now.getTime() && n.status !== "termine";
  const from = startOfDay(now).getTime();
  const days = due === "aujourdhui" ? 1 : due === "semaine" ? 7 : 31;
  // « Cette semaine » et « ce mois » comprennent ce qui est déjà en retard : c'est à faire d'ici là.
  return at < from + days * 86400000 && (at >= from || n.status !== "termine");
}

export function treeMatches(n: TreeNode, f: TreeFilter, now = new Date()): boolean {
  switch (f.show) {
    case "ouvertes": if (n.status === "termine") return false; break;
    case "terminees": if (n.status !== "termine") return false; break;
    case "retard": if (!n.due_at || n.status === "termine" || Date.parse(n.due_at) >= now.getTime()) return false; break;
    case "bloquees": if (n.status !== "bloque") return false; break;
    case "cles": if (!n.is_key_point) return false; break;
  }
  if (f.status && n.status !== f.status) return false;
  if (f.kind && n.kind !== f.kind) return false;
  if (f.prio) {
    const limit = (PRIORITIES as readonly string[]).indexOf(f.prio);
    const mine = (PRIORITIES as readonly string[]).indexOf(n.moscow ?? "");
    if (limit >= 0 && (mine < 0 || mine > limit)) return false;
  }
  if (f.person === NOBODY_KEY ? n.assignees.length > 0 : f.person && !n.assignees.some((a) => a.user_id === f.person)) return false;
  if (!dueOk(n, f.due, now)) return false;
  const q = fold(f.text.trim());
  if (q && !fold(n.title).includes(q) && !(n.checklist ?? []).some((c) => fold(c.label).includes(q))) return false;
  return true;
}

export interface TreeRow<N extends TreeNode = TreeNode> extends Row<N> {
  /** Faux pour un ancêtre gardé seulement pour le contexte. */
  hit: boolean;
}

/** Lignes retenues, chacune avec ses ancêtres ; sans filtre, toutes les lignes sont des « hit ». */
export function filterTree<N extends TreeNode>(rows: Row<N>[], f: TreeFilter, now = new Date()): TreeRow<N>[] {
  if (!isTreeFiltered(f)) return rows.map((r) => ({ ...r, hit: true }));
  const byId = new Map(rows.map((r) => [r.node.id, r.node]));
  const hits = new Set<string>();
  const keep = new Set<string>();
  for (const r of rows) {
    if (!treeMatches(r.node, f, now)) continue;
    hits.add(r.node.id);
    for (let n: ViewNode | undefined = r.node; n && !keep.has(n.id); n = n.parent_id ? byId.get(n.parent_id) : undefined) keep.add(n.id);
  }
  return rows.filter((r) => keep.has(r.node.id)).map((r) => ({ ...r, hit: hits.has(r.node.id) }));
}

/**
 * Numéro court de chaque tâche, dans l'ordre de la carte (1, 2, 3…). Il ne change pas quand on
 * trie ou filtre : on peut dire « la 12 » au téléphone et tout le monde tombe sur la même ligne.
 */
export function shortIds(rows: Row[]): Map<string, number> {
  return new Map(rows.map((r, i) => [r.node.id, i + 1]));
}

/** Couleur de branche : l'index de la tâche de premier niveau qui la contient, pour la teinte du texte. */
export function branchIndex(rows: Row[]): Map<string, number> {
  const roots: string[] = [];
  for (const r of rows) if (!roots.includes(r.rootId)) roots.push(r.rootId);
  // Une carte à un seul centre colore par ses enfants directs, sinon tout aurait la même teinte.
  const single = roots.length === 1;
  const out = new Map<string, number>();
  let current = -1;
  for (const r of rows) {
    if (single) {
      if (r.depth === 0) { out.set(r.node.id, -1); continue; }
      if (r.depth === 1) current += 1;
      out.set(r.node.id, current);
    } else {
      out.set(r.node.id, roots.indexOf(r.rootId));
    }
  }
  return out;
}

/** Durée prévue d'une branche : la tâche elle-même si elle n'a pas d'enfant, sinon la somme de ses feuilles. */
export function branchMinutes<N extends TreeNode>(all: N[], value: (n: N) => number | null): Map<string, number | null> {
  const kids = new Map<string, N[]>();
  for (const n of all) if (n.parent_id) kids.set(n.parent_id, [...(kids.get(n.parent_id) ?? []), n]);
  const out = new Map<string, number | null>();
  const seen = new Set<string>();
  const walk = (n: N): number | null => {
    if (out.has(n.id)) return out.get(n.id)!;
    if (seen.has(n.id)) return null; // boucle : ne devrait pas arriver, on ne compte pas deux fois
    seen.add(n.id);
    const list = kids.get(n.id) ?? [];
    let v: number | null;
    if (!list.length) v = value(n);
    else {
      const parts = list.map(walk).filter((x): x is number => x !== null);
      v = parts.length ? parts.reduce((a, b) => a + b, 0) : null;
    }
    out.set(n.id, v);
    return v;
  };
  for (const n of all) walk(n);
  return out;
}

/** Colonnes de l'arbre qu'on peut trier par un clic sur leur titre. */
export type TreeSortKey = "" | "id" | "prio" | "pct" | "est" | "passe" | "debut" | "echeance" | "statut" | "titre";

/**
 * Retrie chaque fratrie selon une valeur, en gardant chaque tâche collée à ses descendants
 * (comme dans un explorateur de fichiers). Les valeurs vides vont en bas dans les deux sens.
 */
export function sortTree<N extends TreeNode>(rows: Row<N>[], key: (n: N) => number | string | null, desc: boolean): Row<N>[] {
  const ids = new Set(rows.map((r) => r.node.id));
  const kids = new Map<string | null, Row<N>[]>();
  for (const r of rows) {
    const p = r.node.parent_id && ids.has(r.node.parent_id) ? r.node.parent_id : null;
    kids.set(p, [...(kids.get(p) ?? []), r]);
  }
  const cmp = (a: Row<N>, b: Row<N>) => {
    const x = key(a.node), y = key(b.node);
    if (x === null && y === null) return 0;
    if (x === null) return 1;
    if (y === null) return -1;
    const d = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true, sensitivity: "base" });
    return desc ? -d : d;
  };
  const out: Row<N>[] = [];
  const walk = (p: string | null) => {
    for (const r of [...(kids.get(p) ?? [])].sort(cmp)) { out.push(r); walk(r.node.id); }
  };
  walk(null);
  return out;
}

/**
 * Temps écoulé sur une branche : de la première prise en main (la tâche ou une de ses
 * sous-tâches) à la dernière fin, ou jusqu'à maintenant si quelque chose est encore en cours.
 * C'est du temps de calendrier, pas des heures de travail : une tâche ouverte lundi et finie
 * mercredi affiche deux jours.
 */
export function elapsedMinutes<N extends TreeNode>(
  all: N[], actuals: Map<string, { started_at: string | null; finished_at: string | null }>, now = Date.now(),
): Map<string, number | null> {
  const kids = new Map<string, N[]>();
  for (const n of all) if (n.parent_id) kids.set(n.parent_id, [...(kids.get(n.parent_id) ?? []), n]);
  const span = new Map<string, { a: number; b: number } | null>();
  const visiting = new Set<string>();
  const walk = (n: N): { a: number; b: number } | null => {
    if (span.has(n.id)) return span.get(n.id)!;
    if (visiting.has(n.id)) return null;
    visiting.add(n.id);
    const own = actuals.get(n.id);
    const parts: { a: number; b: number }[] = [];
    if (own?.started_at) parts.push({ a: Date.parse(own.started_at), b: own.finished_at ? Date.parse(own.finished_at) : now });
    for (const k of kids.get(n.id) ?? []) { const s = walk(k); if (s) parts.push(s); }
    const v = parts.length ? { a: Math.min(...parts.map((p) => p.a)), b: Math.max(...parts.map((p) => p.b)) } : null;
    span.set(n.id, v);
    return v;
  };
  const out = new Map<string, number | null>();
  for (const n of all) {
    const s = walk(n);
    out.set(n.id, s && s.b >= s.a ? Math.round((s.b - s.a) / 60000) : null);
  }
  return out;
}

// --- Reclasser ------------------------------------------------------------------------------

/** Où une tâche va : son parent et son rang parmi ses sœurs (sans la compter elle-même). */
export interface Spot { parent: string | null; index: number }

type Placed = Pick<ViewNode, "id" | "parent_id" | "position" | "title">;

/** Les sœurs d'un parent, dans l'ordre affiché, sans la tâche donnée. */
export function sistersOf(all: Placed[], parent: string | null, without?: string): Placed[] {
  return all
    .filter((n) => (n.parent_id ?? null) === parent && n.id !== without)
    .sort((a, b) => a.position - b.position || a.title.localeCompare(b.title));
}

const isInside = (all: Placed[], id: string, ancestor: string): boolean => {
  const byId = new Map(all.map((n) => [n.id, n]));
  for (let cur = byId.get(id); cur && cur.parent_id; cur = byId.get(cur.parent_id)) if (cur.parent_id === ancestor) return true;
  return false;
};

/** Monter, descendre, indenter (sous la sœur du dessus) ou désindenter (après son parent). */
export function stepMove(all: Placed[], id: string, dir: "haut" | "bas" | "droite" | "gauche"): Spot | null {
  const n = all.find((x) => x.id === id);
  if (!n) return null;
  const parent = n.parent_id ?? null;
  const all2 = sistersOf(all, parent);
  const rank = all2.findIndex((x) => x.id === id);
  if (dir === "haut") return rank > 0 ? { parent, index: rank - 1 } : null;
  if (dir === "bas") return rank < all2.length - 1 ? { parent, index: rank + 1 } : null;
  if (dir === "droite") {
    if (rank <= 0) return null;
    const above = all2[rank - 1];
    return { parent: above.id, index: sistersOf(all, above.id).length };
  }
  if (!parent) return null;
  const p = all.find((x) => x.id === parent);
  if (!p) return null;
  const up = p.parent_id ?? null;
  return { parent: up, index: sistersOf(all, up, id).findIndex((x) => x.id === p.id) + 1 };
}

/** Zone de dépôt sur une ligne : au-dessus, dedans (dernière sous-tâche) ou en dessous. */
export type DropZone = "avant" | "dans" | "apres";
export function dropSpot(all: Placed[], dragged: string, target: string, zone: DropZone): Spot | null {
  if (dragged === target || isInside(all, target, dragged)) return null;
  const t = all.find((x) => x.id === target);
  if (!t) return null;
  if (zone === "dans") return { parent: t.id, index: sistersOf(all, t.id, dragged).length };
  const parent = t.parent_id ?? null;
  const rank = sistersOf(all, parent, dragged).findIndex((x) => x.id === target);
  return { parent, index: zone === "avant" ? rank : rank + 1 };
}

/** Rang actuel d'une tâche parmi ses sœurs (pour l'annulation). */
export function spotOf(all: Placed[], id: string): Spot | null {
  const n = all.find((x) => x.id === id);
  if (!n) return null;
  const parent = n.parent_id ?? null;
  return { parent, index: sistersOf(all, parent).findIndex((x) => x.id === id) };
}
