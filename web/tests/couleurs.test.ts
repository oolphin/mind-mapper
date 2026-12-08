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

import { formatColor, hslToRgb, offeredColors, parseColor, rgbToHsl, TASK_PALETTES } from "../src/colors.ts";

test("saisie libre : hex, RGB, HSL, noms", () => {
  assert.equal(parseColor("#FFD800"), "#ffd800");
  assert.equal(parseColor("ffd800"), "#ffd800");
  assert.equal(parseColor("#fd0"), "#ffdd00");
  assert.equal(parseColor("#ffd80080"), "#ffd800");
  assert.equal(parseColor("rgb(255, 216, 0)"), "#ffd800");
  assert.equal(parseColor("rgba(255 216 0 / 50%)"), "#ffd800");
  assert.equal(parseColor("255,216,0"), "#ffd800");
  assert.equal(parseColor("255 216 0"), "#ffd800");
  assert.equal(parseColor("rgb(100%, 0%, 0%)"), "#ff0000");
  assert.equal(parseColor("hsl(0, 100%, 50%)"), "#ff0000");
  assert.equal(parseColor("hsl(210 80% 45%)"), formatColor(parseColor("hsl(210, 80%, 45%)")!, "hex"));
  assert.equal(parseColor("Navy"), "#000080");
  assert.equal(parseColor("rouge"), "#ff0000");
  for (const bad of ["", "rgb(300, 0, 0)", "hsl(10, 120%, 50%)", "1,2", "url(x)", "#12345", "bleu ciel"]) assert.equal(parseColor(bad), null, bad);
});

test("conversions aller-retour", () => {
  for (const hex of ["#ffd800", "#1a63c4", "#000000", "#ffffff", "#7c3aed"]) {
    const back = formatColor(parseColor(formatColor(hex, "hsl"))!, "hex");
    // HSL arrondi au pour-cent : au plus quelques unités d'écart par canal
    const d = [1, 3, 5].map((i) => Math.abs(parseInt(back.slice(i, i + 2), 16) - parseInt(hex.slice(i, i + 2), 16)));
    assert.ok(Math.max(...d) <= 3, `${hex} → ${back}`);
    assert.equal(parseColor(formatColor(hex, "rgb")), hex);
  }
  assert.deepEqual(rgbToHsl([255, 0, 0]), [0, 100, 50]);
  assert.deepEqual(hslToRgb([120, 100, 25]), [0, 128, 0]);
});

test("couleurs proposées selon le réglage de l'administrateur", () => {
  const custom = [{ name: "Charte", hex: "#ffd800" }, { name: "", hex: "#123456" }];
  const std = offeredColors({ palette: "standard", custom });
  assert.equal(std.base.length, 12);
  assert.deepEqual(std.custom.map((c) => c.name), ["Charte", "#123456"]);
  assert.equal(offeredColors({ palette: "daltonien", custom: [] }).base.length, TASK_PALETTES.daltonien.colors.length);
  assert.equal(offeredColors({ palette: "aucune", custom }).base.length, 0);
});

import { parseColorLines } from "../src/colors.ts";

test("liste de couleurs collée", () => {
  const r = parseColorLines("#FFD800 Jaune charte\nBleu nuit ; rgb(20, 30, 70)\n255 216 0\n\nhsl(0, 100%, 50%) - Alerte\nn'importe quoi");
  assert.deepEqual(r.colors, [
    { hex: "#ffd800", name: "Jaune charte" },
    { hex: "#141e46", name: "Bleu nuit" },
    { hex: "#ffd800", name: "" },
    { hex: "#ff0000", name: "Alerte" },
  ]);
  assert.deepEqual(r.bad, ["n'importe quoi"]);
});

import { DEFAULT_THEME, paletteOf, PRESETS } from "../src/theme.ts";

test("palette de thème perso : choisie comme une palette prête à l'emploi", () => {
  const light = { bg: "#f9f5e7", surface: "#ffffff", ink: "#0a2530", muted: "#46636f", line: "#e2d6a0" };
  const dark = { ...PRESETS.glacier.dark, bg: "#101010" };
  const th = { ...DEFAULT_THEME, preset: "perso-charte", palettes: [{ key: "perso-charte", label: "Charte", light, dark }] };
  assert.deepEqual(paletteOf(th, "light"), light);
  assert.equal(paletteOf(th, "dark").bg, "#101010");
  // Retouche ponctuelle prioritaire ; palette supprimée : retour sur Glacier
  assert.equal(paletteOf({ ...th, light: { ...light, bg: "#000000" } }, "light").bg, "#000000");
  assert.deepEqual(paletteOf({ ...th, palettes: [] }, "light"), PRESETS.glacier.light);
});
