import assert from "node:assert/strict";
import { test } from "node:test";
import { analyze, scratchTargets, splitText } from "../src/ink/analyze.ts";
import { classify } from "../src/ink/shapes.ts";
import { readText } from "../src/ink/handwriting.ts";
import { lexicon } from "../src/ink/lexicon.ts";
import { ellipse, poly, write } from "./inkSynth.ts";

const rect = (x: number, y: number, w: number, h: number, seed = 3) => poly([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], true, seed);
const line = (x1: number, y1: number, x2: number, y2: number) => poly([[x1, y1], [x2, y2]]);
/** Flèche d'un seul trait : la tige, puis les deux branches de la pointe. */
const arrow = (x1: number, y1: number, x2: number, y2: number) => {
  const d = Math.hypot(x2 - x1, y2 - y1), ux = (x2 - x1) / d, uy = (y2 - y1) / d;
  const b1: [number, number] = [x2 - 14 * ux + 8 * uy, y2 - 14 * uy - 8 * ux];
  const b2: [number, number] = [x2 - 14 * ux - 8 * uy, y2 - 14 * uy + 8 * ux];
  return poly([[x1, y1], [x2, y2], b1, [x2, y2], b2]);
};

test("formes d'un seul trait", () => {
  assert.equal(classify(rect(0, 0, 200, 80).pts).kind, "rect");
  assert.equal(classify(ellipse(100, 100, 90, 50).pts).kind, "ellipse");
  assert.equal(classify(poly([[100, 0], [200, 60], [100, 120], [0, 60]], true).pts).kind, "diamond");
  assert.equal(classify(poly([[0, 100], [60, 0], [120, 100]], true).pts).kind, "triangle");
  assert.equal(classify(line(0, 0, 200, 10).pts).kind, "line");
  const a = classify(arrow(0, 0, 200, 0).pts);
  assert.equal(a.kind, "line");
  assert.equal(a.kind === "line" && a.head, "b");
});

test("écriture simulée relue avec le vocabulaire", () => {
  const lex = lexicon(["Bascule"]);
  for (const [i, s] of ["Migration serveur", "Sauvegarde", "VLAN 20", "10.0.0.1", "Tester le DNS"].entries()) {
    assert.equal(readText(write(s, { seed: 40 + i }), { lexicon: lex }).map((l) => l.text).join(" "), s);
  }
});

test("rectangle avec du texte : une tâche", () => {
  const a = analyze({ strokes: [rect(-20, -20, 320, 80), ...write("Sauvegarde", { seed: 2 })], zoom: 1 });
  assert.equal(a.items.length, 1);
  assert.equal(a.items[0].kind, "tache");
  assert.equal(a.items[0].title, "Sauvegarde");
});

test("deux cadres reliés par une flèche : une dépendance", () => {
  const a = analyze({
    strokes: [rect(0, 0, 300, 70), ...write("Sauvegarde", { seed: 3, x: 20, y: 20 }),
      rect(480, 0, 220, 70, 9), ...write("Bascule", { seed: 4, x: 510, y: 20 }), arrow(305, 35, 475, 35)],
    zoom: 1,
  });
  assert.equal(a.items.length, 2);
  assert.equal(a.links.length, 1);
  const [l] = a.links;
  const from = a.items.find((i) => i.id === l.from)!, to = a.items.find((i) => i.id === l.to)!;
  assert.deepEqual([from.title, to.title, l.kind], ["Sauvegarde", "Bascule", "dep"]);
});

test("bulle centrale et branches : une arborescence", () => {
  const a = analyze({
    strokes: [
      ellipse(400, 300, 120, 60), ...write("Migration", { seed: 5, x: 340, y: 285 }),
      rect(0, 0, 200, 70, 4), ...write("Serveurs", { seed: 6, x: 20, y: 20 }),
      rect(600, 0, 200, 70, 5), ...write("Postes", { seed: 7, x: 620, y: 20 }),
      rect(300, 520, 200, 70, 6), ...write("Wifi", { seed: 8, x: 330, y: 540 }),
      line(300, 260, 200, 60), line(500, 260, 600, 60), line(400, 360, 400, 520),
    ],
    zoom: 1,
  });
  const root = a.items.find((i) => i.title === "Migration")!;
  assert.equal(root.kind, "phase");
  for (const t of ["Serveurs", "Postes", "Wifi"]) {
    const it = a.items.find((i) => i.title === t)!;
    assert.equal(it.parent, root.id, t);
  }
});

test("grille : un tableau avec ses cases", () => {
  const strokes = [
    rect(0, 0, 300, 120, 2), line(0, 40, 300, 40), line(0, 80, 300, 80), line(150, 0, 150, 120),
    ...write("Nom", { seed: 1, x: 10, y: 8, size: 22 }), ...write("IP", { seed: 2, x: 160, y: 8, size: 22 }),
    ...write("DNS", { seed: 3, x: 10, y: 48, size: 22 }), ...write("10.0.0.2", { seed: 4, x: 160, y: 48, size: 22 }),
  ];
  const a = analyze({ strokes, zoom: 1 });
  const t = a.items.find((i) => i.kind === "tableau")!;
  assert.ok(t, JSON.stringify(a.items.map((i) => i.kind)));
  assert.equal(t.table!.rows.length, 3);
  assert.deepEqual(t.table!.rows[0], ["Nom", "IP"]);
  assert.deepEqual(t.table!.rows[1], ["DNS", "10.0.0.2"]);
  assert.equal(t.table!.header, true);
});

test("losange : un jalon ; texte seul : une tâche", () => {
  const a = analyze({
    strokes: [poly([[100, 0], [220, 70], [100, 140], [-20, 70]], true), ...write("Go", { seed: 9, x: 80, y: 55 }),
      ...write("Tester le DNS", { seed: 10, x: 400, y: 50 })],
    zoom: 1,
  });
  assert.equal(a.items.find((i) => i.shape === "diamond")!.kind, "jalon");
  assert.equal(a.items.find((i) => i.shape === "text")!.title, "Tester le DNS");
});

test("trait vers une tuile existante : rattachement à la tuile", () => {
  const a = analyze({
    strokes: [rect(400, 0, 220, 70), ...write("Bascule", { seed: 4, x: 430, y: 20 }), line(395, 35, 250, 35)],
    zoom: 1,
    tiles: [{ id: "abc", box: { x: 0, y: 0, w: 240, h: 62 }, title: "Phase 1" }],
  });
  assert.equal(a.items[0].parent, "tile:abc");
});

test("quatre traits fermés : un rectangle, pas un tableau", () => {
  const a = analyze({ strokes: [line(0, 0, 300, 0), line(300, 0, 300, 90), line(300, 90, 0, 90), line(0, 90, 0, 0),
    ...write("Recette", { seed: 3, x: 20, y: 30 })], zoom: 1 });
  assert.equal(a.items.length, 1);
  assert.equal(a.items[0].shape, "rect");
  assert.equal(a.items[0].title, "Recette");
});

test("rature : les traits recouverts sont effacés", () => {
  const word = write("Wifi", { seed: 1 });
  const zig = poly([[0, 10], [80, 12], [2, 18], [82, 20], [3, 26], [83, 28], [4, 32]]);
  const gone = scratchTargets(zig, word);
  assert.ok(gone.length >= word.length - 1);
});

test("liste à puces : titre et check-list", () => {
  assert.deepEqual(splitText(["Préparation", "- sauvegarde", "- inventaire"]), { title: "Préparation", checklist: ["sauvegarde", "inventaire"] });
  assert.deepEqual(splitText(["Migration serveur"]), { title: "Migration serveur", checklist: [] });
});
