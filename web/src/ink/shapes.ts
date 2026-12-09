// Reconnaissance des formes dessinées d'un seul tracé (ou de quelques tracés recollés).
//
// Méthode : mesures géométriques simples, sans apprentissage, inspirées des reconnaisseurs
// de croquis classiques (CALI, Paleo) :
// - tracé fermé : on compare l'aire de l'enveloppe convexe à celle du cadre (1 pour un
//   rectangle, π/4 pour une ellipse, 1/2 pour un losange ou un triangle), on mesure l'écart à
//   l'ellipse inscrite et on compte les coins après simplification de Douglas-Peucker ;
// - tracé ouvert : rectitude (distance entre les bouts / longueur), pointe de flèche faite
//   sans lever le stylet (le tracé repart en arrière au bout), « V » isolé qui servira de
//   pointe à un trait voisin, rature en zigzag.
import {
  bbox, type Box, center, diag, dist, polygonArea, type Pt, pathLength, resample, simplify, turn,
} from "./geometry.ts";

export type ClosedKind = "rect" | "ellipse" | "diamond" | "triangle";

export type Shape =
  | { kind: ClosedKind; box: Box; score: number }
  /** Trait droit ; head = bout(s) portant une pointe de flèche. */
  | { kind: "line"; a: Pt; b: Pt; head: Head }
  /** Trait courbe ou coudé (connecteur possible). */
  | { kind: "path"; a: Pt; b: Pt; head: Head; pts: Pt[] }
  /** Petit « V » ou « < » : pointe de flèche dessinée à part. */
  | { kind: "vee"; tip: Pt; back: Pt }
  /** Zigzag serré : geste de rature. */
  | { kind: "scratch"; box: Box }
  /** Rien de reconnaissable : écriture ou dessin libre. */
  | { kind: "ink" };

export type Head = "" | "a" | "b" | "ab";

export interface Features {
  box: Box;
  diag: number;
  len: number;
  /** Écart entre le premier et le dernier point. */
  gap: number;
  closed: boolean;
  straightness: number;
}

export function features(pts: readonly Pt[]): Features {
  const box = bbox(pts);
  const d = diag(box);
  const len = pathLength(pts);
  const gap = pts.length ? dist(pts[0], pts[pts.length - 1]) : 0;
  // Fermé : les bouts se rejoignent et le chemin fait le tour (au moins 1,8 fois la diagonale).
  const closed = len > 0 && d > 0 && gap < Math.max(0.22 * d, 0.12 * len) && len > 1.8 * d;
  return { box, diag: d, len, gap, closed, straightness: len ? gap / len : 0 };
}

/** Enveloppe convexe (chaîne monotone d'Andrew). */
export function hull(pts: readonly Pt[]): Pt[] {
  const s = [...pts].sort((a, b) => a.x - b.x || a.y - b.y);
  if (s.length < 3) return s;
  const cross = (o: Pt, a: Pt, b: Pt) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
  const lo: Pt[] = [], up: Pt[] = [];
  for (const p of s) {
    while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) lo.pop();
    lo.push(p);
  }
  for (let i = s.length - 1; i >= 0; i--) {
    const p = s[i];
    while (up.length >= 2 && cross(up[up.length - 2], up[up.length - 1], p) <= 0) up.pop();
    up.push(p);
  }
  return lo.slice(0, -1).concat(up.slice(0, -1));
}

/** Coins d'un tracé fermé : sommets simplifiés où le tracé tourne franchement. */
function corners(pts: readonly Pt[], d: number): Pt[] {
  const ring = simplify(resample(pts, 96), 0.075 * d);
  // Le premier et le dernier point se rejoignent : on retire le doublon.
  if (ring.length > 2 && dist(ring[0], ring[ring.length - 1]) < 0.18 * d) ring.pop();
  const out: Pt[] = [];
  for (let i = 0; i < ring.length; i++) {
    const a = ring[(i - 1 + ring.length) % ring.length], b = ring[i], c = ring[(i + 1) % ring.length];
    if (turn(a, b, c) > 38) out.push(b);
  }
  return out;
}

