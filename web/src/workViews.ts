// Logique des vues Liste, Tableau, Calendrier et Mes tâches.
//
// Toutes lisent les mêmes tâches que la carte : rien n'est recopié ni stocké à part, sauf les
// limites du tableau (partagées, sur l'intervention) et les choix d'affichage de chacun (dans le
// navigateur). Ce fichier n'a pas de dépendance, pour être testé tel quel (tests/vues.test.ts).

export type Status = "a_faire" | "en_cours" | "termine" | "bloque";
export const STATUS_ORDER: Status[] = ["a_faire", "en_cours", "bloque", "termine"];

export interface ViewNode {
  id: string;
  parent_id: string | null;
  position: number;
  kind: "phase" | "jalon" | "tache";
  title: string;
  status: Status;
  due_at: string | null;
  start_at: string | null;
  is_key_point: boolean;
  assignees: { user_id: string; is_lead: boolean }[];
  /** Priorité (must, should, could, wont), vide tant qu'elle n'est pas choisie. */
  moscow?: string | null;
}

/** Vue choisie dans la barre d'outils de l'intervention. */
export type WorkView = "carte" | "arbre" | "liste" | "tableau" | "calendrier" | "diagramme" | "charge" | "recette";
export const WORK_VIEWS: WorkView[] = ["carte", "arbre", "liste", "tableau", "calendrier", "diagramme", "charge", "recette"];
export const isWorkView = (v: unknown): v is WorkView => typeof v === "string" && (WORK_VIEWS as string[]).includes(v);

// --- Arbre ----------------------------------------------------------------------------------

export interface Row<N extends ViewNode = ViewNode> {
  node: N;
  depth: number;
  /** Phase (ou tâche de premier niveau) qui contient la ligne. */
  rootId: string;
  kids: number;
}

/** Les tâches dans l'ordre de lecture de la carte : chaque parent puis ses enfants, par position. */
export function treeOrder<N extends ViewNode>(all: N[]): Row<N>[] {
  const kids = new Map<string | null, N[]>();
  const ids = new Set(all.map((n) => n.id));
  for (const n of all) {
    // Un parent absent (supprimé entre deux lectures) : la tâche remonte à la racine plutôt que de disparaître.
    const p = n.parent_id && ids.has(n.parent_id) ? n.parent_id : null;
    kids.set(p, [...(kids.get(p) ?? []), n]);
  }
  for (const list of kids.values()) list.sort((a, b) => a.position - b.position || a.title.localeCompare(b.title));
  const out: Row<N>[] = [];
  const seen = new Set<string>();
  const walk = (parent: string | null, depth: number, rootId: string | null) => {
    for (const n of kids.get(parent) ?? []) {
      if (seen.has(n.id)) continue;
      seen.add(n.id);
      out.push({ node: n, depth, rootId: rootId ?? n.id, kids: kids.get(n.id)?.length ?? 0 });
      walk(n.id, depth + 1, rootId ?? n.id);
    }
  };
  walk(null, 0, null);
  return out;
}

/** Titres des ancêtres d'une tâche, de la racine au parent direct. */
export function pathOf(id: string, byId: Map<string, ViewNode>): string[] {
  const out: string[] = [];
  let cur = byId.get(id)?.parent_id ?? null;
  while (cur && out.length < 30) {
    const p = byId.get(cur);
    if (!p) break;
    out.unshift(p.title);
    cur = p.parent_id;
  }
  return out;
}

/**
 * Phase qui contient une tâche : la plus proche au-dessus d'elle. Une carte sans phase (tâches
 * rangées sous une simple tâche racine) se découpe par les enfants directs de sa racine.
 */
export function phaseOf(id: string, byId: Map<string, ViewNode>): string | null {
  const chain: ViewNode[] = [];
  for (let p = byId.get(id)?.parent_id ? byId.get(byId.get(id)!.parent_id!) : undefined; p && chain.length < 50; p = p.parent_id ? byId.get(p.parent_id) : undefined) chain.push(p);
  const phase = chain.find((p) => p.kind === "phase");
  if (phase) return phase.id;
  if (!chain.length) return null;
  // Pas de phase : sous une racine unique, on prend le niveau juste en dessous.
  return chain.length >= 2 ? chain[chain.length - 2].id : chain[0].id;
}

// --- Filtres communs ------------------------------------------------------------------------

