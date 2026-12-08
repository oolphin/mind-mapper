// Ce que montre une tuile de la carte quand on l'agrandit, et le choix rapide du statut.
//
// Fichier sans dépendance (ni React, ni traduction) : il est testé tel quel par `npm test`.
// La vue traduit chaque ligne à partir de sa clé.

export type StatusKey = "a_faire" | "en_cours" | "termine" | "bloque";
/** Ordre du menu de statut : celui du panneau de détail. */
export const STATUSES: readonly StatusKey[] = ["a_faire", "en_cours", "termine", "bloque"];

export interface TileInput {
  kind: "phase" | "jalon" | "tache";
  status: StatusKey;
  due_at: string | null;
  start_at: string | null;
  duration_min: number | null;
  rollback_plan: string | null;
  rollback_min: number | null;
  is_no_return: boolean;
  is_key_point: boolean;
  weight?: number;
  /** Recette de la tâche, si elle a été demandée. */
  acceptance?: { state: "a_recetter" | "valide" | "reserves" | "refuse"; reserves_open?: number } | null;
}
export interface TileProgress {
  pct: number; tasksDone: number; tasksTotal: number; itemsDone: number; itemsTotal: number; blockedBelow: number;
}
export interface TileContext {
  kids: number;
  waiting: string[];
  critical: boolean;
  people: { name: string; lead: boolean }[];
  now?: Date;
}

/** Une ligne de la tuile agrandie. `hot` : à signaler en rouge. */
export type Fact =
  | { key: "status"; status: StatusKey }
  | { key: "progress"; pct: number }
  | { key: "subtasks"; done: number; total: number }
  | { key: "points"; done: number; total: number }
  | { key: "blocked"; n: number; hot: true }
  | { key: "waiting"; list: string[]; hot: true }
  | { key: "due"; at: string; late: boolean; hot?: true }
  | { key: "start"; at: string }
  | { key: "duration"; min: number }
  | { key: "critical"; hot: true }
  | { key: "key_point" }
  | { key: "no_return"; hot: true }
  | { key: "rollback"; text: string | null; min: number | null }
  | { key: "weight"; weight: number }
  | { key: "acceptance"; state: "a_recetter" | "valide" | "reserves" | "refuse"; open: number; hot?: true }
  | { key: "nobody" };

/**
 * Toutes les informations d'une tâche, dans l'ordre où on les lit : où elle en est, ce qui la
 * retient, quand, puis qui. Les lignes vides ne sont pas produites.
 */
export function tileFacts(node: TileInput, prog: TileProgress, ctx: TileContext): Fact[] {
  const out: Fact[] = [{ key: "status", status: node.status }, { key: "progress", pct: prog.pct }];
  if (ctx.kids > 0) {
    const self = node.status === "termine" ? 1 : 0;
    out.push({ key: "subtasks", done: prog.tasksDone - self, total: prog.tasksTotal - 1 });
  }
  if (prog.itemsTotal > 0) out.push({ key: "points", done: prog.itemsDone, total: prog.itemsTotal });
  if (prog.blockedBelow > 0) out.push({ key: "blocked", n: prog.blockedBelow, hot: true });
  if (ctx.waiting.length) out.push({ key: "waiting", list: ctx.waiting, hot: true });
  if (node.due_at) {
    const now = ctx.now ?? new Date();
    const late = node.status !== "termine" && new Date(node.due_at).getTime() < now.getTime();
    out.push(late ? { key: "due", at: node.due_at, late, hot: true } : { key: "due", at: node.due_at, late });
  }
  if (node.start_at) out.push({ key: "start", at: node.start_at });
  if (node.duration_min) out.push({ key: "duration", min: node.duration_min });
  if (node.acceptance) {
    const open = node.acceptance.state === "reserves" ? node.acceptance.reserves_open ?? 0 : 0;
    out.push(node.acceptance.state === "refuse" || open > 0
      ? { key: "acceptance", state: node.acceptance.state, open, hot: true }
      : { key: "acceptance", state: node.acceptance.state, open });
  }
  if (ctx.critical) out.push({ key: "critical", hot: true });
  if (node.is_key_point) out.push({ key: "key_point" });
  if (node.is_no_return) out.push({ key: "no_return", hot: true });
  if (node.rollback_plan || node.rollback_min) out.push({ key: "rollback", text: node.rollback_plan, min: node.rollback_min });
  // Le poids n'intéresse que s'il s'écarte de la valeur par défaut.
  if (node.weight !== undefined && node.weight !== 1) out.push({ key: "weight", weight: node.weight });
  // Les personnes ont déjà leurs pastilles sous la tuile : on ne signale que leur absence.
  if (!ctx.people.length && node.kind !== "phase" && ctx.kids === 0) out.push({ key: "nobody" });
  return out;
}

/** Ligne suivante du menu de statut au clavier (flèches, Début, Fin), en boucle. */
export function moveChoice(index: number, key: string, count = STATUSES.length): number {
  switch (key) {
    case "ArrowDown": case "ArrowRight": return (index + 1) % count;
    case "ArrowUp": case "ArrowLeft": return (index - 1 + count) % count;
    case "Home": return 0;
    case "End": return count - 1;
    default: return index;
  }
}

/** Raccourcis du menu : 1 à 4 choisissent directement le statut correspondant. */
export function statusFromDigit(key: string): StatusKey | null {
  const i = Number(key) - 1;
  return Number.isInteger(i) && i >= 0 && i < STATUSES.length ? STATUSES[i] : null;
}

/** Tuiles agrandies, gardées par intervention dans le navigateur. */
export function readOpen(raw: string | null): Set<string> {
  if (!raw) return new Set();
  try {
    const list: unknown = JSON.parse(raw);
    return new Set(Array.isArray(list) ? list.filter((v): v is string => typeof v === "string") : []);
  } catch {
    return new Set();
  }
}

/** Agrandit ou replie une tuile ; on oublie au passage celles qui ne sont plus sur la carte. */
export function toggleOpen(open: Set<string>, id: string, existing?: Iterable<string>): Set<string> {
  const next = new Set(open);
  if (next.has(id)) next.delete(id); else next.add(id);
  if (existing) {
    const there = new Set(existing);
    for (const k of next) if (!there.has(k)) next.delete(k);
  }
  return next;
}
