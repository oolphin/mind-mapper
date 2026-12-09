// Reconnaisseur $P (nuage de points), d'après Vatavu, Anthony et Wobbrock, « Gestures as
// Point Clouds: A $P Recognizer for User Interface Prototypes » (ICMI 2012).
//
// Le caractère est ré-échantillonné en N points, mis à l'échelle sans le déformer puis centré.
// La distance à un modèle est celle du meilleur appariement glouton des deux nuages : l'ordre
// et le sens des traits ne comptent pas, ce qui convient bien à l'écriture à la main (on ne
// fait pas tous un « E » dans le même ordre).
import { type Pt, dist } from "./geometry.ts";

export const N = 32;

interface CPt { x: number; y: number; s: number }
export type Cloud = CPt[];

/** Ré-échantillonne l'ensemble des traits en n points, sans relier deux traits entre eux. */
function resampleStrokes(strokes: readonly (readonly Pt[])[], n: number): CPt[] {
  const pts: CPt[] = [];
  strokes.forEach((s, i) => { for (const p of s) pts.push({ x: p.x, y: p.y, s: i }); });
  if (!pts.length) return [];
  let total = 0;
  for (let i = 1; i < pts.length; i++) if (pts[i].s === pts[i - 1].s) total += dist(pts[i - 1], pts[i]);
  // Que des points isolés (un point posé) : on les répète.
  if (total === 0) return Array.from({ length: n }, (_, i) => ({ ...pts[i % pts.length] }));
  const I = total / (n - 1);
  const out: CPt[] = [{ ...pts[0] }];
  let D = 0;
  const src = pts.map((p) => ({ ...p }));
  for (let i = 1; i < src.length; i++) {
    if (src[i].s !== src[i - 1].s) continue;
    const d = dist(src[i - 1], src[i]);
    if (D + d >= I && d > 0) {
      const k = (I - D) / d;
      const q = { x: src[i - 1].x + k * (src[i].x - src[i - 1].x), y: src[i - 1].y + k * (src[i].y - src[i - 1].y), s: src[i].s };
      out.push(q);
      src.splice(i, 0, q);
      D = 0;
    } else D += d;
  }
  while (out.length < n) out.push({ ...src[src.length - 1] });
  return out.slice(0, n);
}

function normalize(pts: CPt[]): CPt[] {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const p of pts) { x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x); y1 = Math.max(y1, p.y); }
  const size = Math.max(x1 - x0, y1 - y0) || 1;
  const scaled = pts.map((p) => ({ x: (p.x - x0) / size, y: (p.y - y0) / size, s: p.s }));
  let cx = 0, cy = 0;
  for (const p of scaled) { cx += p.x; cy += p.y; }
  cx /= scaled.length; cy /= scaled.length;
  return scaled.map((p) => ({ x: p.x - cx, y: p.y - cy, s: p.s }));
}

export function cloud(strokes: readonly (readonly Pt[])[]): Cloud {
  return normalize(resampleStrokes(strokes, N));
}

function cloudDistance(a: Cloud, b: Cloud, start: number, best: number): number {
  const n = a.length;
  const matched = new Uint8Array(n);
  let sum = 0, i = start;
  do {
    let min = Infinity, index = -1;
    for (let j = 0; j < n; j++) {
      if (matched[j]) continue;
      const dx = a[i].x - b[j].x, dy = a[i].y - b[j].y;
      const d = dx * dx + dy * dy;
      if (d < min) { min = d; index = j; }
    }
    matched[index] = 1;
    const weight = 1 - ((i - start + n) % n) / n;
    sum += weight * Math.sqrt(min);
    if (sum >= best) return sum;
    i = (i + 1) % n;
  } while (i !== start);
  return sum;
}

/** Distance entre deux nuages (plus petit = plus ressemblant). */
export function greedyMatch(a: Cloud, b: Cloud, best = Infinity): number {
  const n = a.length;
  const step = Math.max(1, Math.floor(Math.pow(n, 0.5)));
  let min = best;
  for (let i = 0; i < n; i += step) {
    min = Math.min(min, cloudDistance(a, b, i, min), cloudDistance(b, a, i, min));
  }
  return min;
}