/** Filtre partagé par la liste, le tableau et le calendrier. */
export interface Filter {
  text: string;
  /** Une personne, "" pour tout le monde, ou NOBODY pour les tâches sans personne. */
  person: string;
  hideDone: boolean;
}
export const NO_FILTER: Filter = { text: "", person: "", hideDone: false };
export const NOBODY_KEY = "__personne__";

const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export function matches(n: ViewNode, f: Filter): boolean {
  if (f.hideDone && n.status === "termine") return false;
  if (f.person === NOBODY_KEY ? n.assignees.length > 0 : f.person && !n.assignees.some((a) => a.user_id === f.person)) return false;
  if (f.text.trim() && !fold(n.title).includes(fold(f.text.trim()))) return false;
  return true;
}

export const isFiltered = (f: Filter) => !!(f.text.trim() || f.person || f.hideDone);

/**
 * Lignes de la liste après filtre. Une tâche retenue garde ses ancêtres, pour qu'on sache
 * toujours où elle se trouve ; sans filtre, tout passe.
 */
export function filterRows<N extends ViewNode>(rows: Row<N>[], f: Filter): Row<N>[] {
  if (!isFiltered(f)) return rows;
  const byId = new Map(rows.map((r) => [r.node.id, r.node]));
  const keep = new Set<string>();
  for (const r of rows) {
    if (!matches(r.node, f)) continue;
    for (let n: ViewNode | undefined = r.node; n && !keep.has(n.id); n = n.parent_id ? byId.get(n.parent_id) : undefined) keep.add(n.id);
  }
  return rows.filter((r) => keep.has(r.node.id));
}

/** Lignes masquées parce qu'un de leurs ancêtres est replié. */
export function hideCollapsed<N extends ViewNode>(rows: Row<N>[], collapsed: Set<string>): Row<N>[] {
  const out: Row<N>[] = [];
  let skipBelow: number | null = null;
  for (const r of rows) {
    if (skipBelow !== null && r.depth > skipBelow) continue;
    skipBelow = null;
    out.push(r);
    if (collapsed.has(r.node.id) && r.kids > 0) skipBelow = r.depth;
  }
  return out;
}

// --- Tableau --------------------------------------------------------------------------------

/**
 * Cartes du tableau : les tâches qui se font vraiment, c'est-à-dire sans sous-tâche, hors
 * phases vides. Une tâche maître avance avec ses sous-tâches, elle ne se glisse pas à part.
 */
export function boardItems<N extends ViewNode>(all: N[]): N[] {
  const parents = new Set(all.map((n) => n.parent_id).filter(Boolean));
  return all.filter((n) => !parents.has(n.id) && n.kind !== "phase");
}

export type Lanes = "aucun" | "personne" | "phase";
export const isLanes = (v: unknown): v is Lanes => v === "aucun" || v === "personne" || v === "phase";

export interface Lane<N extends ViewNode = ViewNode> {
  /** Personne, phase, ou "" pour le couloir unique ; NOBODY_KEY pour les tâches sans personne. */
  key: string;
  cells: Record<Status, N[]>;
  count: number;
}

const emptyCells = <N>(): Record<Status, N[]> => ({ a_faire: [], en_cours: [], bloque: [], termine: [] });

/**
 * Range les cartes par couloir et par colonne de statut. Par personne, une tâche suit son
 * responsable, sinon la première personne affectée ; par phase, la tâche de premier niveau
 * qui la contient. L'ordre des couloirs suit celui donné (personnes, phases), le couloir
 * « sans personne » en dernier.
 */
