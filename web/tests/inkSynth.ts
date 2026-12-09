// Écriture « à la main » simulée pour les tests : les modèles de caractères sont déformés au
// hasard (inclinaison, étirement, tremblement, traits décalés) avec un tirage reproductible.
import type { Pt, Stroke } from "../src/ink/geometry.ts";
import { GLYPHS } from "../src/ink/glyphs.ts";

export function rng(seed: number) {
  let s = seed >>> 0 || 1;
  return () => {
    s ^= s << 13; s >>>= 0; s ^= s >> 17; s ^= s << 5; s >>>= 0;
    return s / 4294967296;
  };
}

export interface SynthOptions { seed?: number; x?: number; y?: number; size?: number; wobble?: number }

let counter = 0;
export const sid = () => `s${++counter}`;

/** Trace un texte d'une ligne ; size = hauteur des majuscules en pixels. */
export function write(text: string, o: SynthOptions = {}): Stroke[] {
  const r = rng(o.seed ?? 7);
  const g = () => (r() + r() + r() - 1.5) / 1.5;
  const size = o.size ?? 30, wob = o.wobble ?? 1;
  let x = o.x ?? 0;
  const y0 = o.y ?? 0;
  const out: Stroke[] = [];
  for (const ch of text) {
    if (ch === " ") { x += size * (0.55 + 0.15 * r()); continue; }
    if (ch === "." || ch === "-" || ch === ":") {
      const dots: [number, number][][] = ch === "." ? [[[0.05, 0.95], [0.07, 0.98]]] : ch === ":" ? [[[0.05, 0.5], [0.07, 0.53]], [[0.05, 0.95], [0.07, 0.98]]]
        : [[[0, 0.62], [0.35, 0.6]]];
      for (const d of dots) out.push({ id: sid(), pts: d.map(([px, py]) => ({ x: x + px * size + g(), y: y0 + py * size + g() })) });
      x += (ch === "-" ? 0.6 : 0.3) * size;
      continue;
    }
    const variants = GLYPHS.filter((gl) => gl.ch === ch);
    if (!variants.length) throw new Error(`pas de modèle pour ${ch}`);
    const gl = variants[Math.floor(r() * variants.length)];
    const sx = 1 + 0.12 * g() * wob, sy = 1 + 0.08 * g() * wob, shear = 0.14 * g() * wob, rot = (4 * g() * wob * Math.PI) / 180;
    let minX = Infinity, maxX = -Infinity;
    for (const st of gl.strokes) for (const p of st) { minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x); }
    const map = (p: Pt, off: Pt): Pt => {
      const px = (p.x - minX) * sx + shear * (1 - p.y), py = p.y * sy;
      const rx = px * Math.cos(rot) - py * Math.sin(rot), ry = px * Math.sin(rot) + py * Math.cos(rot);
      return { x: x + (rx + off.x) * size, y: y0 + (ry + off.y) * size };
    };
    for (const st of gl.strokes) {
      const off = { x: 0.03 * g() * wob, y: 0.03 * g() * wob };
      const pts: Pt[] = [];
      for (let i = 0; i < st.length; i++) {
        const a = st[i], b = st[i + 1] ?? st[i];
        // Points intermédiaires, comme un vrai capteur.
        const steps = Math.max(1, Math.round(Math.hypot(b.x - a.x, b.y - a.y) * 12));
        for (let k = 0; k < (i + 1 < st.length ? steps : 1); k++) {
          const q = { x: a.x + ((b.x - a.x) * k) / steps, y: a.y + ((b.y - a.y) * k) / steps };
          const m = map(q, off);
          pts.push({ x: m.x + 0.012 * size * g() * wob, y: m.y + 0.012 * size * g() * wob });
        }
      }
      out.push({ id: sid(), pts });
    }
    x += ((maxX - minX) * sx + 0.22 + 0.08 * r()) * size;
  }
  return out;
}

/** Polyligne échantillonnée (formes et traits). */
export function poly(points: [number, number][], closed = false, seed = 3, jitter = 1.2): Stroke {
  const r = rng(seed);
  const src = closed ? [...points, points[0]] : points;
  const pts: Pt[] = [];
  for (let i = 0; i + 1 < src.length; i++) {
    const [ax, ay] = src[i], [bx, by] = src[i + 1];
    const n = Math.max(2, Math.round(Math.hypot(bx - ax, by - ay) / 4));
    for (let k = 0; k < n; k++) pts.push({ x: ax + ((bx - ax) * k) / n + (r() - 0.5) * jitter, y: ay + ((by - ay) * k) / n + (r() - 0.5) * jitter });
  }
  const [lx, ly] = src[src.length - 1];
  pts.push({ x: lx, y: ly });
  return { id: sid(), pts };
}

export function ellipse(cx: number, cy: number, rx: number, ry: number, seed = 5): Stroke {
  const r = rng(seed);
  const pts: Pt[] = [];
  for (let i = 0; i <= 60; i++) {
    const a = (i / 60) * Math.PI * 2.05 - Math.PI / 2;
    pts.push({ x: cx + rx * Math.cos(a) + (r() - 0.5) * 2, y: cy + ry * Math.sin(a) + (r() - 0.5) * 2 });
  }
  return { id: sid(), pts };
}
