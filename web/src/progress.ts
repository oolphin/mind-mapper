// Calcul de l'avancement de la carte.
//
// Fichier sans dépendance (ni React, ni traduction) : il est testé tel quel par `npm test`.
//
// Règles, dans l'ordre :
//   1. Une tâche « Terminé » vaut 100 %, quoi qu'il reste dans sa check-list.
//   2. Une tâche qui a des sous-tâches vaut la moyenne de ses sous-tâches, pondérée par leur poids.
//      Sa propre check-list, si elle en a une, compte comme une sous-tâche de poids 1.
//   3. Une tâche sans sous-tâche vaut la part cochée de sa check-list.
//   4. Sans sous-tâche ni check-list : 0 % à faire ou bloquée, 50 % en cours.
// Un poids de 0 sort la tâche du calcul de son parent (elle garde son propre pourcentage).

export type State = "a_faire" | "en_cours" | "termine" | "bloque";

export interface ProgressInput {
  id: string;
  parent_id: string | null;
  status: State;
  title: string;
  due_at: string | null;
  weight?: number;
  checklist: { label: string; is_done: boolean; is_blocking?: boolean }[];
  assignees: { user_id: string; is_lead?: boolean }[];
}

export interface Progress {
  /** 0 à 1. */
  ratio: number;
  /** Arrondi à l'entier, jamais 100 tant que tout n'est pas fini. */
  pct: number;
  /** Couleur à afficher : l'état de la tâche, corrigé par ce qui se passe en dessous. */
  state: State;
  /** Tâches de la branche (la tâche elle-même comprise) finies / en tout. */
  tasksDone: number;
  tasksTotal: number;
  /** Points de check-list de la branche cochés / en tout. */
  itemsDone: number;
  itemsTotal: number;
  /** Tâches bloquées sous celle-ci (elle non comprise). */
  blockedBelow: number;
}

/** Arrondi qui n'affiche ni 0 % pour un tout petit début, ni 100 % pour un presque fini. */
export function toPct(ratio: number): number {
  if (ratio <= 0) return 0;
  if (ratio >= 1) return 100;
  return Math.min(99, Math.max(1, Math.round(ratio * 100)));
}

const weightOf = (n: ProgressInput) => (typeof n.weight === "number" && n.weight >= 0 ? n.weight : 1);

function childrenIndex<T extends ProgressInput>(all: T[]): Map<string | null, T[]> {
  const ids = new Set(all.map((n) => n.id));
  const kids = new Map<string | null, T[]>();
  for (const n of all) {
    // Un parent absent (filtré, supprimé entre deux lectures) : la tâche est traitée comme une racine.
    const p = n.parent_id && ids.has(n.parent_id) ? n.parent_id : null;
    const list = kids.get(p);
    if (list) list.push(n);
    else kids.set(p, [n]);
  }
  return kids;
}

/** Avancement de chaque tâche de la carte, par identifiant. */
export function computeProgress(all: ProgressInput[]): Map<string, Progress> {
  const kids = childrenIndex(all);
  const out = new Map<string, Progress>();
  const visiting = new Set<string>();

  const visit = (n: ProgressInput): Progress => {
    const known = out.get(n.id);
    if (known) return known;
    if (visiting.has(n.id)) return blank(n); // boucle dans les données : on ne tourne pas en rond
    visiting.add(n.id);
    const children = (kids.get(n.id) ?? []).map((k) => ({ node: k, p: visit(k) }));
    const done = n.checklist.filter((c) => c.is_done).length;
    const total = n.checklist.length;

    let ratio: number;
    if (n.status === "termine") ratio = 1;
    else if (children.length) {
      let sum = 0, weights = 0;
      for (const c of children) { const w = weightOf(c.node); sum += w * c.p.ratio; weights += w; }
      if (total) { sum += done / total; weights += 1; }
      ratio = weights ? sum / weights : own(n, done, total);
    } else ratio = own(n, done, total);

    const p: Progress = {
      ratio, pct: toPct(ratio), state: n.status,
      tasksDone: n.status === "termine" ? 1 : 0, tasksTotal: 1,
      itemsDone: done, itemsTotal: total, blockedBelow: 0,
    };
    for (const c of children) {
      p.tasksDone += c.p.tasksDone; p.tasksTotal += c.p.tasksTotal;
      p.itemsDone += c.p.itemsDone; p.itemsTotal += c.p.itemsTotal;
      p.blockedBelow += c.p.blockedBelow + (c.node.status === "bloque" ? 1 : 0);
    }
    p.state = displayState(n.status, ratio);
    visiting.delete(n.id);
    out.set(n.id, p);
    return p;
  };
  all.forEach(visit);
  return out;
}

function own(n: ProgressInput, done: number, total: number): number {
  if (total) return done / total;
  return n.status === "en_cours" ? 0.5 : 0;
}

