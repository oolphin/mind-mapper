// Tracé des liens de la carte, sans React : testé par `npm test` (tests/liens.test.ts).
//
// Liens parent → sous-tâche : un arbre. Toutes les sous-tâches d'un même parent partagent le
// même tronc vertical, posé juste à droite du parent ; chaque sous-tâche s'en détache par une
// branche horizontale à sa hauteur. Comme les branches sont à des hauteurs différentes et que le
// tronc est commun, les liens d'un même parent ne se croisent jamais et ne forment plus de
// faisceau de traits parallèles.
//
// Liens de dépendance (pointillés) : une courbe entre les côtés les plus proches des deux tuiles,
// au lieu de partir toujours de la droite pour revenir par la gauche.

/** Distance entre le bord droit du parent et son tronc. */
export const TRUNK = 28;
/** Rayon des coins arrondis de l'arbre. */
const RADIUS = 8;
/** En dessous de cet écart entre le tronc et la sous-tâche, l'arbre n'a plus la place : on passe à une courbe. */
const ROOM = 12;

const f = (n: number) => Math.round(n * 10) / 10;

/** Abscisse du tronc pour un parent dont la poignée de sortie est en sx. */
export function trunkX(sx: number): number {
  return sx + TRUNK;
}

/** Vrai si la sous-tâche est assez à droite de son parent pour être reliée en arbre. */
export function treeFits(sx: number, tx: number): boolean {
  return tx >= trunkX(sx) + ROOM;
}

/**
 * Lien en arbre : sortie du parent, tronc commun, branche jusqu'à la sous-tâche.
 * Rend null quand la sous-tâche est à gauche du tronc (la carte trace alors une courbe).
 */
export function treePath(sx: number, sy: number, tx: number, ty: number): string | null {
  if (!treeFits(sx, tx)) return null;
  const dy = ty - sy;
  if (Math.abs(dy) < 1) return `M${f(sx)},${f(sy)} L${f(tx)},${f(ty)}`;
  const x = trunkX(sx), dir = Math.sign(dy);
  // Même rayon pour toutes les branches d'un parent, sauf si la branche est trop proche du départ.
  const r = Math.min(RADIUS, Math.abs(dy) / 2);
  return [
    `M${f(sx)},${f(sy)}`,
    `L${f(x - r)},${f(sy)}`,
    `Q${f(x)},${f(sy)} ${f(x)},${f(sy + dir * r)}`,
    `L${f(x)},${f(ty - dir * r)}`,
    `Q${f(x)},${f(ty)} ${f(x + r)},${f(ty)}`,
    `L${f(tx)},${f(ty)}`,
  ].join(" ");
}

/** Points du lien en arbre (sans arrondi), pour l'effet pieuvre qui ondule autour. */
export function treePoints(sx: number, sy: number, tx: number, ty: number): { x: number; y: number }[] {
  const x = treeFits(sx, tx) ? trunkX(sx) : (sx + tx) / 2;
  return [{ x: sx, y: sy }, { x, y: sy }, { x, y: ty }, { x: tx, y: ty }];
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
