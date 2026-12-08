import assert from "node:assert/strict";
import { test } from "node:test";
import {
  blankTheme, contrast, coverBackground, duplicateTheme, type ExportTheme, pickTheme, readableOn, readChoice,
  resolveLook, themeKey, themeProblems, writeChoice,
} from "../src/exportThemes.ts";

const base = (p: Partial<ExportTheme> = {}): ExportTheme => ({ ...blankTheme([]), key: "t", name: "T", ...p });

test("le texte posé sur le fond reste lisible, quelle que soit la couleur", () => {
  for (let i = 0; i < 300; i++) {
    const bg = "#" + [0, 0, 0].map(() => Math.floor(Math.random() * 256).toString(16).padStart(2, "0")).join("");
    assert.ok(contrast(readableOn([bg]), bg) >= 4.5, bg);
  }
});

test("une couleur de texte imposée mais illisible est remplacée", () => {
  const look = resolveLook(base({ background: "#fefefe", text: "#eeeeee" }), "#2563eb");
  assert.ok(look.textForced);
  assert.ok(look.textContrast >= 4.5);
  const ok = resolveLook(base({ background: "#0f172a", text: "#fde68a" }), "#2563eb");
  assert.equal(ok.text, "#fde68a");
  assert.equal(ok.textForced, false);
});

test("même calcul que le serveur pour les couleurs du contenu", () => {
  const look = resolveLook(base({ accent: "#ea580c", surface: "#ffffff" }), "#2563eb");
  assert.equal(look.head, "#bb460a"); // accent assombri de 20 %, comme mix() côté serveur
  assert.ok(contrast(look.onHead, look.head) >= 4.5);
  assert.ok(contrast(look.accentInk, look.surface) >= 4.5);
  assert.ok(contrast(look.muted, look.surface) >= 4.5);
  // Sans accent : la couleur principale de l'application
  assert.equal(resolveLook(base({ accent: null }), "#FF2E7E").accent, "#ff2e7e");
});

test("fonds en CSS", () => {
  assert.equal(coverBackground(base({ style: "uni", background: "#112233" }), "#000000"), "#112233");
  assert.match(coverBackground(base({ style: "degrade", direction: "horizontal" }), "#000"), /^linear-gradient\(90deg/);
  assert.equal(coverBackground(base({ style: "classique" }), "#ff2e7e"), "#ff2e7e");
});

test("contrôles avant enregistrement", () => {
  assert.deepEqual(themeProblems(base()), []);
  assert.equal(themeProblems(base({ name: " " })).length, 1);
  assert.equal(themeProblems(base({ surface: "#222222" })).length, 1);
  assert.equal(themeProblems(base({ background: "bleu" })).length, 1);
});

test("clés, duplication et choix gardé dans le navigateur", () => {
  assert.equal(themeKey("Charte client", []), "charte-client");
  assert.equal(themeKey("Océan", ["ocean"]), "ocean-2");
  assert.equal(themeKey("!!!", []), "theme");
  const d = duplicateTheme(base({ key: "nuit", name: "Nuit" }), ["nuit"]);
  assert.equal(d.name, "Nuit (copie)");
  assert.equal(d.key, "nuit-copie");

  const mem = new Map<string, string>();
  const store = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v), removeItem: (k: string) => void mem.delete(k) };
  assert.deepEqual(readChoice(store), { key: null, custom: null });
  writeChoice(store, { key: "__ajuste", custom: base({ key: "nuit" }) });
  assert.equal(readChoice(store).custom?.key, "nuit");
  mem.set("mm.exporttheme.custom", "{pas du json");
  assert.equal(readChoice(store).custom, null);

  const themes = { items: [base({ key: "a" }), base({ key: "b" })], default: "b", allow_custom: true };
  assert.equal(pickTheme(themes, "a").key, "a");
  assert.equal(pickTheme(themes, "disparu").key, "b");
});