function blank(n: ProgressInput): Progress {
  return { ratio: 0, pct: 0, state: n.status, tasksDone: 0, tasksTotal: 1, itemsDone: 0, itemsTotal: 0, blockedBelow: 0 };
}

/** Bloquée reste bloquée ; sinon, une tâche entamée passe « en cours » et une tâche à 100 % « terminée ». */
function displayState(status: State, ratio: number): State {
  if (status === "bloque" || status === "termine") return status;
  if (ratio >= 1) return "termine";
  if (ratio > 0 || status === "en_cours") return "en_cours";
  return "a_faire";
}

/** Avancement de toute l'intervention : les tâches de premier niveau, pondérées. */
export function overall(all: ProgressInput[], byId = computeProgress(all)) {
  const roots = childrenIndex(all).get(null) ?? [];
  let sum = 0, weights = 0;
  for (const r of roots) { const w = weightOf(r); sum += w * (byId.get(r.id)?.ratio ?? 0); weights += w; }
  const ratio = weights ? sum / weights : 0;
  const now = Date.now();
  return {
    ratio, pct: toPct(ratio),
    tasksDone: all.filter((n) => n.status === "termine").length,
    tasksTotal: all.length,
    itemsDone: all.reduce((s, n) => s + n.checklist.filter((c) => c.is_done).length, 0),
    itemsTotal: all.reduce((s, n) => s + n.checklist.length, 0),
    blocked: all.filter((n) => n.status === "bloque").length,
    late: all.filter((n) => isLate(n, now)).length,
  };
}

export function isLate(n: Pick<ProgressInput, "status" | "due_at">, now = Date.now()): boolean {
  return !!n.due_at && n.status !== "termine" && new Date(n.due_at).getTime() < now;
}

/** Une tâche restante pour une personne, avec ce qui reste à cocher. */
export interface TodoTask {
  id: string;
  title: string;
  status: State;
  lead: boolean;
  late: boolean;
  due_at: string | null;
  pct: number;
  remaining: { label: string; blocking: boolean }[];
}

export interface PersonWork {
  /** Identifiant de la personne, ou null pour les tâches que personne n'a prises. */
  id: string | null;
  /** Unités faites / en tout : un point de check-list, ou la tâche entière si elle n'en a pas. */
  done: number;
  total: number;
  pct: number;
  tasksOpen: number;
  tasksTotal: number;
  todo: TodoTask[];
}

const ORDER: Record<State, number> = { bloque: 0, en_cours: 1, a_faire: 2, termine: 3 };

/**
 * Ce qui reste à faire par personne. Chaque personne affectée à une tâche en porte toute la
 * check-list. Les tâches sans personne et sans sous-tâche forment un groupe à part (id null).
 */
export function workByPerson(all: ProgressInput[], byId = computeProgress(all)): PersonWork[] {
  const hasKids = new Set(all.map((n) => n.parent_id).filter((x): x is string => !!x));
  const groups = new Map<string | null, PersonWork>();
  const now = Date.now();
  const group = (id: string | null) => {
    let g = groups.get(id);
    if (!g) { g = { id, done: 0, total: 0, pct: 0, tasksOpen: 0, tasksTotal: 0, todo: [] }; groups.set(id, g); }
    return g;
  };
  for (const n of all) {
    const owners: { id: string | null; lead: boolean }[] = n.assignees.length
      ? n.assignees.map((a) => ({ id: a.user_id, lead: !!a.is_lead }))
      : hasKids.has(n.id) ? [] : [{ id: null, lead: false }];
    const units = Math.max(1, n.checklist.length);
    const finished = n.status === "termine";
    const unitsDone = finished ? units : n.checklist.filter((c) => c.is_done).length;
    for (const o of owners) {
      const g = group(o.id);
      g.done += unitsDone; g.total += units; g.tasksTotal += 1;
      if (finished) continue;
      g.tasksOpen += 1;
      g.todo.push({
        id: n.id, title: n.title, status: n.status, lead: o.lead, late: isLate(n, now), due_at: n.due_at,
        pct: byId.get(n.id)?.pct ?? 0,
        remaining: n.checklist.filter((c) => !c.is_done).map((c) => ({ label: c.label, blocking: !!c.is_blocking })),
      });
    }
  }
  const list = [...groups.values()];
  for (const g of list) {
    g.pct = toPct(g.total ? g.done / g.total : 0);
    g.todo.sort((a, b) =>
      Number(b.late) - Number(a.late) || ORDER[a.status] - ORDER[b.status]
      || (a.due_at ?? "9").localeCompare(b.due_at ?? "9") || a.title.localeCompare(b.title));
  }
  // Les personnes qui ont le plus à faire d'abord ; le groupe « personne » à la fin.
  return list.sort((a, b) => (a.id === null ? 1 : 0) - (b.id === null ? 1 : 0) || b.tasksOpen - a.tasksOpen);
}
