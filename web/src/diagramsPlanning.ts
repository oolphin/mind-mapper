// Diagrammes de planning et de suivi : variantes de Gantt, roadmap, burndown, burnup, courbe en S,
// flux cumulés, histogramme de charge, Pareto, Eisenhower, cycle en V.
//
// Le prévu vient de la chronologie calculée par le serveur (/schedule), le réalisé des débuts et fins
// notés à chaque changement de statut (/actuals). Même principe que diagrams.ts : on rend une scène,
// la vue la dessine. Testé par tests/diagrammes.test.ts.

import {
  buildTree, clip, type DiagramInput, type DiagramNode, fit, fmtMin, leafPreds, leavesOf, NOBODY, r1, scene, type Scene,
  sections, seg, type T, TICKS, tip, type Tone, trunk, walk,
} from "./diagrams.ts";
import { type Status } from "./workViews.ts";

const MIN = 60000;
const EMPTY_SCHEDULE = "Le calcul de la chronologie n'est pas encore disponible.";

interface Plan { start: number; end: number; dur: number; critical: boolean }
interface Real { start: number | null; end: number | null; estimated: boolean }

/** Prévu de chaque tâche, d'après la chronologie. */
function planned(input: DiagramInput): Map<string, Plan> {
  const out = new Map((input.schedule ?? []).map((r) => [r.id, {
    start: Date.parse(r.start), end: Date.parse(r.end), dur: r.duration_min, critical: r.critical,
  }]));
  // Une tâche maître absente de la chronologie couvre ses sous-tâches.
  const kids = new Map<string, string[]>();
  for (const n of input.nodes) if (n.parent_id) kids.set(n.parent_id, [...(kids.get(n.parent_id) ?? []), n.id]);
  const cover = (id: string, depth = 0): Plan | undefined => {
    if (out.has(id) || depth > 50) return out.get(id);
    const parts = (kids.get(id) ?? []).map((k) => cover(k, depth + 1)).filter((p): p is Plan => !!p);
    if (!parts.length) return undefined;
    const p = { start: Math.min(...parts.map((x) => x.start)), end: Math.max(...parts.map((x) => x.end)), dur: parts.reduce((a, x) => a + x.dur, 0), critical: parts.some((x) => x.critical) };
    out.set(id, p);
    return p;
  };
  if (out.size) for (const n of input.nodes) cover(n.id);
  return out;
}

/**
 * Réalisé de chaque tâche feuille. Une tâche terminée ou commencée avant que le réalisé ne soit
 * noté (import, ancienne version) reçoit une date estimée : sa fin prévue, sans dépasser maintenant.
 */
function realised(input: DiagramInput, leaves: T[], plan: Map<string, Plan>, now: number): Map<string, Real> {
  const got = new Map((input.actuals ?? []).map((a) => [a.node_id, a]));
  const out = new Map<string, Real>();
  for (const l of leaves) {
    const n = l.node!, a = got.get(l.id), p = plan.get(l.id);
    let start = a?.started_at ? Date.parse(a.started_at) : null;
    let end = a?.finished_at ? Date.parse(a.finished_at) : null;
    let estimated = false;
    if (n.status === "termine" && end === null) { end = Math.min(p?.end ?? now, now); estimated = true; }
    if (n.status !== "a_faire" && start === null) { start = Math.min(p?.start ?? now, end ?? now); estimated = true; }
    if (n.status !== "termine") end = null;
    out.set(l.id, { start, end, estimated });
  }
  return out;
}

const durOf = (n: DiagramNode, p?: Plan) => p?.dur ?? n.duration_min ?? (n.kind === "jalon" ? 0 : 60);

// --- Cadre commun : axe du temps, lignes, grille -------------------------------------------

interface Frame { X: (t: number) => number; x0: number; width: number; t0: number; t1: number }

/** Graduation du temps en haut (y) et lignes verticales jusqu'en bas (bottom). */
function timeAxis(s: Scene, input: DiagramInput, t0: number, t1: number, x0: number, width: number, y: number, bottom: number, id = "ax"): Frame {
  if (t1 - t0 < 3600e3) { t0 -= 1800e3; t1 += 1800e3; }
  const X = (t: number) => x0 + ((t - t0) / (t1 - t0)) * width;
  const span = (t1 - t0) / MIN;
  const step = TICKS.find((m) => (m / span) * width >= 90) ?? TICKS[TICKS.length - 1];
  // Graduation calée sur l'heure locale ronde (minuit pour les jours).
  const off = new Date(t0).getTimezoneOffset() * MIN;
  const first = Math.ceil((t0 - off) / (step * MIN)) * step * MIN + off;
  for (let t = first; t <= t1; t += step * MIN) {
    const x = X(t);
    s.lines.push({ id: `${id}-g${t}`, d: seg([x, y + 6], [x, bottom]), kind: "grid" });
    const iso = new Date(t).toISOString();
    s.labels.push({ id: `${id}-l${t}`, x, y, text: step >= 1440 ? input.fmtDay(iso) : input.fmtTime(iso), anchor: "middle", size: 10, muted: true });
  }
  return { X, x0, width, t0, t1 };
}

/** Trait vertical « maintenant », s'il tombe dans la période. */
function nowLine(s: Scene, f: Frame, now: number, top: number, bottom: number, input: DiagramInput) {
  if (now < f.t0 || now > f.t1) return;
  const x = f.X(now);
  s.lines.push({ id: "maintenant", d: seg([x, top], [x, bottom]), kind: "now" });
  s.labels.push({ id: "maintenant-t", x: x + 4, y: top + 10, text: input.t("maintenant"), size: 10, bold: true });
}

/** Lignes du tableau de gauche, une bande sur deux grisée. Renvoie le haut de chaque ligne. */
function rows(s: Scene, items: { id: string; label: string; node?: string; depth?: number; head?: boolean; h?: number; title?: string }[], top: number, width: number, LABEL = 250, ROW = 28) {
  const ys: number[] = [];
  let y = top;
  items.forEach((r, i) => {
    const h = r.h ?? ROW;
    ys.push(y);
    if (i % 2) s.areas.push({ id: `bg-${r.id}`, d: `M20,${y} h${LABEL + width + 10} v${h} h${-(LABEL + width + 10)} Z`, tone: "lane" });
    s.boxes.push({
      id: `lbl-${r.id}`, node: r.node, x: 20 + (r.depth ?? 0) * 12, y: y + 4, w: LABEL - 12 - (r.depth ?? 0) * 12, h: Math.min(h, ROW) - 8,
      shape: "rect", tone: r.head ? "phase" : "neutral", lines: [clip(r.label, LABEL - 24 - (r.depth ?? 0) * 12, 11)], title: r.title ?? r.label,
    });
    y += h;
  });
  return { ys, bottom: y };
}

