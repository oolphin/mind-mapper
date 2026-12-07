// Tests de la disposition automatique de la carte. Lancés par la CI : npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { autoLayout, COL, GAP_X, GAP_Y, placeAll } from "../src/layout.ts";

const node = (id: string, parent_id: string | null, position: number, x: number | null = null, y: number | null = null) =>
  ({ id, parent_id, position, x, y });

const tree = [
  node("p", null, 0), node("a", "p", 0), node("b", "p", 1), node("b1", "b", 0), node("b2", "b", 1), node("c", "p", 2),
  node("q", null, 1), node("q1", "q", 0),
];

test("une colonne par niveau, les sous-tâches dans l'ordre de la carte", () => {
  const pos = autoLayout(tree, () => 60);
  assert.equal(pos.get("p")!.x, 0);
  assert.equal(pos.get("a")!.x, COL + GAP_X);
  assert.equal(pos.get("b1")!.x, 2 * (COL + GAP_X));
  const ys = ["a", "b1", "b2", "c"].map((id) => pos.get(id)!.y);
  assert.deepEqual([...ys].sort((m, n) => m - n), ys);
});

test("le parent est centré sur ses sous-tâches et les grappes ne se chevauchent pas", () => {
  const pos = autoLayout(tree, () => 60);
  const mid = (id: string) => pos.get(id)!.y + 30;
  assert.equal(mid("b"), (mid("b1") + mid("b2")) / 2);
  // La grappe q commence sous la dernière tuile de p
  assert.ok(pos.get("q1")!.y >= pos.get("c")!.y + 60 + GAP_Y);
});

test("les tuiles hautes (agrandies) repoussent leurs voisines", () => {
  const tall = new Set(["a"]);
  const pos = autoLayout(tree, (n) => (tall.has(n.id) ? 240 : 60));
  assert.ok(pos.get("b1")!.y >= pos.get("a")!.y + 240 + GAP_Y);
});

test("un parent plus haut que ses sous-tâches ne déborde pas sur la grappe d'avant", () => {
  const pos = autoLayout(tree, (n) => (n.id === "q" ? 400 : 60));
  const pBottom = Math.max(...["p", "a", "b", "b1", "b2", "c"].map((id) => pos.get(id)!.y + 60));
  assert.ok(pos.get("q")!.y >= pBottom);
});

test("une colonne s'élargit pour une tuile agrandie", () => {
  const pos = autoLayout(tree, () => 60, (n) => (n.id === "b" ? 300 : COL));
  assert.equal(pos.get("b1")!.x, COL + GAP_X + 300 + GAP_X);
});

test("une tuile placée à la main garde sa place, ses sous-tâches la suivent", () => {
  const moved = tree.map((n) => (n.id === "b" ? { ...n, x: 1000, y: 1000 } : n));
  const auto = autoLayout(tree, () => 60), pos = placeAll(moved, () => 60);
  assert.deepEqual(pos.get("b"), { x: 1000, y: 1000 });
  assert.equal(pos.get("b1")!.x - 1000, auto.get("b1")!.x - auto.get("b")!.x);
  assert.equal(pos.get("b1")!.y - 1000, auto.get("b1")!.y - auto.get("b")!.y);
});

test("une boucle dans les données ne bloque pas la disposition", () => {
  const loop = [node("x", "y", 0), node("y", "x", 0), node("r", null, 0)];
  assert.equal(placeAll(loop, () => 60).size, 3);
});
