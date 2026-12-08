// Logique des pages Équipes et fiche d'un membre, sans React : testée dans tests/equipes.test.ts.

/** Teintes proposées pour une équipe ; sans couleur choisie, le nom en désigne une (toujours la même). */
export const TEAM_COLORS = ["#4f46e5", "#0891b2", "#059669", "#ca8a04", "#ea580c", "#dc2626", "#db2777", "#7c3aed", "#475569"];

export function teamColor(name: string, color?: string | null): string {
  if (color && /^#[0-9a-f]{6}$/i.test(color)) return color;
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return TEAM_COLORS[h % TEAM_COLORS.length];
}

export type TaskBucket = "en_retard" | "en_cours" | "a_venir" | "terminees";
export const BUCKETS: TaskBucket[] = ["en_retard", "en_cours", "a_venir", "terminees"];

interface TaskLike { status: string; due_at: string | null; finished_at?: string | null }

/** Rangement d'une tâche sur la fiche : le retard passe avant tout, sauf si elle est terminée. */
export function bucketOf(task: TaskLike, now = new Date()): TaskBucket {
  if (task.status === "termine") return "terminees";
  if (task.due_at && Date.parse(task.due_at) < now.getTime()) return "en_retard";
  if (task.status === "en_cours" || task.status === "bloque") return "en_cours";
  return "a_venir";
}

export function groupTasks<T extends TaskLike>(tasks: T[], now = new Date()): Record<TaskBucket, T[]> {
  const out: Record<TaskBucket, T[]> = { en_retard: [], en_cours: [], a_venir: [], terminees: [] };
  for (const task of tasks) out[bucketOf(task, now)].push(task);
  // Terminées : les plus récentes d'abord ; les autres gardent l'ordre des échéances.
  out.terminees.sort((a, b) => (Date.parse(b.finished_at ?? "") || 0) - (Date.parse(a.finished_at ?? "") || 0));
  return out;
}

/** Charge d'un membre, pour trier l'équipe et colorer sa jauge : le retard pèse trois fois. */
export function loadScore(m: { overdue: number; in_progress: number; upcoming: number }): number {
  return m.overdue * 3 + m.in_progress * 2 + m.upcoming;
}

/** Niveau lisible de la charge : libre, normal, chargé (au-delà de 8 points), en retard dès un retard. */
export function loadLevel(m: { overdue: number; in_progress: number; upcoming: number }): "libre" | "normal" | "charge" | "retard" {
  if (m.overdue > 0) return "retard";
  const score = loadScore(m);
  if (score === 0) return "libre";
  return score > 8 ? "charge" : "normal";
}

/** Filtre de la liste des équipes : nom, description ou manager. */
export function matchTeam(team: { name: string; description: string | null; managers: string[] }, query: string): boolean {
  const q = query.trim().toLocaleLowerCase();
  if (!q) return true;
  return [team.name, team.description ?? "", ...team.managers].some((s) => s.toLocaleLowerCase().includes(q));
}
