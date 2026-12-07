// Tracé des liens de la carte, sans React : testé par `npm test` (tests/liens.test.ts).
//
// Liens parent → sous-tâche : un éventail de courbes. Toutes les sous-tâches d'un même parent
// partent du même point de sortie et se courbent sur la même distance horizontale (le « pli »,
// commun à la fratrie), puis filent droit jusqu'à leur tuile. À une même abscisse, chaque courbe
// est donc à une hauteur qui suit l'ordre de sa sous-tâche : deux liens d'un même parent ne se
// croisent jamais, et il n'y a plus d'angles droits.
//
// Liens de dépendance (pointillés) : une courbe entre les côtés les plus proches des deux tuiles,
// au lieu de partir toujours de la droite pour revenir par la gauche.

/** Pli le plus court et le plus long, en pixels de carte. */
export const BEND_MIN = 40, BEND_MAX = 260;
/** Écart vertical sous lequel une sous-tâche est reliée par un trait droit. */
const FLAT = 1;

const f = (n: number) => Math.round(n * 10) / 10;

/**
 * Pli commun d'une fratrie : la distance horizontale entre la sortie du parent et la sous-tâche
 * la plus proche (celles posées à gauche du parent n'en font pas partie), bornée. Rend null si
 * aucune sous-tâche n'est assez à droite pour une courbe en éventail.
 */
export function sharedBend(sx: number, childLeftXs: number[]): number | null {
  const gaps = childLeftXs.map((x) => x - sx).filter((d) => d >= BEND_MIN);
  if (!gaps.length) return null;
  return Math.min(BEND_MAX, Math.min(...gaps));
}

/** Vrai si la sous-tâche peut être reliée en éventail avec ce pli (à quelques pixels de poignée près). */
export function fanFits(sx: number, tx: number, bend: number | null): bend is number {
  return bend !== null && tx - sx >= Math.max(BEND_MIN / 2, bend - 12);
}

/**
 * Lien en éventail : une courbe en S de la sortie du parent jusqu'à la hauteur de la sous-tâche,
 * sur la distance « bend », puis un trait droit jusqu'à elle. Rend null si la sous-tâche est trop
 * à gauche (la carte trace alors une courbe entre les côtés en vis-à-vis).
 */
export function fanPath(sx: number, sy: number, tx: number, ty: number, bend: number | null): string | null {
  if (!fanFits(sx, tx, bend)) return null;
  if (Math.abs(ty - sy) < FLAT) return `M${f(sx)},${f(sy)} L${f(tx)},${f(ty)}`;
  const ex = Math.min(sx + bend, tx), mx = (sx + ex) / 2;
  const d = `M${f(sx)},${f(sy)} C${f(mx)},${f(sy)} ${f(mx)},${f(ty)} ${f(ex)},${f(ty)}`;
  return tx - ex > 0.5 ? `${d} L${f(tx)},${f(ty)}` : d;
}

/** Points du lien en éventail, pour l'effet pieuvre qui ondule autour du même tracé. */
export function fanPoints(sx: number, sy: number, tx: number, ty: number, bend: number | null, samples = 16): { x: number; y: number }[] {
  const b = fanFits(sx, tx, bend) ? Math.min(bend, tx - sx) : Math.max(1, Math.abs(tx - sx));
  const pts: { x: number; y: number }[] = [];
  for (let i = 0; i <= samples; i++) {
    const u = i / samples, a = 1 - u;
    // Contrôles en (sx + b/2, sy) et (sx + b/2, ty) : x ne dépend pas de ty, y suit ty dans l'ordre.
    pts.push({ x: sx + b * (1.5 * a * a * u + 1.5 * a * u * u + u * u * u), y: sy + (ty - sy) * (3 * a * u * u + u * u * u) });
  }
  if (tx - (sx + b) > 0.5) pts.push({ x: tx, y: ty });
  return pts;
}

export type Side = "left" | "right" | "top" | "bottom";
export type Rect = { x: number; y: number; w: number; h: number };
export type Anchor = { x: number; y: number; side: Side };

/**
 * Points d'accroche d'un lien de dépendance : les côtés qui se font face. Côte à côte, on relie
 * les bords gauche et droit ; l'une au-dessus de l'autre, le bas de la première au haut de la seconde.
 */
export function facingSides(a: Rect, b: Rect): { from: Anchor; to: Anchor } {
  const acx = a.x + a.w / 2, acy = a.y + a.h / 2, bcx = b.x + b.w / 2, bcy = b.y + b.h / 2;
  const gapX = Math.max(b.x - (a.x + a.w), a.x - (b.x + b.w));
  const gapY = Math.max(b.y - (a.y + a.h), a.y - (b.y + b.h));
  if (gapX >= gapY) {
    return bcx >= acx
      ? { from: { x: a.x + a.w, y: acy, side: "right" }, to: { x: b.x, y: bcy, side: "left" } }
      : { from: { x: a.x, y: acy, side: "left" }, to: { x: b.x + b.w, y: bcy, side: "right" } };
  }
  // Même colonne : un lien par le milieu traverserait les tuiles posées entre les deux.
  // On passe sur le côté droit, en arc.
  if (Math.abs(acx - bcx) < Math.min(a.w, b.w) / 2) {
    return { from: { x: a.x + a.w, y: acy, side: "right" }, to: { x: b.x + b.w, y: bcy, side: "right" } };
  }
  return bcy >= acy
    ? { from: { x: acx, y: a.y + a.h, side: "bottom" }, to: { x: bcx, y: b.y, side: "top" } }
    : { from: { x: acx, y: a.y, side: "top" }, to: { x: bcx, y: b.y + b.h, side: "bottom" } };
}

const OUT: Record<Side, [number, number]> = { left: [-1, 0], right: [1, 0], top: [0, -1], bottom: [0, 1] };

/** Courbe de Bézier entre deux accroches, avec le point du milieu pour poser l'étiquette. */
export function curve(from: Anchor, to: Anchor): { path: string; mid: { x: number; y: number } } {
  const dist = Math.hypot(to.x - from.x, to.y - from.y);
  // Arc sur un même côté : assez large pour contourner les tuiles, sans partir trop loin.
  const d = from.side === to.side ? Math.min(110, Math.max(36, dist * 0.3)) : Math.max(30, dist * 0.4);
  const [ax, ay] = OUT[from.side], [bx, by] = OUT[to.side];
  const c1 = { x: from.x + ax * d, y: from.y + ay * d }, c2 = { x: to.x + bx * d, y: to.y + by * d };
  const mid = {
    x: 0.125 * from.x + 0.375 * c1.x + 0.375 * c2.x + 0.125 * to.x,
    y: 0.125 * from.y + 0.375 * c1.y + 0.375 * c2.y + 0.125 * to.y,
  };
  return { path: `M${f(from.x)},${f(from.y)} C${f(c1.x)},${f(c1.y)} ${f(c2.x)},${f(c2.y)} ${f(to.x)},${f(to.y)}`, mid };
}
