import assert from "node:assert/strict";
import { test } from "node:test";
import { isColor, normalizeColor, PALETTE, paletteName, tints, usedColors } from "../src/colors.ts";

test("seules les couleurs #rrggbb passent", () => {
  assert.ok(isColor("#1a63c4"));
  for (const bad of ["red", "#12345", "url(x)", "var(--accent)", "#1a63c4;color:red", null, 12]) assert.ok(!isColor(bad), String(bad));
  assert.equal(normalizeColor(" #1A63C4 "), "#1a63c4");
  assert.equal(normalizeColor("#abc"), "#aabbcc");
  assert.equal(normalizeColor("bleu"), null);
  assert.equal(paletteName("#2563EB"), "Bleu");
  assert.equal(paletteName("#123456"), null);
  assert.equal(new Set(PALETTE.map((p) => p.hex)).size, PALETTE.length);
});

test("une sous-tâche sans couleur prend celle du parent le plus proche", () => {
  const nodes = [
    { id: "p", parent_id: null, color: "#2563eb" },
    { id: "t", parent_id: "p", color: null },
    { id: "s", parent_id: "t" },
    { id: "r", parent_id: "p", color: "#DC2626" },
    { id: "rs", parent_id: "r" },
    { id: "seule", parent_id: null },
  ];
  const m = tints(nodes);
  assert.deepEqual(m.get("p"), { color: "#2563eb", own: true, from: "p" });
  assert.deepEqual(m.get("t"), { color: "#2563eb", own: false, from: "p" });
  assert.deepEqual(m.get("s"), { color: "#2563eb", own: false, from: "p" });
  assert.deepEqual(m.get("r"), { color: "#dc2626", own: true, from: "r" });
  assert.deepEqual(m.get("rs"), { color: "#dc2626", own: false, from: "r" });
  assert.equal(m.get("seule"), null);
  // Ordre quelconque : l'enfant avant le parent donne le même résultat
  const back = tints([...nodes].reverse());
  for (const n of nodes) assert.deepEqual(back.get(n.id), m.get(n.id), n.id);
});

test("une boucle dans les données ne bloque pas", () => {
  const m = tints([{ id: "a", parent_id: "b" }, { id: "b", parent_id: "a" }]);
  assert.equal(m.get("a"), null);
  assert.equal(m.get("b"), null);
});

test("couleurs libres déjà utilisées, les plus fréquentes d'abord", () => {
  const nodes = [
    { id: "1", parent_id: null, color: "#123456" }, { id: "2", parent_id: null, color: "#abcdef" },
    { id: "3", parent_id: null, color: "#ABCDEF" }, { id: "4", parent_id: null, color: "#2563eb" },
  ];
  assert.deepEqual(usedColors(nodes), ["#abcdef", "#123456"]);
});