export function boardLanes<N extends ViewNode>(items: N[], all: ViewNode[], lanes: Lanes, order: string[] = []): Lane<N>[] {
  const byId = new Map(all.map((n) => [n.id, n]));
  const rank = new Map(all.map((n, i) => [n.id, i]));
  const keyOf = (n: N): string => {
    if (lanes === "personne") {
      const a = n.assignees.find((x) => x.is_lead) ?? n.assignees[0];
      return a ? a.user_id : NOBODY_KEY;
    }
    if (lanes === "phase") return phaseOf(n.id, byId) ?? NOBODY_KEY;
    return "";
  };
  const map = new Map<string, Lane<N>>();
  for (const n of items) {
    const k = keyOf(n);
    let lane = map.get(k);
    if (!lane) { lane = { key: k, cells: emptyCells<N>(), count: 0 }; map.set(k, lane); }
    lane.cells[n.status].push(n);
    lane.count += 1;
  }
  // Dans une colonne : en retard et proches d'abord, puis l'ordre de la carte.
  for (const lane of map.values()) {
    for (const s of STATUS_ORDER) {
      lane.cells[s].sort((a, b) => {
        const da = a.due_at ? Date.parse(a.due_at) : Infinity, db = b.due_at ? Date.parse(b.due_at) : Infinity;
        return da - db || (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0);
      });
    }
  }
  const pos = (k: string) => {
    if (k === NOBODY_KEY) return Number.MAX_SAFE_INTEGER;
    const i = order.indexOf(k);
    return i >= 0 ? i : lanes === "phase" ? (rank.get(k) ?? 0) : order.length;
  };
  const out = [...map.values()].sort((a, b) => pos(a.key) - pos(b.key));
  // Le tableau garde au moins un couloir, pour qu'on voie ses colonnes même vide.
  return out.length ? out : [{ key: lanes === "aucun" ? "" : NOBODY_KEY, cells: emptyCells<N>(), count: 0 }];
}

export type Wip = "libre" | "plein" | "depasse";
/** Où en est une colonne par rapport à sa limite (pas de limite : toujours libre). */
export function wipState(count: number, limit: number | null | undefined): Wip {
  if (!limit) return "libre";
  return count > limit ? "depasse" : count === limit ? "plein" : "libre";
}

// --- Calendrier -----------------------------------------------------------------------------

const pad = (n: number) => String(n).padStart(2, "0");
/** Jour local au format AAAA-MM-JJ. */
export const dayKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const fromKey = (k: string) => { const [y, m, d] = k.split("-").map(Number); return new Date(y, m - 1, d); };

/** Lundi de la semaine du jour donné. */
export function mondayOf(d: Date): Date {
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  x.setDate(x.getDate() - ((x.getDay() + 6) % 7));
  return x;
}

/** Les jours affichés pour un mois : semaines entières du lundi au dimanche (5 ou 6 semaines). */
export function monthDays(year: number, month: number): Date[] {
  const first = mondayOf(new Date(year, month, 1));
  const last = new Date(year, month + 1, 0);
  const out: Date[] = [];
  for (let d = new Date(first); d <= last || out.length % 7 !== 0; d.setDate(d.getDate() + 1)) out.push(new Date(d));
  return out;
}

export function weekDays(d: Date): Date[] {
  const m = mondayOf(d);
  return Array.from({ length: 7 }, (_, i) => new Date(m.getFullYear(), m.getMonth(), m.getDate() + i));
}

/** Date qui place une tâche dans le calendrier : son échéance, sinon son début. */
export const calendarDate = (n: Pick<ViewNode, "due_at" | "start_at">) => n.due_at ?? n.start_at;

export function byDay<N extends ViewNode>(nodes: N[]): Map<string, N[]> {
  const out = new Map<string, N[]>();
  for (const n of nodes) {
    const at = calendarDate(n);
    if (!at) continue;
    const k = dayKey(new Date(at));
    out.set(k, [...(out.get(k) ?? []), n]);
  }
  for (const list of out.values()) list.sort((a, b) => Date.parse(calendarDate(a)!) - Date.parse(calendarDate(b)!));
  return out;
}

/**
 * Nouvelle date quand on glisse une tâche sur un autre jour : même heure qu'avant, ou 17 h
 * pour une tâche qui n'avait pas encore d'échéance.
 */
export function moveToDay(previous: string | null, key: string): string {
  const d = fromKey(key);
  if (previous) {
    const p = new Date(previous);
    d.setHours(p.getHours(), p.getMinutes(), 0, 0);
  } else {
    d.setHours(17, 0, 0, 0);
  }
  return d.toISOString();
}

// --- Mes tâches -----------------------------------------------------------------------------

export type Bucket = "retard" | "aujourdhui" | "semaine" | "plus_tard" | "sans_date" | "termine";
export const BUCKETS: Bucket[] = ["retard", "aujourdhui", "semaine", "plus_tard", "sans_date", "termine"];

