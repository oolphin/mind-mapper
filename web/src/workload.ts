// Charge de travail : qui est occupé combien, sur une période donnée.
//
// Chaque tâche a un début et une fin calculés par la chronologie, et une durée prévue. Une
// personne affectée à une tâche est occupée pendant toute sa durée (on travaille ensemble, pas
// chacun un morceau). Si la tâche déborde de la période, on n'en compte que la part qui tombe
// dedans. La capacité d'une personne, c'est pour chaque jour touché par la période le plus petit
// entre ses heures de travail du jour et le temps de la période ce jour-là : une nuit de 22 h à
// 6 h donne 8 h, une semaine pleine 5 × 7 h. Par défaut, un samedi ou un dimanche ne compte que
// si une tâche y est prévue (la nuit de bascule du vendredi au samedi, par exemple) ; on peut aussi
// le compter toujours, ou jamais.
//
// Une case passe en rouge quand la personne est prévue en même temps sur une autre tâche : c'est
// le conflit qu'on veut voir avant la nuit d'intervention.
//
// Pas de dépendance ici : testé tel quel (tests/charge.test.ts).

export interface LoadItem {
  id: string;
  parent_id: string | null;
  title: string;
  kind: "phase" | "jalon" | "tache";
  start: string;
  end: string;
  duration_min: number;
  people: string[];
}

export interface LoadOptions {
  from: Date;
  /** Exclu. */
  to: Date;
  hoursPerDay: number;
  /** "auto" : un jour de week-end compte s'il porte au moins une tâche prévue. */
  weekends: boolean | "auto";
  /**
   * Capacité propre à une personne (temps partiel, absences) ; absent : la même pour tous.
   * Reçoit le réglage du week-end déjà résolu (jours de week-end comptés en mode « auto »).
   */
  capacityOf?: (person: string, weekends: boolean | Set<string>) => number;
}

export interface PersonLoad {
  id: string;
  minutes: number;
  tasks: number;
  capacity: number;
  /** null quand la capacité est nulle (période un week-end non travaillé, par exemple). */
  pct: number | null;
}

export interface Load {
  /** Minutes par tâche puis par personne ; une tâche maître additionne ses sous-tâches. */
  cells: Map<string, Map<string, number>>;
  /** Tâches en conflit pour une personne : clé `${tâche}|${personne}`, valeur = autres tâches au même moment. */
  clashes: Map<string, string[]>;
  people: PersonLoad[];
  capacity: number;
  /** Feuilles qui tombent (au moins en partie) dans la période. */
  inPeriod: Set<string>;
}

const ms = (iso: string) => Date.parse(iso);
const DAY = 86400000;

