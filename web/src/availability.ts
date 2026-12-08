// Disponibilités : ce qu'une personne peut vraiment travailler sur une période.
//
// On part des réglages de la vue Charge (heures par jour, week-end) et on applique, pour chaque
// personne, son rythme de travail (temps partiel : moins d'heures, ou certains jours seulement)
// puis ses absences (congé, absence, formation), heure par heure. Une astreinte ne retire rien :
// la personne reste disponible, on la signale seulement.
//
// Pas de dépendance ici : testé tel quel (tests/disponibilites.test.ts).

export type AvailKind = "conge" | "absence" | "formation" | "astreinte";
export const ABSENT: readonly AvailKind[] = ["conge", "absence", "formation"];

export interface Period { id: string; user_id: string; kind: AvailKind; start_at: string; end_at: string }
export interface Pattern { hours_per_day: number | null; work_days: number[] | null }

const ms = (iso: string) => Date.parse(iso);
const dayStr = (d: Date) => `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;
/** 1 = lundi … 7 = dimanche, comme côté serveur. */
export const isoDay = (d: Date) => ((d.getDay() + 6) % 7) + 1;

export const isAbsent = (k: AvailKind) => ABSENT.includes(k);

/** Minutes d'absence qui tombent dans [a, b[ (périodes fusionnées, pas de double compte). */
export function absentMinutes(periods: Pick<Period, "kind" | "start_at" | "end_at">[], a: number, b: number): number {
  const parts = periods
    .filter((p) => isAbsent(p.kind))
    .map((p) => [Math.max(a, ms(p.start_at)), Math.min(b, ms(p.end_at))] as const)
    .filter(([x, y]) => y > x)
    .sort((p, q) => p[0] - q[0]);
  let total = 0, end = -Infinity;
  for (const [x, y] of parts) {
    const from = Math.max(x, end);
    if (y > from) total += y - from;
    end = Math.max(end, y);
  }
  return total / 60000;
}

/**
 * Minutes de travail possibles pour une personne sur la période.
 * weekends : true (toujours), false (jamais) ou l'ensemble des jours de week-end comptés (clé a-m-j).
 * Un rythme avec des jours précis décide des jours de semaine ; un samedi ou un dimanche qu'il
 * nomme est toujours compté.
 */
export function personCapacity(
  from: Date, to: Date, hoursPerDay: number, weekends: boolean | Set<string>,
  pattern: Pattern | null | undefined, periods: Pick<Period, "kind" | "start_at" | "end_at">[] = [],
): number {
  const hours = pattern?.hours_per_day ?? hoursPerDay;
  const days = pattern?.work_days?.length ? new Set(pattern.work_days) : null;
  let total = 0;
  const day = new Date(from.getFullYear(), from.getMonth(), from.getDate());
  for (let guard = 0; day.getTime() < to.getTime() && guard < 800; guard++) {
    const next = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1);
    const wd = isoDay(day), weekend = wd >= 6;
    const weekendOk = weekends === true || (weekends instanceof Set && weekends.has(dayStr(day)));
    const counted = days ? days.has(wd) || (weekend && weekendOk) : !weekend || weekendOk;
    if (counted) {
      const a = Math.max(day.getTime(), from.getTime()), b = Math.min(next.getTime(), to.getTime());
      if (b > a) {
        const free = (b - a) / 60000 - absentMinutes(periods, a, b);
        total += Math.max(0, Math.min(hours * 60, free));
      }
    }
    day.setTime(next.getTime());
  }
  return Math.round(total);
}

/** Absence (ou astreinte si absentOnly vaut false) de la personne qui chevauche [start, end]. */
export function periodDuring<P extends Period>(periods: P[], userId: string, start: string, end: string, absentOnly = true): P | null {
  const a = ms(start), b = Math.max(ms(end), a + 60000);
  return periods.find((p) => p.user_id === userId && (!absentOnly || isAbsent(p.kind)) && ms(p.start_at) < b && a < ms(p.end_at)) ?? null;
}

/** Jours (clé a-m-j locale) touchés par une période, pour le planning des disponibilités. */
export function daysOf(p: Pick<Period, "start_at" | "end_at">): string[] {
  const out: string[] = [];
  const a = ms(p.start_at), b = ms(p.end_at);
  const d = new Date(a);
  d.setHours(0, 0, 0, 0);
  for (let guard = 0; d.getTime() < b && guard < 410; guard++) {
    out.push(dayStr(d));
    d.setDate(d.getDate() + 1);
  }
  return out;
}

export { dayStr };