/** Range une tâche selon sa date : en retard, aujourd'hui, cette semaine (jusqu'à dimanche), plus tard. */
export function bucketOf(n: { status: Status; due_at: string | null; start_at: string | null }, now = new Date()): Bucket {
  if (n.status === "termine") return "termine";
  const at = n.due_at ?? n.start_at;
  if (!at) return "sans_date";
  const when = new Date(at);
  const today = dayKey(now), k = dayKey(when);
  if (n.due_at && when.getTime() < now.getTime() && k !== today) return "retard";
  if (n.due_at && when.getTime() < now.getTime()) return "aujourdhui";
  if (k < today) return n.due_at ? "retard" : "aujourdhui";
  if (k === today) return "aujourdhui";
  const sunday = weekDays(now)[6];
  return k <= dayKey(sunday) ? "semaine" : "plus_tard";
}

// --- Liste en tableau -----------------------------------------------------------------------

/** Regroupement de la liste : par phase (l'arbre de la carte) ou à plat par un critère. */
export type ListGroup = "phase" | "personne" | "statut" | "priorite" | "echeance";
export const LIST_GROUPS: ListGroup[] = ["phase", "personne", "statut", "priorite", "echeance"];
export const isListGroup = (v: unknown): v is ListGroup => typeof v === "string" && (LIST_GROUPS as string[]).includes(v);

/** Tri des lignes : l'ordre de la carte, ou un critère appliqué entre tâches sœurs. */
export type ListSort = "carte" | "echeance" | "priorite" | "nom" | "statut";
export const LIST_SORTS: ListSort[] = ["carte", "echeance", "priorite", "nom", "statut"];
export const isListSort = (v: unknown): v is ListSort => typeof v === "string" && (LIST_SORTS as string[]).includes(v);

export const PRIORITIES = ["must", "should", "could", "wont"] as const;
const prioRank = (p: string | null | undefined) => { const i = (PRIORITIES as readonly string[]).indexOf(p ?? ""); return i < 0 ? 9 : i; };
const dueRank = (n: ViewNode) => (n.due_at ? Date.parse(n.due_at) : Number.POSITIVE_INFINITY);

/** Comparateur d'un tri ; null pour garder l'ordre de la carte. */
export function sorter(sort: ListSort): ((a: ViewNode, b: ViewNode) => number) | null {
  switch (sort) {
    case "echeance": return (a, b) => dueRank(a) - dueRank(b);
    case "priorite": return (a, b) => prioRank(a.moscow) - prioRank(b.moscow) || dueRank(a) - dueRank(b);
    case "nom": return (a, b) => a.title.localeCompare(b.title, undefined, { sensitivity: "base", numeric: true });
    case "statut": return (a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status);
    default: return null;
  }
}

/** Ordre de lecture de la carte, les tâches sœurs triées par le critère (la position départage). */
export function sortedTree<N extends ViewNode>(all: N[], sort: ListSort): Row<N>[] {
  const rows = treeOrder(all);
  const cmp = sorter(sort);
  if (!cmp) return rows;
  // On retrie chaque fratrie en gardant chaque tâche collée à ses descendants.
  const kids = new Map<string | null, Row<N>[]>();
  const ids = new Set(all.map((n) => n.id));
  for (const r of rows) {
    const p = r.node.parent_id && ids.has(r.node.parent_id) ? r.node.parent_id : null;
    kids.set(p, [...(kids.get(p) ?? []), r]);
  }
  const out: Row<N>[] = [];
  const walk = (parent: string | null) => {
    const list = [...(kids.get(parent) ?? [])];
    // Les phases gardent leur ordre : ce sont les étapes de l'intervention.
    if (parent !== null || !list.every((r) => r.node.kind === "phase")) list.sort((a, b) => cmp(a.node, b.node));
    for (const r of list) { out.push(r); walk(r.node.id); }
  };
  walk(null);
  return out;
}

export interface ListSection<N extends ViewNode = ViewNode> {
  /** Phase, personne, statut, priorité ou tranche d'échéance ; LOOSE_KEY pour les tâches hors phase. */
  key: string;
  /** Nœud de la carte qui fait la section (regroupement par phase), sinon rien. */
  node: N | null;
  rows: Row<N>[];
  /** Tâches dans la section, avant repli. */
  count: number;
  done: number;
}
export const LOOSE_KEY = "__hors_phase__";

/**
 * Découpe la liste en sections. Par phase : chaque phase (ou tâche de premier niveau qui a des
 * enfants, sur une carte sans phase) avec ses descendants en arbre, la profondeur comptée sous
 * la section. Autrement : les tâches qui se font vraiment (sans sous-tâche), à plat.
 */
