// Croquis réalistes tracés à la souris, repris d'une vraie capture : un oiseau, un avion, une
// grille, deux formes libres reliées, une pyramide. Coordonnées en pixels d'écran.
import type { Stroke } from "../src/ink/geometry.ts";
import { poly, rng, sid } from "./inkSynth.ts";

type P = [number, number];

/** Courbe lissée passant près des points (Catmull-Rom), avec un léger tremblement. */
export function curve(points: P[], seed = 5, closed = false): Stroke {
  const r = rng(seed);
  const src = closed ? [...points, points[0], points[1]] : points;
  const out: { x: number; y: number }[] = [];
  const at = (i: number) => src[Math.max(0, Math.min(src.length - 1, i))];
  const last = closed ? src.length - 2 : src.length - 1;
  for (let i = 0; i < last; i++) {
    const [p0, p1, p2, p3] = [at(i - 1), at(i), at(i + 1), at(i + 2)];
    const n = Math.max(3, Math.round(Math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / 4));
    for (let k = 0; k < n; k++) {
      const t = k / n, t2 = t * t, t3 = t2 * t;
      const f = (a: number, b: number, c: number, d: number) => 0.5 * (2 * b + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (-a + 3 * b - 3 * c + d) * t3);
      out.push({ x: f(p0[0], p1[0], p2[0], p3[0]) + (r() - 0.5) * 1.4, y: f(p0[1], p1[1], p2[1], p3[1]) + (r() - 0.5) * 1.4 });
    }
  }
  const end = closed ? points[0] : points[points.length - 1];
  out.push({ x: end[0], y: end[1] });
  return { id: sid(), pts: out };
}

export const line = (a: P, b: P, seed = 3) => poly([a, b], false, seed, 1.6);
export function arrow(a: P, b: P, seed = 4): Stroke[] {
  const d = Math.hypot(b[0] - a[0], b[1] - a[1]), ux = (b[0] - a[0]) / d, uy = (b[1] - a[1]) / d;
  return [line(a, b, seed), poly([[b[0] - 16 * ux + 9 * uy, b[1] - 16 * uy - 9 * ux], b, [b[0] - 16 * ux - 9 * uy, b[1] - 16 * uy + 9 * ux]], false, seed + 1, 1)];
}

/** Oiseau en bâtons : corps, tête, ailes en V qui croisent le corps, pattes. */
export function bird(x = 0, y = 0): Stroke[] {
  const o = (pts: P[]) => pts.map(([a, b]) => [a + x, b + y] as P);
  return [
    curve(o([[130, 120], [165, 118], [200, 121]]), 11),
    curve(o([[168, 80], [178, 100], [172, 120], [160, 140], [150, 160]]), 12),
    curve(o([[180, 85], [186, 110], [180, 135], [182, 158]]), 13),
    curve(o([[128, 105], [140, 115], [150, 112], [142, 124], [128, 128]]), 14),
  ];
}

/** Petite boucle (une tête, un nœud) avec un trait qui s'enroule dedans. */
export function knot(x = 0, y = 0): Stroke[] {
  const o = (pts: P[]) => pts.map(([a, b]) => [a + x, b + y] as P);
  return [
    curve(o([[245, 98], [265, 102], [268, 125], [250, 140], [230, 130], [228, 110], [245, 98]]), 21),
    curve(o([[235, 112], [255, 108], [262, 118], [250, 128], [240, 122], [268, 112]]), 22),
  ];
}

/** Avion vu de profil : fuselage, deux ailes et une dérive qui le traversent, des hublots. */
export function plane(x = 0, y = 0): Stroke[] {
  const o = (pts: P[]) => pts.map(([a, b]) => [a + x, b + y] as P);
  return [
    curve(o([[330, 112], [420, 108], [520, 105], [585, 100], [600, 112], [560, 112], [440, 114], [335, 112]]), 31),
    curve(o([[340, 60], [370, 75], [395, 100], [410, 112], [395, 125], [350, 155], [330, 160], [360, 130], [380, 112], [360, 85], [340, 60]]), 32),
    curve(o([[405, 70], [430, 72], [455, 80], [470, 100]]), 33),
    curve(o([[405, 70], [420, 80], [440, 100]]), 34),
    poly(o([[420, 102], [422, 104]]), false, 35, 0.4),
    poly(o([[470, 100], [472, 102]]), false, 36, 0.4),
    poly(o([[490, 101], [492, 103]]), false, 37, 0.4),
    poly(o([[505, 100], [507, 102]]), false, 38, 0.4),
  ];
}

/** Grille de deux lignes et quatre colonnes, cadre un peu de travers. */
export function grid(x = 0, y = 0): Stroke[] {
  const o = (pts: P[]) => pts.map(([a, b]) => [a + x, b + y] as P);
  return [
    poly(o([[405, 197], [735, 215], [718, 330], [430, 310], [405, 197]]), false, 41, 1.6),
    line(o([[425, 262]])[0], o([[718, 268]])[0], 42),
    line(o([[502, 208]])[0], o([[506, 316]])[0], 43),
    line(o([[567, 212]])[0], o([[575, 320]])[0], 44),
    line(o([[648, 220]])[0], o([[650, 325]])[0], 45),
  ];
}

/** Deux formes libres fermées, reliées par un trait coudé. */
export function blobs(): Stroke[] {
  return [
    curve([[100, 258], [160, 262], [205, 264], [225, 315], [150, 325], [104, 326]], 51, true),
    curve([[230, 378], [320, 380], [398, 382], [394, 450], [355, 482], [302, 490], [298, 420], [270, 396]], 52, true),
    poly([[152, 326], [158, 415], [268, 418]], false, 53, 1.4),
  ];
}

/** Pyramide : un triangle et trois traits horizontaux d'un côté à l'autre. */
export function pyramid(x = 0, y = 0): Stroke[] {
  const o = (pts: P[]) => pts.map(([a, b]) => [a + x, b + y] as P);
  return [
    poly(o([[605, 562], [500, 772], [722, 796], [605, 562]]), false, 61, 1.6),
    line(o([[576, 640]])[0], o([[636, 641]])[0], 62),
    line(o([[553, 697]])[0], o([[662, 696]])[0], 63),
    line(o([[507, 746]])[0], o([[684, 744]])[0], 64),
  ];
}

/** Maison : un carré et un toit en triangle posé dessus. */
export function house(x = 0, y = 0): Stroke[] {
  const o = (pts: P[]) => pts.map(([a, b]) => [a + x, b + y] as P);
  return [
    poly(o([[0, 60], [120, 60], [120, 160], [0, 160], [0, 60]]), false, 71, 1.4),
    poly(o([[-8, 62], [60, 0], [128, 62]]), false, 72, 1.4),
    poly(o([[45, 160], [45, 110], [75, 110], [75, 160]]), false, 73, 1.2),
  ];
}

/** Bonhomme : tête ronde, corps, bras qui croisent le corps, jambes. */
export function person(x = 0, y = 0): Stroke[] {
  const o = (pts: P[]) => pts.map(([a, b]) => [a + x, b + y] as P);
  return [
    curve(o([[30, 0], [50, 8], [52, 28], [30, 40], [10, 28], [12, 8], [30, 0]]), 81),
    line(o([[31, 40]])[0], o([[30, 110]])[0], 82),
    line(o([[0, 65]])[0], o([[62, 62]])[0], 83),
    poly(o([[30, 110], [8, 160]]), false, 84, 1.2),
    poly(o([[30, 110], [55, 160]]), false, 85, 1.2),
  ];
}