/** Classe un tracé fermé. score : confiance de 0 à 1. */
export function closedShape(pts: readonly Pt[]): { kind: ClosedKind; score: number } {
  const f = features(pts);
  const r = resample(pts, 96);
  const h = hull(r);
  const fill = Math.abs(polygonArea(h)) / Math.max(f.box.w * f.box.h, 1e-6);
  // Écart moyen à l'ellipse inscrite dans le cadre.
  const c = center(f.box), rx = Math.max(f.box.w / 2, 1e-6), ry = Math.max(f.box.h / 2, 1e-6);
  let dev = 0;
  for (const p of r) dev += Math.abs(Math.hypot((p.x - c.x) / rx, (p.y - c.y) / ry) - 1);
  dev /= r.length;
  const k = corners(pts, f.diag);
  // Coins d'un losange : près du milieu des côtés du cadre.
  const mid = k.filter((p) => {
    const nx = (p.x - f.box.x) / Math.max(f.box.w, 1e-6), ny = (p.y - f.box.y) / Math.max(f.box.h, 1e-6);
    return (Math.abs(nx - 0.5) < 0.22 && (ny < 0.2 || ny > 0.8)) || (Math.abs(ny - 0.5) < 0.22 && (nx < 0.2 || nx > 0.8));
  }).length;
  const atCorners = k.filter((p) => {
    const nx = (p.x - f.box.x) / Math.max(f.box.w, 1e-6), ny = (p.y - f.box.y) / Math.max(f.box.h, 1e-6);
    return (nx < 0.25 || nx > 0.75) && (ny < 0.25 || ny > 0.75);
  }).length;

  const scores: Record<ClosedKind, number> = {
    rect: Math.max(0, 1 - Math.abs(fill - 0.95) * 3.2) * (atCorners >= 3 ? 1 : atCorners === 2 ? 0.75 : 0.45) * (dev > 0.1 ? 1 : 0.6),
    ellipse: Math.max(0, 1 - Math.abs(fill - 0.79) * 4) * Math.max(0, 1 - Math.max(dev - 0.06, 0) * 5) * (k.length <= 2 ? 1 : k.length === 3 ? 0.8 : 0.55),
    diamond: Math.max(0, 1 - Math.abs(fill - 0.52) * 3.5) * (mid >= 3 ? 1 : mid === 2 ? 0.6 : 0.3) * (k.length >= 4 ? 1 : 0.7),
    triangle: Math.max(0, 1 - Math.abs(fill - 0.5) * 3.5) * (k.length === 3 ? 1 : k.length === 4 ? 0.55 : 0.3) * (mid >= 3 ? 0.6 : 1),
  };
  let best: ClosedKind = "rect";
  for (const key of Object.keys(scores) as ClosedKind[]) if (scores[key] > scores[best]) best = key;
  return { kind: best, score: Math.min(1, scores[best]) };
}

/** Un « V » : trois sommets, demi-tour franc au milieu, deux branches de longueur proche. */
function vee(pts: readonly Pt[], f: Features): { tip: Pt; back: Pt } | null {
  if (f.closed || f.len < 4) return null;
  const s = simplify(pts, Math.max(0.12 * f.diag, 1));
  if (s.length !== 3) return null;
  const [a, tip, b] = s;
  const la = dist(a, tip), lb = dist(tip, b);
  if (Math.min(la, lb) / Math.max(la, lb) < 0.4) return null;
  const ang = turn(a, tip, b);
  if (ang < 95 || ang > 165) return null;
  return { tip, back: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } };
}

/** Nombre de demi-tours francs : beaucoup = zigzag (rature). */
function reversals(pts: readonly Pt[], d: number): number {
  const s = simplify(pts, Math.max(0.08 * d, 1.5));
  let n = 0;
  // Seuls comptent les allers-retours amples (le tremblement de la main ou de la souris ne compte pas).
  for (let i = 1; i < s.length - 1; i++) {
    if (turn(s[i - 1], s[i], s[i + 1]) > 125 && dist(s[i - 1], s[i]) > 0.3 * d && dist(s[i], s[i + 1]) > 0.3 * d) n++;
  }
  return n;
}

/**
 * Pointe de flèche dessinée sans lever le stylet : le tracé suit la tige puis revient en
 * arrière sur une ou deux branches courtes au bout. Renvoie la tige et le bout qui porte
 * la pointe, ou null.
 */
function oneStrokeArrow(pts: readonly Pt[], f: Features): { a: Pt; b: Pt; head: Head } | null {
  const s = simplify(pts, Math.max(0.06 * f.diag, 1.5));
  if (s.length < 3 || s.length > 7) return null;
  const segs = s.slice(1).map((p, i) => dist(s[i], p));
  let main = 0;
  for (let i = 1; i < segs.length; i++) if (segs[i] > segs[main]) main = i;
  const shaft = segs[main];
  if (shaft < 0.5 * f.len) return null;
  const after = segs.slice(main + 1), before = segs.slice(0, main);
  const short = (xs: number[]) => xs.every((l) => l < 0.55 * shaft) && xs.reduce((x, y) => x + y, 0) < 1.3 * shaft;
  // Pointe à la fin : la tige va de s[main] à s[main+1], puis le tracé repart en arrière.
  if (after.length >= 1 && after.length <= 3 && !before.length && short(after)) {
    const tip = s[main + 1];
    if (turn(s[main], tip, s[main + 2]) > 110) return { a: s[main], b: tip, head: "b" };
  }
  // Pointe dessinée d'abord, puis la tige qui en part.
  if (before.length >= 1 && before.length <= 3 && !after.length && short(before)) {
    const tip = s[main];
    if (turn(s[main - 1], tip, s[main + 1]) > 110) return { a: tip, b: s[main + 1], head: "a" };
  }
  return null;
}

/** Classe un tracé, sans tenir compte de sa taille (c'est l'analyse d'ensemble qui le fait). */
export function classify(pts: readonly Pt[]): Shape {
  if (pts.length < 2) return { kind: "ink" };
  const f = features(pts);
  if (f.diag < 1) return { kind: "ink" };
  if (f.len > 3.2 * f.diag && reversals(pts, f.diag) >= 4) return { kind: "scratch", box: f.box };
  if (f.closed) {
    const c = closedShape(pts);
    if (c.score >= 0.25) return { kind: c.kind, box: f.box, score: c.score };
    return { kind: "ink" };
  }
  const v = vee(pts, f);
  if (v) return { kind: "vee", ...v };
  const arrow = oneStrokeArrow(pts, f);
  if (arrow) return { kind: "line", ...arrow };
  if (f.straightness > 0.93) return { kind: "line", a: pts[0], b: pts[pts.length - 1], head: "" };
  return { kind: "path", a: pts[0], b: pts[pts.length - 1], head: "", pts: simplify(pts, Math.max(0.02 * f.diag, 1)) };
}