export function listSections<N extends ViewNode>(all: N[], opts: {
  group: ListGroup; sort: ListSort; filter: Filter; open: Set<string>; people?: string[]; now?: Date;
}): ListSection<N>[] {
  const { group, sort, filter } = opts;
  if (group === "phase") {
    const rows = filterRows(sortedTree(all, sort), filter);
    const byId = new Map(all.map((n) => [n.id, n]));
    const ancestors = (n: N): N[] => {
      const out: N[] = [];
      for (let p = n.parent_id ? byId.get(n.parent_id) : undefined; p && out.length < 50; p = p.parent_id ? byId.get(p.parent_id) : undefined) out.push(p);
      return out;
    };
    // Sections : les phases les plus hautes (une phase dans une phase reste une ligne), ou sur
    // une carte sans phase, les tâches de premier niveau qui ont des enfants.
    const hasPhase = all.some((n) => n.kind === "phase");
    const sectionIds = new Set(all.filter((n) => (hasPhase
      ? n.kind === "phase" && !ancestors(n).some((a) => a.kind === "phase")
      : !n.parent_id || !byId.has(n.parent_id)) && (hasPhase || all.some((k) => k.parent_id === n.id))).map((n) => n.id));
    // Ce qui est au-dessus des sections (le centre de la carte) n'est pas une ligne : c'est l'intervention elle-même.
    const above = new Set<string>();
    for (const id of sectionIds) for (const a of ancestors(byId.get(id)!)) if (!sectionIds.has(a.id)) above.add(a.id);
    const out: ListSection<N>[] = [];
    let loose: ListSection<N> | null = null;
    let cur: { sec: ListSection<N>; depth: number } | null = null;
    for (const r of rows) {
      if (above.has(r.node.id)) continue;
      if (sectionIds.has(r.node.id)) {
        const sec: ListSection<N> = { key: r.node.id, node: r.node, rows: [], count: 0, done: 0 };
        out.push(sec);
        cur = { sec, depth: r.depth };
        continue;
      }
      if (!cur || r.depth <= cur.depth || cur.sec === loose) {
        if (!loose) { loose = { key: LOOSE_KEY, node: null, rows: [], count: 0, done: 0 }; out.unshift(loose); }
        // Hors phase, la profondeur part du premier niveau qui n'est pas le centre de la carte.
        const lift = ancestors(r.node).filter((a) => above.has(a.id)).length;
        loose.rows.push({ ...r, depth: Math.max(0, r.depth - lift) });
        cur = { sec: loose, depth: -1 };
        continue;
      }
      cur.sec.rows.push({ ...r, depth: r.depth - cur.depth - 1 });
    }
    for (const s of out) {
      s.count = s.rows.length;
      s.done = s.rows.filter((r) => r.node.status === "termine").length;
      // Les sous-tâches restent repliées tant qu'on n'ouvre pas leur tâche ; un filtre ouvre tout.
      if (!isFiltered(filter)) s.rows = showOpen(s.rows, opts.open);
    }
    return out;
  }
  const byId = new Map(all.map((n) => [n.id, n]));
  const items = boardItems(all).filter((n) => matches(n, filter));
  const keyOf = (n: N): string => {
    switch (group) {
      case "personne": { const a = n.assignees.find((x) => x.is_lead) ?? n.assignees[0]; return a ? a.user_id : NOBODY_KEY; }
      case "statut": return n.status;
      case "priorite": return n.moscow ?? "none";
      default: return bucketOf(n, opts.now);
    }
  };
  const order: string[] =
    group === "statut" ? STATUS_ORDER
      : group === "priorite" ? [...PRIORITIES, "none"]
        : group === "echeance" ? BUCKETS
          : [...(opts.people ?? []), NOBODY_KEY];
  const map = new Map<string, N[]>();
  for (const n of items) { const k = keyOf(n); map.set(k, [...(map.get(k) ?? []), n]); }
  const rank = new Map(treeOrder(all).map((r, i) => [r.node.id, i]));
  const cmp = sorter(sort) ?? ((a: ViewNode, b: ViewNode) => (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0));
  const pos = (k: string) => { const i = order.indexOf(k); return i < 0 ? order.length - 1.5 : i; };
  return [...map.entries()]
    .sort((a, b) => pos(a[0]) - pos(b[0]))
    .map(([key, list]) => {
      list.sort((a, b) => cmp(a, b) || (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0));
      return {
        key, node: null, count: list.length, done: list.filter((n) => n.status === "termine").length,
        rows: list.map((n) => ({ node: n, depth: 0, rootId: phaseOf(n.id, byId as Map<string, ViewNode>) ?? n.id, kids: 0 })),
      };
    });
}

