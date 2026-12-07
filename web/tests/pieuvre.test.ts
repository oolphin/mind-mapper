// Tests du déplacement en grappe (effet « pieuvre »). Lancés par la CI : npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { followersOf, Octopus, springStep, stiffness, tentaclePath, type Vec, waves } from "../src/octopus.ts";

test("les sous-tâches suivent, niveau par niveau", () => {
  const parents = new Map<string, string | null>([
    ["phase", null], ["a", "phase"], ["a1", "a"], ["a11", "a1"], ["b", "phase"], ["autre", null],
  ]);
  assert.deepEqual([...followersOf(["a"], parents)].sort(), [["a1", 1], ["a11", 2]]);
  assert.deepEqual(followersOf(["phase"], parents).get("a11"), 3);
  // Sélection de « a » et de sa sous-tâche « a1 » : seule « a11 » suit, sous « a1 »
  assert.deepEqual([...followersOf(["a", "a1"], parents)], [["a11", 1]]);
  assert.equal(followersOf(["autre"], parents).size, 0);
});

test("une boucle dans les données ne bloque pas le calcul", () => {
  const parents = new Map<string, string | null>([["x", "y"], ["y", "x"], ["r", null]]);
  assert.equal(followersOf(["r"], parents).size, 0);
});

test("le ressort rejoint sa cible, avec un petit rebond, plus mou en profondeur", () => {
  assert.ok(stiffness(3) < stiffness(1));
  const pos = { x: 0, y: 0 }, vel = { x: 0, y: 0 }, target = { x: 100, y: 0 };
  let max = 0;
  for (let i = 0; i < 120; i++) { springStep(pos, vel, target, 1, 1 / 60); max = Math.max(max, pos.x); }
  assert.ok(max > 100, "rebond élastique attendu");
  assert.ok(max < 130, "rebond léger, pas de va-et-vient exagéré");
  assert.ok(Math.abs(pos.x - 100) < 0.5);
});

test("une image trop longue (onglet en arrière-plan) ne fait pas exploser le ressort", () => {
  const pos = { x: 0, y: 0 }, vel = { x: 0, y: 0 };
  springStep(pos, vel, { x: 50, y: 50 }, 1, 5);
  assert.ok(Number.isFinite(pos.x) && Math.abs(pos.x) < 200);
});

test("la grappe se stabilise exactement à sa place, puis s'arrête", () => {
  let last = new Map<string, Vec>();
  let ended = 0;
  const o = new Octopus((p) => { last = p; }, () => { ended++; });
  o.start([{ id: "a1", depth: 1, start: { x: 300, y: 0 } }, { id: "a11", depth: 2, start: { x: 600, y: 0 } }], true);
  o.drag({ x: 40, y: 80 });
  o.frame(1 / 60);
  // Retard : au début, les sous-tâches ne sont pas encore arrivées, et les liens ondulent
  assert.ok(last.get("a1")!.y < 80);
  assert.ok((waves.get("a11")?.amp ?? 0) > 0);
  const final = o.release();
  assert.deepEqual(final.get("a11"), { x: 640, y: 80 });
  for (let i = 0; i < 600 && !o.frame(1 / 60); i++);
  assert.ok(Math.abs(last.get("a1")!.x - 340) < 0.5);
  o.stop();
  assert.equal(waves.size, 0);
  assert.equal(o.running, false);
});

test("sans animation, les sous-tâches suivent à l'identique et rien n'ondule", () => {
  let last = new Map<string, Vec>();
  let ended = 0;
  const o = new Octopus((p) => { last = p; }, () => { ended++; });
  o.start([{ id: "a1", depth: 1, start: { x: 10, y: 10 } }], false);
  o.drag({ x: 5, y: -5 });
  assert.deepEqual(last.get("a1"), { x: 15, y: 5 });
  assert.equal(waves.size, 0);
  o.release();
  assert.equal(ended, 1);
  assert.equal(o.running, false);
});

test("le lien ondule pendant le mouvement et redevient un escalier au repos", () => {
  const calm = tentaclePath(0, 0, 200, 100, { amp: 0, phase: 0 });
  assert.match(calm, /^M0,0 /);
  assert.match(calm, /L200,100$/);
  const coords = (d: string) => [...d.matchAll(/(-?[\d.]+),(-?[\d.]+)/g)].map((m) => [Number(m[1]), Number(m[2])]);
  // Au repos, le tracé colle à l'arbre de la carte (y=0, tronc en x=28, y=100), aux coins arrondis près
  const gap = (x: number, y: number) => Math.min(Math.abs(y), Math.abs(y - 100), Math.abs(x - 28));
  for (const [x, y] of coords(calm)) assert.ok(gap(x, y) < 6, `${x},${y}`);
  const wavy = tentaclePath(0, 0, 200, 100, { amp: 20, phase: 1 });
  assert.notEqual(wavy, calm);
  assert.match(wavy, /^M0,0 .* L200,100$/);
  assert.doesNotMatch(wavy, /NaN/);
  assert.doesNotMatch(tentaclePath(5, 5, 5, 5, { amp: 10, phase: 0 }), /NaN/);
});