/** Plage de temps couverte par une liste d'instants. */
const range = (ts: (number | null | undefined)[]) => {
  const ok = ts.filter((t): t is number => typeof t === "number" && Number.isFinite(t));
  return ok.length ? [Math.min(...ok), Math.max(...ok)] as const : null;
};

/** Range des intervalles sur le moins de sous-lignes possible, sans chevauchement. */
export function pack<I extends { start: number; end: number }>(items: I[]): (I & { lane: number })[] {
  const ends: number[] = [];
  return [...items].sort((a, b) => a.start - b.start || b.end - a.end).map((it) => {
    let lane = ends.findIndex((e) => e <= it.start);
    if (lane < 0) { lane = ends.length; ends.push(0); }
    ends[lane] = Math.max(it.end, it.start + 1);
    return { ...it, lane };
  });
}

// --- Gantt ---------------------------------------------------------------------------------

const LABEL = 250;

/**
 * Largeur de l'axe du temps : assez pour qu'une tâche courte reste visible (une dizaine de pixels
 * pour la plus courte), entre 900 et 1600 pixels. Le zoom de la vue fait le reste.
 */
function widthFor(spans: { start: number; end: number }[], min = 900, max = 1600): number {
  const r = range(spans.flatMap((x) => [x.start, x.end]));
  const shortest = Math.min(...spans.map((x) => x.end - x.start).filter((d) => d > 0));
  if (!r || !Number.isFinite(shortest)) return min;
  return Math.round(Math.max(min, Math.min(max, (10 * (r[1] - r[0])) / shortest)));
}

