// Tests du tracé des liens de la carte. Lancés par la CI : npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { curve, facingSides, treeFits, treePath, trunkX } from "../src/edgeRoute.ts";

/** Segments horizontaux et verticaux d'un tracé en arbre (les coins arrondis sont ignorés). */
function segments(d: string) {
  const pts = [...d.matchAll(/([MLQ])(-?[\d.]+),(-?[\d.]+)(?: (-?[\d.]+),(-?[\d.]+))?/g)]
    .map((m) => (m[1] === "Q" ? [Number(m[4]), Number(m[5])] : [Number(m[2]), Number(m[3])]));
  return pts.slice(1).map((p, i) => [pts[i], p]);
}

test("les sous-tâches d'un même parent partagent le même tronc", () => {
  const sx = 220, sy = 100;
  const kids = [[400, -200], [520, 40], [330, 300], [460, 380]];
  const trunks = new Set<number>();
  for (const [tx, ty] of kids) {
    const d = treePath(sx, sy, tx, ty)!;
    assert.match(d, new RegExp(`^M${sx},${sy} `));
    assert.match(d, new RegExp(`L${tx},${ty}$`));
    for (const [[x1], [x2]] of segments(d)) if (x1 === x2) trunks.add(x1);
  }
  // Un seul tronc vertical pour tout le monde, juste à droite du parent
  assert.deepEqual([...trunks], [trunkX(sx)]);
});

test("deux branches d'un même parent ne se croisent pas", () => {
  const sx = 0, sy = 0;
  const a = segments(treePath(sx, sy, 300, -150)!), b = segments(treePath(sx, sy, 120, 200)!);
  const horiz = (s: number[][][]) => s.filter(([[, y1], [, y2]]) => y1 === y2 && y1 !== 0).map(([[x1, y], [x2]]) => ({ y, x1, x2 }));
  // Les branches horizontales sont à la hauteur de leur sous-tâche, jamais à la même
  const ya = horiz(a).map((h) => h.y), yb = horiz(b).map((h) => h.y);
  assert.ok(ya.every((y) => !yb.includes(y)));
});

test("même hauteur : trait droit ; sous-tâche à gauche du tronc : pas d'arbre", () => {
  assert.equal(treePath(0, 50, 200, 50), "M0,50 L200,50");
  assert.equal(treeFits(100, 120), false);
  assert.equal(treePath(100, 0, 90, 300), null);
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
