// Tests du tracé des liens de la carte. Lancés par la CI : npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { BEND_MAX, curve, facingSides, fanPath, fanPoints, sharedBend } from "../src/edgeRoute.ts";

/** Hauteur d'un lien en éventail à l'abscisse x (par les points échantillonnés). */
function yAt(pts: { x: number; y: number }[], x: number): number {
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1], b = pts[i];
    if (x >= a.x && x <= b.x) return b.x === a.x ? b.y : a.y + ((x - a.x) / (b.x - a.x)) * (b.y - a.y);
  }
  return pts[pts.length - 1].y;
}

test("pli commun : la sous-tâche la plus proche, borné, sans celles de gauche", () => {
  assert.equal(sharedBend(200, [500, 320, 900]), 120);
  assert.equal(sharedBend(0, [2000]), BEND_MAX);
  assert.equal(sharedBend(200, [100, 430]), 230);
  assert.equal(sharedBend(200, [150, 210]), null);
});

test("éventail : courbe lisse sans angle droit, puis trait jusqu'à la tuile", () => {
  const d = fanPath(0, 0, 400, 150, 120)!;
  assert.match(d, /^M0,0 C60,0 60,150 120,150 L400,150$/);
  assert.equal(fanPath(0, 50, 300, 50, 120), "M0,50 L300,50");
  assert.equal(fanPath(200, 0, 150, 300, 120), null);
});

test("les liens d'un même parent ne se croisent jamais", () => {
  const sx = 0, sy = 0;
  const kids = [[160, -300], [520, -120], [260, -20], [900, 40], [300, 220], [180, 400]];
  const bend = sharedBend(sx, kids.map(([x]) => x))!;
  const lines = kids.map(([tx, ty]) => ({ ty, tx, pts: fanPoints(sx, sy, tx, ty, bend, 64) }));
  for (let x = 1; x < 900; x += 3) {
    // À une même abscisse, les liens encore présents restent dans l'ordre de leurs sous-tâches
    const here = lines.filter((l) => x <= l.tx).sort((a, b) => a.ty - b.ty).map((l) => yAt(l.pts, x));
    here.forEach((y, i) => assert.ok(i === 0 || y >= here[i - 1] - 1e-6, `x=${x}`));
  }
});

test("dépendance : les côtés qui se font face", () => {
  const a = { x: 0, y: 0, w: 200, h: 60 };
  assert.deepEqual(facingSides(a, { x: 400, y: 20, w: 200, h: 60 }).from.side, "right");
  assert.deepEqual(facingSides(a, { x: -500, y: 20, w: 200, h: 60 }).to.side, "right");
  // Même colonne : on contourne par la droite au lieu de traverser les tuiles du milieu
  const column = facingSides(a, { x: 30, y: 300, w: 200, h: 60 });
  assert.equal(column.from.side, "right");
  assert.equal(column.to.side, "right");
  const below = facingSides(a, { x: 260, y: 300, w: 200, h: 60 });
  assert.equal(below.from.side, "bottom");
  assert.equal(below.to.side, "top");
  assert.equal(below.to.y, 300);
  const up = facingSides({ x: 240, y: 220, w: 200, h: 60 }, a);
  assert.equal(up.from.side, "top");
  const c = curve(below.from, below.to);
  assert.match(c.path, /^M100,60 C/);
  assert.match(curve(column.from, column.to).path, /^M200,30 C/);
  assert.ok(c.mid.y > 60 && c.mid.y < 300);
});