/** Ne garde que les lignes dont tous les ancêtres (dans la section) sont ouverts. */
export function showOpen<N extends ViewNode>(rows: Row<N>[], open: Set<string>): Row<N>[] {
  const out: Row<N>[] = [];
  let skipBelow: number | null = null;
  for (const r of rows) {
    if (skipBelow !== null && r.depth > skipBelow) continue;
    skipBelow = null;
    out.push(r);
    if (r.kids > 0 && !open.has(r.node.id)) skipBelow = r.depth;
  }
  return out;
}

// --- Accueil --------------------------------------------------------------------------------

/** Période de l'accueil : la semaine (du lundi au dimanche) ou le mois en cours. */
export type HomePeriod = "semaine" | "mois";
export function periodBounds(period: HomePeriod, now = new Date()): { start: Date; end: Date } {
  if (period === "mois") return { start: new Date(now.getFullYear(), now.getMonth(), 1), end: new Date(now.getFullYear(), now.getMonth() + 1, 1) };
  const start = mondayOf(now);
  return { start, end: new Date(start.getFullYear(), start.getMonth(), start.getDate() + 7) };
}

export type HomeTab = "a_venir" | "en_retard" | "terminees";
/** Onglet de « Mes tâches » sur l'accueil. Les tâches sans date vont dans « À venir ». */
export function homeTabOf(n: { status: Status; due_at: string | null }, now = new Date()): HomeTab {
  if (n.status === "termine") return "terminees";
  return n.due_at && Date.parse(n.due_at) < now.getTime() ? "en_retard" : "a_venir";
}

/** Salutation selon l'heure : bonjour jusqu'à midi, bon après-midi jusqu'à 18 h, bonsoir ensuite. */
export function greetingOf(now = new Date()): "Bonjour" | "Bon après-midi" | "Bonsoir" {
  const h = now.getHours();
  return h < 12 ? "Bonjour" : h < 18 ? "Bon après-midi" : "Bonsoir";
}

/** Widgets de l'accueil, dans l'ordre choisi, avec leur largeur. */
export type WidgetId = "taches" | "interventions" | "personnes" | "echeances" | "notes";
export const WIDGETS: WidgetId[] = ["taches", "interventions", "personnes", "echeances", "notes"];
export interface WidgetSlot { id: WidgetId; wide: boolean }
export const DEFAULT_WIDGETS: WidgetSlot[] = [
  { id: "taches", wide: false }, { id: "interventions", wide: false }, { id: "personnes", wide: false },
];
export function isWidgetSlots(v: unknown): v is WidgetSlot[] {
  if (!Array.isArray(v) || v.length > WIDGETS.length) return false;
  const seen = new Set<string>();
  return v.every((x) => {
    if (!x || typeof x !== "object") return false;
    const { id, wide } = x as Record<string, unknown>;
    if (typeof id !== "string" || !(WIDGETS as string[]).includes(id) || seen.has(id) || typeof wide !== "boolean") return false;
    seen.add(id);
    return true;
  });
}
/** Déplace un widget d'un cran (−1 vers le haut, +1 vers le bas). */
export function moveWidget(slots: WidgetSlot[], id: WidgetId, by: -1 | 1): WidgetSlot[] {
  const i = slots.findIndex((s) => s.id === id), j = i + by;
  if (i < 0 || j < 0 || j >= slots.length) return slots;
  const out = [...slots];
  [out[i], out[j]] = [out[j], out[i]];
  return out;
}

/** Interventions récentes : celles ouvertes dernièrement d'abord, puis les autres dans l'ordre reçu. */
export function recentFirst<P extends { id: string }>(list: P[], recents: string[]): P[] {
  const rank = new Map(recents.map((id, i) => [id, i]));
  return [...list].sort((a, b) => (rank.get(a.id) ?? 1e6) - (rank.get(b.id) ?? 1e6));
}