const dayStr = (d: Date) => `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;

/** Jours de week-end (clé locale a-m-j) touchés par au moins une des tâches données. */
export function busyWeekendDays(items: Pick<LoadItem, "start" | "end">[]): Set<string> {
  const out = new Set<string>();
  for (const it of items) {
    const a = ms(it.start), b = Math.max(ms(it.end), a);
    const d = new Date(a);
    d.setHours(0, 0, 0, 0);
    for (let guard = 0; d.getTime() <= b && guard < 400; guard++) {
      // Une tâche qui finit pile à minuit ne touche pas le jour suivant.
      if ((d.getDay() === 0 || d.getDay() === 6) && (d.getTime() < b || a === b)) out.add(dayStr(d));
      d.setDate(d.getDate() + 1);
    }
  }
  return out;
}

/** Minutes de travail possibles sur la période pour une personne. */
export function capacityMinutes(from: Date, to: Date, hoursPerDay: number, weekends: boolean | Set<string>): number {
  let total = 0;
  const day = new Date(from.getFullYear(), from.getMonth(), from.getDate());
  for (let guard = 0; day.getTime() < to.getTime() && guard < 800; guard++) {
    const next = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1);
    const wd = day.getDay();
    if ((wd !== 0 && wd !== 6) || weekends === true || (weekends instanceof Set && weekends.has(dayStr(day)))) {
      const a = Math.max(day.getTime(), from.getTime()), b = Math.min(next.getTime(), to.getTime());
      if (b > a) total += Math.min(hoursPerDay * 60, (b - a) / 60000);
    }
    day.setTime(next.getTime());
  }
  return Math.round(total);
}

/** Part de la durée d'une tâche qui tombe dans la période. Un jalon (durée nulle) ne pèse rien. */
export function minutesIn(item: Pick<LoadItem, "start" | "end" | "duration_min">, from: Date, to: Date): number {
  const a = ms(item.start), b = ms(item.end);
  if (!(item.duration_min > 0)) return 0;
  if (b <= a) return a >= from.getTime() && a < to.getTime() ? item.duration_min : 0;
  const lo = Math.max(a, from.getTime()), hi = Math.min(b, to.getTime());
  if (hi <= lo) return 0;
  return item.duration_min * (hi - lo) / (b - a);
}

export function computeLoad(items: LoadItem[], people: string[], o: LoadOptions): Load {
  const parents = new Set(items.map((i) => i.parent_id).filter(Boolean));
  const leaves = items.filter((i) => !parents.has(i.id));
  const byId = new Map(items.map((i) => [i.id, i]));
  const cells = new Map<string, Map<string, number>>();
  const add = (id: string, who: string, m: number) => {
    let row = cells.get(id);
    if (!row) { row = new Map(); cells.set(id, row); }
    row.set(who, (row.get(who) ?? 0) + m);
  };
  const weekends = o.weekends === "auto" ? busyWeekendDays(leaves.filter((i) => i.duration_min > 0 && minutesIn(i, o.from, o.to) > 0)) : o.weekends;
  const capacity = capacityMinutes(o.from, o.to, o.hoursPerDay, weekends);
  const capOf = (p: string) => (o.capacityOf ? o.capacityOf(p, weekends) : capacity);
  const per = new Map<string, PersonLoad>(people.map((p) => [p, { id: p, minutes: 0, tasks: 0, capacity: capOf(p), pct: null }]));
  const inPeriod = new Set<string>();
  const mine = new Map<string, LoadItem[]>();
  for (const it of leaves) {
    const m = minutesIn(it, o.from, o.to);
    if (m <= 0) continue;
    inPeriod.add(it.id);
    for (const who of it.people) {
      let p = per.get(who);
      if (!p) { p = { id: who, minutes: 0, tasks: 0, capacity: capOf(who), pct: null }; per.set(who, p); }
      p.minutes += m;
      p.tasks += 1;
      mine.set(who, [...(mine.get(who) ?? []), it]);
      // La valeur remonte dans chaque tâche maître, jusqu'à la phase.
      const seen = new Set<string>();
      for (let cur: LoadItem | undefined = it; cur && !seen.has(cur.id); cur = cur.parent_id ? byId.get(cur.parent_id) : undefined) {
        seen.add(cur.id);
        add(cur.id, who, m);
      }
    }
  }
  // Conflits : deux tâches d'une même personne qui se chevauchent dans le temps.
  const clashes = new Map<string, string[]>();
  for (const [who, list] of mine) {
    const sorted = [...list].filter((i) => i.duration_min > 0 && ms(i.end) > ms(i.start)).sort((a, b) => ms(a.start) - ms(b.start));
    for (let i = 0; i < sorted.length; i++) {
      for (let j = i + 1; j < sorted.length && ms(sorted[j].start) < ms(sorted[i].end); j++) {
        const a = sorted[i], b = sorted[j];
        clashes.set(`${a.id}|${who}`, [...(clashes.get(`${a.id}|${who}`) ?? []), b.title]);
        clashes.set(`${b.id}|${who}`, [...(clashes.get(`${b.id}|${who}`) ?? []), a.title]);
      }
    }
  }
  const list = [...per.values()].map((p) => ({ ...p, minutes: Math.round(p.minutes), pct: p.capacity > 0 ? Math.round((p.minutes / p.capacity) * 1000) / 10 : null }));
  return { cells, clashes, people: list, capacity, inPeriod };
}

/** Niveau de charge pour la couleur : vert, orange au-dessus du seuil d'alerte, rouge au-delà de 100 %. */
export type LoadLevel = "libre" | "ok" | "haut" | "trop";
export function loadLevel(pct: number | null, warn = 80): LoadLevel {
  if (pct === null || pct === 0) return "libre";
  if (pct > 100) return "trop";
  return pct >= warn ? "haut" : "ok";
}

/** Période par défaut et préréglages : l'intervention entière, sa fenêtre, la semaine, le mois. */
export type LoadPreset = "intervention" | "fenetre" | "semaine" | "mois" | "libre";
export function presetRange(p: LoadPreset, s: { start: string; end: string; window_start: string | null; window_end: string | null }, now = new Date()): { from: Date; to: Date } {
  if (p === "fenetre" && s.window_start && s.window_end) return { from: new Date(s.window_start), to: new Date(s.window_end) };
  if (p === "semaine") {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return { from: d, to: new Date(d.getTime() + 7 * DAY) };
  }
  if (p === "mois") return { from: new Date(now.getFullYear(), now.getMonth(), 1), to: new Date(now.getFullYear(), now.getMonth() + 1, 1) };
  return { from: new Date(s.start), to: new Date(Math.max(ms(s.end), ms(s.start) + 60000)) };
}

/** Décale la période de sa propre longueur (flèches précédente / suivante). */
export function shiftRange(r: { from: Date; to: Date }, dir: -1 | 1): { from: Date; to: Date } {
  const len = r.to.getTime() - r.from.getTime();
  return { from: new Date(r.from.getTime() + dir * len), to: new Date(r.to.getTime() + dir * len) };
}
