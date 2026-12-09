// Croquis tracés à la souris : ce qui n'est ni un cadre, ni un tableau, ni de l'écriture reste
// un dessin, sans texte inventé.
import assert from "node:assert/strict";
import { test } from "node:test";
import { analyze } from "../src/ink/analyze.ts";
import { draftFrom, toSketchInput } from "../src/ink/proposal.ts";
import { arrow, bird, blobs, grid, house, knot, person, plane, pyramid } from "./inkCroquis.ts";
import { write } from "./inkSynth.ts";

const kinds = (s: Parameters<typeof analyze>[0]["strokes"]) => analyze({ strokes: s, zoom: 1 }).items.map((i) => i.kind).sort();
const noJunk = (s: Parameters<typeof analyze>[0]["strokes"]) => {
  for (const i of analyze({ strokes: s, zoom: 1 }).items) assert.equal(i.title, "", `texte inventé : ${i.title}`);
};

test("oiseau, avion, bonhomme, maison, nœud : gardés comme dessins", () => {
  for (const [name, s] of [["oiseau", bird()], ["avion", plane()], ["bonhomme", person(100, 100)], ["maison", house(100, 100)], ["nœud", knot()]] as const) {
    const k = kinds(s);
    assert.ok(k.length >= 1 && k.every((x) => x === "dessin"), `${name} : ${k.join(", ")}`);
    noJunk(s);
  }
});

test("pyramide : reconnue avec ses étages", () => {
  const a = analyze({ strokes: pyramid(), zoom: 1 });
  assert.equal(a.items.length, 1);
  assert.equal(a.items[0].figure, "pyramide");
  assert.equal(a.items[0].levels, 4);
});

test("grille de travers : un tableau ; grille irrégulière : pas un tableau", () => {
  assert.deepEqual(kinds(grid()), ["tableau"]);
  // Traits qui ne vont pas d'un bord à l'autre : ce n'est pas une grille.
  const g = grid();
  g[1].pts = g[1].pts.slice(0, Math.floor(g[1].pts.length / 3));
  assert.ok(!kinds(g).includes("tableau"));
});

test("la capture complète : pas de texte inventé, les formes restent reliées", () => {
  const s = [...bird(), ...knot(), ...plane(), ...grid(), ...blobs(), ...arrow([210, 285], [400, 280]), ...arrow([570, 265], [603, 552], 7), ...pyramid()];
  const a = analyze({ strokes: s, zoom: 1 });
  noJunk(s);
  assert.equal(a.items.filter((i) => i.kind === "dessin").length, 4);
  assert.equal(a.items.filter((i) => i.kind === "tableau").length, 1);
  assert.ok(a.links.some((l) => l.kind === "dep"), "la flèche vers la grille reste une dépendance");
  // Appliquer : les croquis deviennent des annotations, rien n'est perdu.
  const d = draftFrom(a);
  const out = toSketchInput(d, { strokes: s, leftover: a.leftover, labels: { table: "Tableau", untitled: "Sans titre", column: (n) => `Colonne ${n}` } });
  const kept = out.annotations.filter((x) => x.kind === "ink").flatMap((x) => x.strokes ?? []).length;
  const inNodes = a.items.filter((i) => i.kind !== "dessin").flatMap((i) => i.strokes).length + a.links.filter((l) => l.kind !== "none").flatMap((l) => l.strokes).length;
  assert.equal(kept + inNodes, s.length);
});

test("un vrai mot à côté d'un croquis reste lu", () => {
  const a = analyze({ strokes: [...bird(), ...write("Sauvegarde", { seed: 5, x: 300, y: 300, size: 26 })], zoom: 1 });
  assert.ok(a.items.some((i) => i.title === "Sauvegarde"));
  assert.ok(a.items.some((i) => i.kind === "dessin"));
});