/** Gantt détaillé : toutes les tâches avec leur numéro, les phases en accolade, les dépendances. */
function ganttDetail(input: DiagramInput): Scene {
  const s = scene();
  const plan = planned(input);
  if (!input.schedule) return { ...s, empty: input.t(EMPTY_SCHEDULE) };
  const root = trunk(buildTree(input));
  const list: T[] = [];
  walk(root, (t) => { if (t.node && plan.has(t.id)) list.push(t); });
  if (!list.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const now = input.now ?? Date.now();
  const r = range(list.flatMap((t) => [plan.get(t.id)!.start, plan.get(t.id)!.end]))!;
  const top = 50, ROW = 26;
  const GW = widthFor(list.filter((t) => !t.kids.length).map((t) => plan.get(t.id)!));
  const { ys, bottom } = rows(s, list.map((t) => ({ id: t.id, node: t.id, label: `${t.code} ${t.title}`, depth: Math.max(0, t.depth - 1), head: t.kids.length > 0, title: tip(t.node, input) })), top, GW, LABEL, ROW);
  const f = timeAxis(s, input, r[0], r[1], 20 + LABEL + 10, GW - 20, top - 16, bottom);
  const yOf = new Map(list.map((t, i) => [t.id, ys[i]]));
  for (const t of list) {
    const p = plan.get(t.id)!, n = t.node!, y = yOf.get(t.id)!;
    const x = f.X(p.start), w = Math.max(2, f.X(p.end) - x);
    if (t.kids.length) {
      // Phase ou tâche maître : barre fine avec deux pointes, comme dans les logiciels de planning.
      s.boxes.push({ id: `bar-${t.id}`, node: t.id, x, y: y + 9, w, h: 7, shape: "rect", tone: "root", lines: [], title: tip(n, input) });
      s.lines.push({ id: `pt-${t.id}`, d: `${seg([x, y + 16], [x, y + 21])} ${seg([x + w, y + 16], [x + w, y + 21])}`, kind: "axis" });
    } else if (n.kind === "jalon" || p.end === p.start) {
      s.boxes.push({ id: `bar-${t.id}`, node: t.id, x: x - 7, y: y + 6, w: 14, h: 14, shape: "diamond", tone: n.status, critical: p.critical, lines: [], title: tip(n, input) });
    } else {
      s.boxes.push({
        id: `bar-${t.id}`, node: t.id, x, y: y + 5, w, h: 16, shape: "rect", tone: n.status, critical: p.critical, key: n.is_key_point,
        lines: w > 46 ? [fmtMin(p.dur, input.t("j"))] : [], title: `${tip(n, input)} · ${input.fmtTime(new Date(p.start).toISOString())} → ${input.fmtTime(new Date(p.end).toISOString())}`,
      });
    }
  }
  // Dépendances : de la fin de la tâche attendue au début de celle qui attend.
  const preds = leafPreds(input.nodes, input.deps);
  for (const t of list) {
    for (const q of preds.get(t.id) ?? []) {
      const a = plan.get(q), b = plan.get(t.id), ya = yOf.get(q), yb = yOf.get(t.id);
      if (!a || !b || ya === undefined || yb === undefined) continue;
      const xa = f.X(a.end), xb = f.X(b.start);
      const mid = Math.max(xa + 6, Math.min(xb - 6, xa + 10));
      s.lines.push({ id: `dep-${q}-${t.id}`, d: seg([xa, ya + 13], [mid, ya + 13], [mid, yb + 13], [Math.max(mid + 2, xb), yb + 13]), kind: a.critical && b.critical ? "crit" : "dep", arrow: true });
    }
  }
  nowLine(s, f, now, top - 6, bottom, input);
  return fit(s);
}

/** Gantt par phase : une barre par phase, son avancement et ses jalons. */
function ganttPhases(input: DiagramInput): Scene {
  const s = scene();
  if (!input.schedule) return { ...s, empty: input.t(EMPTY_SCHEDULE) };
  const plan = planned(input);
  const secs = sections(buildTree(input)).filter((x) => plan.has(x.id));
  if (!secs.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const now = input.now ?? Date.now();
  const r = range(secs.flatMap((x) => [plan.get(x.id)!.start, plan.get(x.id)!.end]))!;
  const top = 50, ROW = 44, GW = 900;
  const { ys, bottom } = rows(s, secs.map((x) => ({ id: x.id, node: x.id, label: x.title, head: true, title: tip(x.node, input) })), top, GW, LABEL, ROW);
  const f = timeAxis(s, input, r[0], r[1], 20 + LABEL + 10, GW - 20, top - 16, bottom);
  secs.forEach((sec, i) => {
    const p = plan.get(sec.id)!, y = ys[i];
    const x = f.X(p.start), w = Math.max(4, f.X(p.end) - x);
    const pct = input.pct?.get(sec.id) ?? 0;
    s.boxes.push({ id: `bar-${sec.id}`, node: sec.id, x, y: y + 10, w, h: 24, shape: "round", tone: "phase", lines: [], title: `${sec.title} · ${pct} %`, critical: p.critical });
    if (pct > 0) s.boxes.push({ id: `done-${sec.id}`, node: sec.id, x, y: y + 10, w: Math.max(3, (w * pct) / 100), h: 24, shape: "round", tone: "termine", heat: 0.85, lines: [] });
    s.labels.push({ id: `pct-${sec.id}`, x: x + w + 6, y: y + 26, text: `${pct} % · ${fmtMin(Math.round((p.end - p.start) / MIN), input.t("j"))}`, size: 11, muted: true });
    for (const l of leavesOf(sec)) {
      const lp = plan.get(l.id);
      if (!lp || l.node!.kind !== "jalon") continue;
      s.boxes.push({ id: `j-${l.id}`, node: l.id, x: f.X(lp.start) - 7, y: y + 15, w: 14, h: 14, shape: "diamond", tone: l.node!.status, key: true, lines: [], title: tip(l.node, input) });
    }
  });
  nowLine(s, f, now, top - 6, bottom, input);
  return fit(s);
}

/** Gantt par personne : une ligne par personne, ses tâches dessus, en parallèle si elles se chevauchent. */
function ganttPeople(input: DiagramInput): Scene {
  const s = scene();
  if (!input.schedule) return { ...s, empty: input.t(EMPTY_SCHEDULE) };
  const plan = planned(input);
  const leaves = leavesOf(buildTree(input)).filter((l) => plan.has(l.id));
  const byPerson = new Map<string, T[]>();
  for (const l of leaves) for (const p of l.node!.assignees.length ? l.node!.assignees.map((a) => a.user_id) : [NOBODY]) byPerson.set(p, [...(byPerson.get(p) ?? []), l]);
  if (!byPerson.size) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const people = [...byPerson.keys()].sort((a, b) => (a === NOBODY ? 1 : b === NOBODY ? -1 : input.nameOf(a).localeCompare(input.nameOf(b))));
  const now = input.now ?? Date.now();
  const r = range(leaves.flatMap((l) => [plan.get(l.id)!.start, plan.get(l.id)!.end]))!;
  const LANE = 24, top = 50;
  const GW = widthFor(leaves.map((l) => plan.get(l.id)!));
  const packed = new Map(people.map((p) => [p, pack(byPerson.get(p)!.map((l) => ({ l, start: plan.get(l.id)!.start, end: plan.get(l.id)!.end })))]));
  const lanesOf = (p: string) => Math.max(1, ...packed.get(p)!.map((x) => x.lane + 1));
  const { ys, bottom } = rows(s, people.map((p) => {
    const total = byPerson.get(p)!.reduce((a, l) => a + plan.get(l.id)!.dur, 0);
    const name = p === NOBODY ? input.t("Sans intervenant") : input.nameOf(p);
    return { id: p, label: `${name} · ${fmtMin(total, input.t("j"))}`, h: lanesOf(p) * LANE + 10, title: lanesOf(p) > 1 ? input.t("{name} : jusqu'à {n} tâches en même temps", { name, n: lanesOf(p) }) : name };
  }), top, GW, LABEL);
  const f = timeAxis(s, input, r[0], r[1], 20 + LABEL + 10, GW - 20, top - 16, bottom);
  people.forEach((p, i) => {
    const many = lanesOf(p) > 1;
    for (const it of packed.get(p)!) {
      const n = it.l.node!, x = f.X(it.start), w = Math.max(3, f.X(it.end) - x), y = ys[i] + 5 + it.lane * LANE;
      if (it.end === it.start) {
        s.boxes.push({ id: `${p}-${it.l.id}`, node: it.l.id, x: x - 7, y: y + 3, w: 14, h: 14, shape: "diamond", tone: n.status, lines: [], title: tip(n, input) });
        continue;
      }
      // Chevauchement sur la même personne : bord rouge, la charge dépasse une personne.
      const overlap = many && packed.get(p)!.some((o) => o !== it && o.start < it.end && it.start < o.end);
      s.boxes.push({ id: `${p}-${it.l.id}`, node: it.l.id, x, y, w, h: LANE - 4, shape: "rect", tone: n.status, critical: overlap, lines: w > 50 ? [clip(n.title, w - 8, 10)] : [], title: tip(n, input) });
    }
  });
  nowLine(s, f, now, top - 6, bottom, input);
  return fit(s);
}

/** Gantt des jalons : les jalons et points clés à leur date prévue, l'échéance quand elle est dépassée. */
function ganttMilestones(input: DiagramInput): Scene {
  const s = scene();
  const plan = planned(input);
  const root = buildTree(input);
  const marks = leavesOf(root).filter((l) => (l.node!.kind === "jalon" || l.node!.is_key_point) && (plan.has(l.id) || l.node!.due_at));
  if (!marks.length) return { ...s, empty: input.t("Aucun jalon ni point clé daté.") };
  const when = (l: T) => plan.get(l.id)?.end ?? Date.parse(l.node!.due_at!);
  marks.sort((a, b) => when(a) - when(b));
  const secs = sections(root).filter((x) => plan.has(x.id));
  const now = input.now ?? Date.now();
  const r = range([...marks.flatMap((m) => [when(m), m.node!.due_at ? Date.parse(m.node!.due_at) : null]), ...secs.flatMap((x) => [plan.get(x.id)!.start, plan.get(x.id)!.end])])!;
  const top = 50, ROW = 28, GW = 900;
  const items = [
    ...(secs.length ? [{ id: "phases", label: input.t("Phases"), head: true, h: 18 + secs.length * 0 + 26 }] : []),
    ...marks.map((m) => ({ id: m.id, node: m.id, label: m.title, title: tip(m.node, input) })),
  ];
  const { ys, bottom } = rows(s, items, top, GW, LABEL, ROW);
  const f = timeAxis(s, input, r[0], r[1], 20 + LABEL + 10, GW - 20, top - 16, bottom);
  if (secs.length) {
    secs.forEach((x, i) => {
      const p = plan.get(x.id)!, bx = f.X(p.start), w = Math.max(3, f.X(p.end) - bx);
      s.boxes.push({ id: `ph-${x.id}`, node: x.id, x: bx, y: ys[0] + 6 + (i % 2) * 14, w, h: 12, shape: "rect", tone: "phase", lines: [], title: x.title });
    });
  }
  const off = secs.length ? 1 : 0;
  marks.forEach((m, i) => {
    const n = m.node!, y = ys[i + off], t = when(m), x = f.X(t);
    const due = n.due_at ? Date.parse(n.due_at) : null;
    const late = due !== null && t > due;
    if (due !== null) {
      const dx = f.X(due);
      s.lines.push({ id: `due-${m.id}`, d: seg([dx, y + 5], [dx, y + ROW - 5]), kind: late ? "crit" : "axis" });
      if (late) s.lines.push({ id: `gap-${m.id}`, d: seg([dx, y + ROW / 2], [x, y + ROW / 2]), kind: "crit" });
    }
    s.boxes.push({ id: `m-${m.id}`, node: m.id, x: x - 8, y: y + 6, w: 16, h: 16, shape: n.kind === "jalon" ? "diamond" : "circle", tone: n.status, critical: late, key: !late, lines: [], title: tip(n, input) });
    s.labels.push({ id: `ml-${m.id}`, x: x + 12, y: y + 18, text: `${input.fmtTime(new Date(t).toISOString())}${late ? ` · ${input.t("après l'échéance")}` : ""}`, size: 10, muted: !late, bold: late });
  });
  nowLine(s, f, now, top - 6, bottom, input);
  return fit(s);
}

/** Gantt prévu / réel : la barre prévue au-dessus, la barre réelle dessous, et l'écart. */
function ganttActual(input: DiagramInput): Scene {
  const s = scene();
  if (!input.schedule) return { ...s, empty: input.t(EMPTY_SCHEDULE) };
  const plan = planned(input);
  const now = input.now ?? Date.now();
  const leaves = leavesOf(buildTree(input)).filter((l) => plan.has(l.id));
  if (!leaves.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const real = realised(input, leaves, plan, now);
  const r = range([...leaves.flatMap((l) => [plan.get(l.id)!.start, plan.get(l.id)!.end, real.get(l.id)!.start, real.get(l.id)!.end]), ...(leaves.some((l) => real.get(l.id)!.start !== null) ? [now] : [])])!;
  const top = 66, ROW = 34;
  const GW = widthFor(leaves.map((l) => plan.get(l.id)!)) + 60;
  const { ys, bottom } = rows(s, leaves.map((l) => ({ id: l.id, node: l.id, label: l.title, title: tip(l.node, input) })), top, GW, LABEL, ROW);
  const f = timeAxis(s, input, r[0], r[1], 20 + LABEL + 10, GW - 60, top - 16, bottom);
  leaves.forEach((l, i) => {
    const n = l.node!, p = plan.get(l.id)!, a = real.get(l.id)!, y = ys[i];
    const px = f.X(p.start), pw = Math.max(3, f.X(p.end) - px);
    s.boxes.push({ id: `p-${l.id}`, node: l.id, x: px, y: y + 6, w: pw, h: 9, shape: "rect", tone: "neutral", lines: [], title: `${input.t("Prévu")} : ${input.fmtTime(new Date(p.start).toISOString())} → ${input.fmtTime(new Date(p.end).toISOString())}` });
    if (a.start === null) {
      if (p.start < now) s.labels.push({ id: `nd-${l.id}`, x: Math.max(px, f.X(now)) + 6, y: y + 28, text: input.t("pas commencée"), size: 10, bold: true });
      return;
    }
    const end = a.end ?? now;
    const ax = f.X(a.start), aw = Math.max(3, f.X(end) - ax);
    s.boxes.push({ id: `r-${l.id}`, node: l.id, x: ax, y: y + 18, w: aw, h: 10, shape: "rect", tone: n.status, heat: a.estimated ? 0.45 : 0.9, lines: [], title: `${input.t("Réel")}${a.estimated ? ` (${input.t("estimé")})` : ""} : ${input.fmtTime(new Date(a.start).toISOString())} → ${a.end ? input.fmtTime(new Date(a.end).toISOString()) : input.t("en cours")}` });
    const gap = Math.round((end - p.end) / MIN);
    if (a.end !== null || gap > 0) {
      const late = gap > 0;
      s.labels.push({ id: `gap-${l.id}`, x: Math.max(px + pw, ax + aw) + 6, y: y + 27, text: gap === 0 ? input.t("à l'heure") : `${late ? "+" : "−"}${fmtMin(Math.abs(gap), input.t("j"))}`, size: 10, bold: late, muted: !late });
    }
  });
  nowLine(s, f, now, top - 6, bottom, input);
  s.labels.push({ id: "legende", x: 20, y: top - 44, text: input.t("Barre grise : prévu. Barre colorée : réel (pâle quand la date est estimée)."), size: 11, muted: true });
  return fit(s);
}

/** Roadmap : un couloir par phase, ses grandes étapes en barres arrondies. */
function roadmap(input: DiagramInput): Scene {
  const s = scene();
  if (!input.schedule) return { ...s, empty: input.t(EMPTY_SCHEDULE) };
  const plan = planned(input);
  const secs = sections(buildTree(input)).filter((x) => plan.has(x.id));
  if (!secs.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  const now = input.now ?? Date.now();
  const steps = secs.map((sec) => (sec.kids.length ? sec.kids : [sec]).filter((k) => plan.has(k.id)));
  const GW = widthFor(steps.flat().map((k) => plan.get(k.id)!), 1000);
  const r = range(secs.flatMap((x) => [plan.get(x.id)!.start, plan.get(x.id)!.end]))!;
  const LANE = 30, top = 50, LW = 180;
  // Le titre d'une étape trop courte s'écrit à côté : on le compte dans la place qu'elle prend.
  const perMs = GW / Math.max(1, r[1] - r[0]);
  const items = steps.map((list) => pack(list.map((k) => {
    const p = plan.get(k.id)!, w = (p.end - p.start) * perMs;
    const label = w > 60 ? 0 : Math.min(150, k.title.length * 5.8) + 8;
    return { k, start: p.start, end: p.end + (label + 6) / perMs, realEnd: p.end, label };
  })));
  const { ys, bottom } = rows(s, secs.map((x, i) => ({ id: x.id, node: x.id, label: x.title, head: true, h: Math.max(1, ...items[i].map((it) => it.lane + 1)) * LANE + 12 })), top, GW, LW);
  const f = timeAxis(s, input, r[0], r[1], 20 + LW + 10, GW - 20, top - 16, bottom);
  secs.forEach((_, i) => {
    for (const it of items[i]) {
      const n = it.k.node!, x = f.X(it.start), w = Math.max(10, f.X(it.realEnd) - x), y = ys[i] + 6 + it.lane * LANE;
      const pct = input.pct?.get(it.k.id);
      s.boxes.push({ id: `rm-${it.k.id}`, node: it.k.id, x, y, w, h: LANE - 6, shape: "pill", tone: n.kind === "jalon" ? "accent" : n.status, key: n.is_key_point, lines: it.label ? [] : [clip(n.title, w - 18, 11)], title: `${tip(n, input)}${pct !== undefined ? ` · ${pct} %` : ""}` });
      if (it.label) s.labels.push({ id: `rml-${it.k.id}`, x: x + w + 4, y: y + 16, text: clip(n.title, 150, 10), size: 10 });
    }
  });
  nowLine(s, f, now, top - 6, bottom, input);
  return fit(s);
}

// --- Courbes de suivi ----------------------------------------------------------------------

interface Chart { X: (t: number) => number; Y: (v: number) => number; x0: number; y0: number; w: number; h: number; t0: number; t1: number }

/** Repère d'une courbe : axe du temps en bas, axe des valeurs à gauche avec quelques graduations. */
function chart(s: Scene, input: DiagramInput, t0: number, t1: number, vmax: number, unit: (v: number) => string): Chart {
  const x0 = 80, y0 = 40, w = 980, h = 380;
  if (t1 - t0 < 3600e3) t1 = t0 + 3600e3;
  vmax = vmax > 0 ? vmax : 1;
  const Y = (v: number) => y0 + h - (v / vmax) * h;
  s.lines.push({ id: "axe-x", d: seg([x0, y0 + h], [x0 + w, y0 + h]), kind: "axis" });
  s.lines.push({ id: "axe-y", d: seg([x0, y0], [x0, y0 + h]), kind: "axis" });
  const steps = 5;
  for (let i = 1; i <= steps; i++) {
    const v = (vmax * i) / steps, y = Y(v);
    s.lines.push({ id: `gy-${i}`, d: seg([x0, y], [x0 + w, y]), kind: "grid" });
    s.labels.push({ id: `ly-${i}`, x: x0 - 8, y: y + 4, text: unit(v), anchor: "end", size: 10, muted: true });
  }
  s.labels.push({ id: "ly-0", x: x0 - 8, y: y0 + h + 4, text: unit(0), anchor: "end", size: 10, muted: true });
  const f = timeAxis(s, input, t0, t1, x0, w, y0 + h + 18, y0 + h, "cx");
  // La graduation du temps a tracé ses lignes jusqu'en bas : on les remonte sur toute la hauteur.
  s.lines = s.lines.map((l) => (l.id.startsWith("cx-g") ? { ...l, d: l.d.replace(/M([\d.-]+),[\d.-]+ L([\d.-]+),[\d.-]+/, `M$1,${y0} L$2,${y0 + h}`) } : l));
  return { X: f.X, Y, x0, y0, w, h, t0: f.t0, t1: f.t1 };
}

/** Courbe en escalier ou en ligne à partir de points (t, v). */
function path(c: Chart, pts: [number, number][], step = false): string {
  const out: [number, number][] = [];
  pts.forEach(([t, v], i) => {
    if (step && i) out.push([c.X(t), c.Y(pts[i - 1][1])]);
    out.push([c.X(t), c.Y(v)]);
  });
  return seg(...out);
}

function legend(s: Scene, c: Chart, items: { kind: "plan" | "real" | "total" | "ac" | "now"; text: string }[]) {
  items.forEach((it, i) => {
    const x = c.x0 + 10 + i * 240, y = c.y0 - 18;
    s.lines.push({ id: `lg-${i}`, d: seg([x, y], [x + 28, y]), kind: it.kind });
    s.labels.push({ id: `lgt-${i}`, x: x + 34, y: y + 4, text: it.text, size: 11 });
  });
}

/** Points d'une somme qui croît par paliers aux instants donnés. */
function cumul(events: [number, number][], from: number, start = 0): [number, number][] {
  const pts: [number, number][] = [[from, start]];
  let v = start;
  for (const [t, d] of [...events].sort((a, b) => a[0] - b[0])) { v += d; pts.push([t, v]); }
  return pts;
}

interface Track { leaves: T[]; plan: Map<string, Plan>; real: Map<string, Real>; now: number; t0: number; t1: number; total: number }

function track(input: DiagramInput): Track | string {
  if (!input.schedule) return EMPTY_SCHEDULE;
  const plan = planned(input);
  const leaves = leavesOf(buildTree(input)).filter((l) => plan.has(l.id));
  if (!leaves.length) return "Aucune tâche à dessiner.";
  const now = input.now ?? Date.now();
  const real = realised(input, leaves, plan, now);
  const anyReal = leaves.some((l) => real.get(l.id)!.start !== null);
  const r = range([...leaves.flatMap((l) => [plan.get(l.id)!.start, plan.get(l.id)!.end, real.get(l.id)!.start, real.get(l.id)!.end]), anyReal ? now : null])!;
  const total = leaves.reduce((a, l) => a + durOf(l.node!, plan.get(l.id)), 0);
  return { leaves, plan, real, now, t0: r[0], t1: r[1], total };
}

const hours = (m: number) => `${Math.round(m / 6) / 10} h`.replace(".0 h", " h");

/** Burndown : le travail qui reste, prévu et réel, en heures. */
function burndown(input: DiagramInput): Scene {
  const s = scene();
  const k = track(input);
  if (typeof k === "string") return { ...s, empty: input.t(k) };
  const c = chart(s, input, k.t0, k.t1, k.total, hours);
  const planPts = cumul(k.leaves.map((l) => [k.plan.get(l.id)!.end, -durOf(l.node!, k.plan.get(l.id))]), k.t0, k.total);
  s.lines.push({ id: "prevu", d: path(c, planPts, true), kind: "plan" });
  const done = k.leaves.filter((l) => k.real.get(l.id)!.end !== null).map((l) => [k.real.get(l.id)!.end!, -durOf(l.node!, k.plan.get(l.id))] as [number, number]);
  const realPts = cumul(done.filter(([t]) => t <= k.now), k.t0, k.total);
  if (k.now > k.t0) realPts.push([Math.min(k.now, c.t1), realPts[realPts.length - 1][1]]);
  s.lines.push({ id: "reel", d: path(c, realPts, true), kind: "real" });
  s.lines.push({ id: "ideal", d: seg([c.X(k.t0), c.Y(k.total)], [c.X(k.t1), c.Y(0)]), kind: "total" });
  legend(s, c, [{ kind: "plan", text: input.t("Reste à faire prévu") }, { kind: "real", text: input.t("Reste à faire réel") }, { kind: "total", text: input.t("Rythme régulier") }]);
  nowLine(s, { X: c.X, x0: c.x0, width: c.w, t0: c.t0, t1: c.t1 }, k.now, c.y0, c.y0 + c.h, input);
  return fit(s);
}

/** Burnup : le nombre de tâches finies face au périmètre, prévu et réel. */
function burnup(input: DiagramInput): Scene {
  const s = scene();
  const k = track(input);
  if (typeof k === "string") return { ...s, empty: input.t(k) };
  const n = k.leaves.length;
  const c = chart(s, input, k.t0, k.t1, n, (v) => String(Math.round(v)));
  s.lines.push({ id: "perimetre", d: seg([c.X(c.t0), c.Y(n)], [c.X(c.t1), c.Y(n)]), kind: "total" });
  s.lines.push({ id: "prevu", d: path(c, cumul(k.leaves.map((l) => [k.plan.get(l.id)!.end, 1]), k.t0), true), kind: "plan" });
  const realPts = cumul(k.leaves.filter((l) => k.real.get(l.id)!.end !== null && k.real.get(l.id)!.end! <= k.now).map((l) => [k.real.get(l.id)!.end!, 1]), k.t0);
  if (k.now > k.t0) realPts.push([Math.min(k.now, c.t1), realPts[realPts.length - 1][1]]);
  s.lines.push({ id: "reel", d: path(c, realPts, true), kind: "real" });
  legend(s, c, [{ kind: "total", text: input.t("Périmètre : {n} tâches", { n }) }, { kind: "plan", text: input.t("Terminées, prévu") }, { kind: "real", text: input.t("Terminées, réel") }]);
  nowLine(s, { X: c.X, x0: c.x0, width: c.w, t0: c.t0, t1: c.t1 }, k.now, c.y0, c.y0 + c.h, input);
  return fit(s);
}

/**
 * Courbe en S et valeur acquise, en heures de travail :
 * - valeur planifiée (VP) : le travail prévu fait à chaque instant ;
 * - valeur acquise (VA) : le travail prévu des tâches réellement finies ;
 * - coût réel (CR) : le temps réellement passé sur les tâches commencées.
 * Les indices de délai (VA / VP) et de coût (VA / CR) sont donnés à l'instant présent.
 */
export function earnedValue(k: Track, at: number) {
  let pv = 0, ev = 0, ac = 0;
  for (const l of k.leaves) {
    const p = k.plan.get(l.id)!, a = k.real.get(l.id)!, d = durOf(l.node!, p);
    pv += at >= p.end ? d : at <= p.start ? 0 : (d * (at - p.start)) / (p.end - p.start);
    if (a.end !== null && a.end <= at) ev += d;
    if (a.start !== null && a.start < at) ac += Math.max(0, (Math.min(at, a.end ?? k.now) - a.start) / MIN);
  }
  return { pv, ev, ac };
}

function courbeS(input: DiagramInput): Scene {
  const s = scene();
  const k = track(input);
  if (typeof k === "string") return { ...s, empty: input.t(k) };
  const N = 80;
  const span = k.t1 - k.t0 || 3600e3;
  const at = (i: number) => k.t0 + (span * i) / N;
  const pts = Array.from({ length: N + 1 }, (_, i) => ({ t: at(i), ...earnedValue(k, at(i)) }));
  const vmax = Math.max(k.total, ...pts.map((p) => p.ac));
  const c = chart(s, input, k.t0, k.t1, vmax, hours);
  s.lines.push({ id: "vp", d: path(c, pts.map((p) => [p.t, p.pv])), kind: "plan" });
  const past = pts.filter((p) => p.t <= k.now);
  if (past.length > 1) {
    s.lines.push({ id: "va", d: path(c, past.map((p) => [p.t, p.ev])), kind: "real" });
    s.lines.push({ id: "cr", d: path(c, past.map((p) => [p.t, p.ac])), kind: "ac" });
  }
  legend(s, c, [{ kind: "plan", text: input.t("Valeur planifiée (VP)") }, { kind: "real", text: input.t("Valeur acquise (VA)") }, { kind: "ac", text: input.t("Coût réel en temps (CR)") }]);
  const nowV = earnedValue(k, Math.min(k.now, k.t1));
  if (k.now > k.t0) {
    const spi = nowV.pv ? nowV.ev / nowV.pv : 1, cpi = nowV.ac ? nowV.ev / nowV.ac : 1;
    s.labels.push({ id: "spi", x: c.x0 + 10, y: c.y0 + c.h + 50, text: input.t("Indice de délai (VA / VP) : {v}", { v: spi.toFixed(2) }), size: 12, bold: spi < 0.95 });
    s.labels.push({ id: "cpi", x: c.x0 + 320, y: c.y0 + c.h + 50, text: input.t("Indice de coût en temps (VA / CR) : {v}", { v: cpi.toFixed(2) }), size: 12, bold: cpi < 0.95 });
    s.labels.push({ id: "ev-note", x: c.x0 + 680, y: c.y0 + c.h + 50, text: input.t("Sous 1 : en retard, ou plus long que prévu"), size: 11, muted: true });
  }
  nowLine(s, { X: c.X, x0: c.x0, width: c.w, t0: c.t0, t1: c.t1 }, k.now, c.y0, c.y0 + c.h, input);
  return fit(s);
}

/** Flux cumulés : à chaque instant, combien de tâches sont terminées, en cours, à faire. */
function fluxCumules(input: DiagramInput): Scene {
  const s = scene();
  const k = track(input);
  if (typeof k === "string") return { ...s, empty: input.t(k) };
  const starts = k.leaves.map((l) => k.real.get(l.id)!.start).filter((x): x is number => x !== null);
  if (!starts.length) return { ...s, empty: input.t("Aucune tâche commencée pour l'instant : le diagramme se remplit au fil des changements de statut.") };
  const from = Math.min(...starts, k.t0), to = Math.max(k.now, from + 3600e3);
  const n = k.leaves.length;
  const c = chart(s, input, from, to, n, (v) => String(Math.round(v)));
  const N = 90;
  const sample = Array.from({ length: N + 1 }, (_, i) => {
    const t = from + ((to - from) * i) / N;
    let done = 0, doing = 0;
    for (const l of k.leaves) {
      const a = k.real.get(l.id)!;
      if (a.end !== null && a.end <= t) done++;
      else if (a.start !== null && a.start <= t) doing++;
    }
    return { t, done, doing };
  });
  const band = (id: string, tone: Tone, lo: (p: typeof sample[number]) => number, hi: (p: typeof sample[number]) => number, title: string) => {
    const up = sample.map((p) => `${r1(c.X(p.t))},${r1(c.Y(hi(p)))}`);
    const down = [...sample].reverse().map((p) => `${r1(c.X(p.t))},${r1(c.Y(lo(p)))}`);
    s.areas.push({ id, d: `M${up.join(" L")} L${down.join(" L")} Z`, tone, title });
  };
  band("cfd-termine", "termine", () => 0, (p) => p.done, input.statusLabel("termine"));
  band("cfd-en_cours", "en_cours", (p) => p.done, (p) => p.done + p.doing, input.statusLabel("en_cours"));
  band("cfd-a_faire", "a_faire", (p) => p.done + p.doing, () => n, input.statusLabel("a_faire"));
  (["a_faire", "en_cours", "termine"] as Status[]).forEach((st, i) => {
    s.boxes.push({ id: `cl-${st}`, x: c.x0 + 10 + i * 170, y: c.y0 - 26, w: 14, h: 14, shape: "round", tone: st, heat: 1, lines: [] });
    s.labels.push({ id: `clt-${st}`, x: c.x0 + 30 + i * 170, y: c.y0 - 15, text: input.statusLabel(st), size: 11 });
  });
  return fit(s);
}

/** Histogramme de charge : heures prévues par personne et par tranche de temps, empilées. */
function histogramme(input: DiagramInput): Scene {
  const s = scene();
  const k = track(input);
  if (typeof k === "string") return { ...s, empty: input.t(k) };
  const span = (k.t1 - k.t0) / MIN;
  const step = TICKS.find((m) => span / m <= 36) ?? TICKS[TICKS.length - 1];
  const off = new Date(k.t0).getTimezoneOffset() * MIN;
  const b0 = Math.floor((k.t0 - off) / (step * MIN)) * step * MIN + off;
  const buckets: number[] = [];
  for (let t = b0; t < k.t1; t += step * MIN) buckets.push(t);
  const people: string[] = [];
  const load = new Map<string, number[]>();
  for (const l of k.leaves) {
    const p = k.plan.get(l.id)!;
    if (p.end <= p.start) continue;
    for (const who of l.node!.assignees.length ? l.node!.assignees.map((a) => a.user_id) : [NOBODY]) {
      if (!load.has(who)) { load.set(who, buckets.map(() => 0)); people.push(who); }
      const row = load.get(who)!;
      buckets.forEach((b, i) => { row[i] += Math.max(0, Math.min(p.end, b + step * MIN) - Math.max(p.start, b)) / MIN; });
    }
  }
  if (!people.length) return { ...s, empty: input.t("Aucune tâche à dessiner.") };
  people.sort((a, b) => (a === NOBODY ? 1 : b === NOBODY ? -1 : input.nameOf(a).localeCompare(input.nameOf(b))));
  const totals = buckets.map((_, i) => people.reduce((a, p) => a + load.get(p)![i], 0));
  const hourly = step < 1440;
  const c = chart(s, input, b0, b0 + buckets.length * step * MIN, Math.max(...totals, hourly ? step : 0), hours);
  const bw = c.w / buckets.length;
  buckets.forEach((b, i) => {
    let acc = 0;
    people.forEach((p, j) => {
      const v = load.get(p)![i];
      if (v <= 0) return;
      const y1 = c.Y(acc + v), y2 = c.Y(acc);
      s.boxes.push({ id: `h-${i}-${p}`, x: c.X(b) + 2, y: y1, w: Math.max(2, bw - 4), h: Math.max(1, y2 - y1), shape: "rect", tone: `c${(j % 8) as 0}` as Tone, heat: 0.85, lines: [], title: `${p === NOBODY ? input.t("Sans intervenant") : input.nameOf(p)} : ${hours(v)}` });
      acc += v;
    });
  });
  // Tranches d'une heure ou de quelques heures : au-dessus du trait, une personne seule ne suffit pas.
  if (hourly) {
    s.lines.push({ id: "capacite", d: seg([c.x0, c.Y(step)], [c.x0 + c.w, c.Y(step)]), kind: "total" });
    s.labels.push({ id: "capacite-t", x: c.x0 + c.w - 4, y: c.Y(step) - 5, text: input.t("une personne à plein temps"), anchor: "end", size: 10, muted: true });
  }
  // Légende à droite du graphique, une personne par ligne.
  people.forEach((p, j) => {
    const x = c.x0 + c.w + 24, y = c.y0 + j * 22;
    s.boxes.push({ id: `hl-${p}`, x, y, w: 14, h: 14, shape: "round", tone: `c${(j % 8) as 0}` as Tone, heat: 1, lines: [] });
    s.labels.push({ id: `hlt-${p}`, x: x + 20, y: y + 11, text: clip(p === NOBODY ? input.t("Sans intervenant") : input.nameOf(p), 170, 11), size: 11 });
  });
  return fit(s);
}

/** Pareto : le travail restant par personne, du plus chargé au moins chargé, avec le cumul. */
function pareto(input: DiagramInput): Scene {
  const s = scene();
  const plan = planned(input);
  const open = leavesOf(buildTree(input)).filter((l) => l.node!.status !== "termine");
  const per = new Map<string, number>();
  for (const l of open) {
    const d = durOf(l.node!, plan.get(l.id));
    for (const who of l.node!.assignees.length ? l.node!.assignees.map((a) => a.user_id) : [NOBODY]) per.set(who, (per.get(who) ?? 0) + d);
  }
  const bars = [...per].filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
  if (!bars.length) return { ...s, empty: input.t("Plus rien à faire : toutes les tâches sont terminées.") };
  const total = bars.reduce((a, [, v]) => a + v, 0);
  const x0 = 80, y0 = 40, w = Math.max(400, bars.length * 110), h = 360;
  const Y = (v: number) => y0 + h - (v / bars[0][1]) * h;
  const P = (pct: number) => y0 + h - (pct / 100) * h;
  s.lines.push({ id: "axe-x", d: seg([x0, y0 + h], [x0 + w, y0 + h]), kind: "axis" });
  s.lines.push({ id: "axe-y", d: seg([x0, y0], [x0, y0 + h]), kind: "axis" });
  s.lines.push({ id: "axe-p", d: seg([x0 + w, y0], [x0 + w, y0 + h]), kind: "axis" });
  for (let i = 0; i <= 4; i++) {
    s.labels.push({ id: `ly-${i}`, x: x0 - 8, y: Y((bars[0][1] * i) / 4) + 4, text: hours((bars[0][1] * i) / 4), anchor: "end", size: 10, muted: true });
    s.labels.push({ id: `lp-${i}`, x: x0 + w + 8, y: P(25 * i) + 4, text: `${25 * i} %`, size: 10, muted: true });
  }
  s.lines.push({ id: "p80", d: seg([x0, P(80)], [x0 + w, P(80)]), kind: "total" });
  const bw = w / bars.length;
  let cum = 0;
  const pts: [number, number][] = [];
  bars.forEach(([who, v], i) => {
    const name = who === NOBODY ? input.t("Sans intervenant") : input.nameOf(who);
    const x = x0 + i * bw + 10;
    s.boxes.push({ id: `b-${who}`, x, y: Y(v), w: bw - 20, h: y0 + h - Y(v), shape: "rect", tone: "accent", heat: 0.8, lines: [], title: `${name} : ${hours(v)}` });
    s.labels.push({ id: `bv-${who}`, x: x + (bw - 20) / 2, y: Y(v) - 6, text: hours(v), anchor: "middle", size: 10 });
    s.labels.push({ id: `bn-${who}`, x: x + (bw - 20) / 2, y: y0 + h + 16, text: clip(name, bw - 10, 11), anchor: "middle", size: 11 });
    cum += v;
    pts.push([x + (bw - 20) / 2, P((100 * cum) / total)]);
  });
  s.lines.push({ id: "cumul", d: seg(...pts), kind: "real" });
  pts.forEach(([x, y], i) => s.boxes.push({ id: `pt-${i}`, x: x - 4, y: y - 4, w: 8, h: 8, shape: "circle", tone: "root", lines: [] }));
  s.labels.push({ id: "titre", x: x0, y: y0 - 16, text: input.t("Travail restant par intervenant ({total} en tout) et part cumulée", { total: hours(total) }), size: 12, bold: true });
  return fit(s, 40);
}

// --- Priorités et cycle de vie -------------------------------------------------------------

/**
 * Eisenhower : important = point clé ou chemin critique ; urgent = en retard, échéance dans les
 * 48 heures ou début prévu dans les 24 heures.
 */
function eisenhower(input: DiagramInput): Scene {
  const s = scene();
  const plan = planned(input);
  const now = input.now ?? Date.now();
  const open = leavesOf(buildTree(input)).filter((l) => l.node!.status !== "termine");
  if (!open.length) return { ...s, empty: input.t("Plus rien à faire : toutes les tâches sont terminées.") };
  const important = (l: T) => l.node!.is_key_point || !!plan.get(l.id)?.critical;
  const urgent = (l: T) => {
    const due = l.node!.due_at ? Date.parse(l.node!.due_at) : null, p = plan.get(l.id);
    return (due !== null && (due < now || due - now < 48 * 3600e3 || (p && p.end > due))) || (!!p && p.start - now < 24 * 3600e3 && p.end > now - 24 * 3600e3);
  };
  const Q = 470, QH = 300, x0 = 70, y0 = 40;
  const quads: { id: string; title: string; tone: Tone; pick: (l: T) => boolean; col: number; row: number }[] = [
    { id: "faire", title: input.t("Urgent et important : à faire maintenant"), tone: "bloque", pick: (l) => urgent(l) && important(l), col: 0, row: 0 },
    { id: "planifier", title: input.t("Important, pas urgent : à planifier"), tone: "en_cours", pick: (l) => !urgent(l) && important(l), col: 1, row: 0 },
    { id: "deleguer", title: input.t("Urgent, pas important : à déléguer"), tone: "accent", pick: (l) => urgent(l) && !important(l), col: 0, row: 1 },
    { id: "reporter", title: input.t("Ni urgent ni important : à reporter"), tone: "a_faire", pick: (l) => !urgent(l) && !important(l), col: 1, row: 1 },
  ];
  for (const q of quads) {
    const x = x0 + q.col * (Q + 10), y = y0 + q.row * (QH + 10);
    s.areas.push({ id: `q-${q.id}`, d: `M${x},${y} h${Q} v${QH} h${-Q} Z`, tone: "lane" });
    s.boxes.push({ id: `qt-${q.id}`, x: x + 8, y: y + 8, w: Q - 16, h: 26, shape: "round", tone: q.tone, heat: 0.18, lines: [q.title] });
    const mine = open.filter(q.pick);
    const max = 2 * Math.floor((QH - 50) / 30);
    mine.slice(0, max).forEach((l, i) => {
      const n = l.node!;
      s.boxes.push({ id: `${q.id}-${l.id}`, node: l.id, x: x + 10 + (i % 2) * ((Q - 30) / 2 + 10), y: y + 44 + Math.floor(i / 2) * 30, w: (Q - 30) / 2, h: 24, shape: n.kind === "jalon" ? "pill" : "rect", tone: n.status, key: n.is_key_point, lines: [clip(n.title, (Q - 30) / 2 - 14, 11)], title: tip(n, input) });
    });
    if (mine.length > max) s.labels.push({ id: `qm-${q.id}`, x: x + Q - 12, y: y + QH - 8, text: input.t("+ {n} autres", { n: mine.length - max }), anchor: "end", size: 11, muted: true });
  }
  s.labels.push({ id: "ax-u", x: x0 + Q / 2, y: y0 + 2 * QH + 40, text: input.t("Urgent"), anchor: "middle", size: 12, bold: true });
  s.labels.push({ id: "ax-nu", x: x0 + Q + 10 + Q / 2, y: y0 + 2 * QH + 40, text: input.t("Pas urgent"), anchor: "middle", size: 12, bold: true });
  s.labels.push({ id: "ax-i", x: x0 - 20, y: y0 + QH / 2, text: input.t("Important"), anchor: "middle", size: 12, bold: true, rotate: -90 });
  s.labels.push({ id: "ax-ni", x: x0 - 20, y: y0 + QH + 10 + QH / 2, text: input.t("Pas important"), anchor: "middle", size: 12, bold: true, rotate: -90 });
  return fit(s);
}

/** Cycle en V : les phases descendent à gauche (conception), remontent à droite (vérification). */
function cycleV(input: DiagramInput): Scene {
  const s = scene();
  const secs = sections(buildTree(input));
  if (secs.length < 2) return { ...s, empty: input.t("Il faut au moins deux phases pour dessiner un cycle en V.") };
  const left = secs.slice(0, Math.ceil(secs.length / 2)), right = secs.slice(Math.ceil(secs.length / 2));
  const W = 190, H = 44, DX = 120, DY = 80, x0 = 30, y0 = 40;
  const pos: { t: T; x: number; y: number }[] = [];
  left.forEach((t, i) => pos.push({ t, x: x0 + i * DX, y: y0 + i * DY }));
  const bottomX = x0 + (left.length - 1) * DX;
  // La branche droite remonte : sa dernière phase revient au niveau de la première.
  right.forEach((t, i) => pos.push({ t, x: bottomX + (i + 1) * DX, y: y0 + (right.length - 1 - i) * DY }));
  for (let i = 1; i < pos.length; i++) {
    const a = pos[i - 1], b = pos[i];
    s.lines.push({ id: `v-${i}`, d: seg([a.x + W / 2, a.y + H], [b.x + W / 2, b.y + (b.y > a.y ? 0 : H)]), kind: "flow", arrow: true });
  }
  pos.forEach(({ t, x, y }) => s.boxes.push({ id: t.id, node: t.node?.id, x, y, w: W, h: H, shape: "round", tone: "phase", lines: [clip(t.title, W - 16, 12), `${input.pct?.get(t.id) ?? 0} %`], title: tip(t.node, input) }));
  // Chaque phase de gauche est vérifiée par celle qui lui fait face à droite.
  right.forEach((t, i) => {
    const r = pos[left.length + i], l = pos.find((p) => p.y === r.y && left.includes(p.t));
    if (!l) return;
    s.lines.push({ id: `vv-${t.id}`, d: seg([l.x + W, l.y + H / 2], [r.x, r.y + H / 2]), kind: "dep", arrow: true });
    s.labels.push({ id: `vvl-${t.id}`, x: (l.x + W + r.x) / 2, y: l.y + H / 2 - 6, text: input.t("vérifie"), anchor: "middle", size: 10, muted: true });
  });
  s.labels.push({ id: "conception", x: x0, y: y0 - 14, text: input.t("Conception"), size: 12, bold: true });
  s.labels.push({ id: "validation", x: Math.max(...pos.map((p) => p.x)) + W, y: y0 - 14, text: input.t("Vérification et validation"), anchor: "end", size: 12, bold: true });
  return fit(s);
}

export const PLANNING_BUILDERS = {
  gantt_detail: ganttDetail, gantt_phases: ganttPhases, gantt_personnes: ganttPeople, gantt_jalons: ganttMilestones, gantt_reel: ganttActual,
  roadmap, burndown, burnup, courbe_s: courbeS, flux_cumules: fluxCumules, histogramme, pareto, eisenhower, cycle_v: cycleV,
};
