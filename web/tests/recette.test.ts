// Recette : pastilles, compteurs et filtres de la vue Recette.
import assert from "node:assert/strict";
import { test } from "node:test";
import { canAsk, countAccepted, matchFilter, needsAction, openReserves } from "../src/acceptance.ts";

test("les réserves ouvertes ne comptent que pour « validé avec réserves »", () => {
  assert.equal(openReserves({ state: "reserves", reserves_open: 2 }), 2);
  assert.equal(openReserves({ state: "valide", reserves_open: 0 }), 0);
  assert.equal(openReserves(null), 0);
});

test("une recette attend quelque chose", () => {
  assert.equal(needsAction({ state: "a_recetter" }), true);
  assert.equal(needsAction({ state: "reserves", reserves_open: 1 }), true);
  assert.equal(needsAction({ state: "reserves", reserves_open: 0 }), false);
  assert.equal(needsAction({ state: "valide" }), false);
  assert.equal(needsAction({ state: "refuse" }), false);
});

test("compteur des recettes acquises", () => {
  const c = countAccepted([
    { state: "valide" }, { state: "reserves", reserves_open: 2 }, { state: "refuse" }, { state: "a_recetter" }, null,
  ]);
  assert.deepEqual(c, { accepted: 2, total: 4, pending: 1, refused: 1, open: 2 });
});

test("une tâche se recette une fois terminée, une phase à tout moment", () => {
  assert.equal(canAsk("tache", "en_cours"), false);
  assert.equal(canAsk("tache", "termine"), true);
  assert.equal(canAsk("jalon", "a_faire"), false);
  assert.equal(canAsk("phase", "a_faire"), true);
  assert.equal(canAsk("projet", null), true);
});

test("filtres de la vue Recette", () => {
  assert.equal(matchFilter({ state: "valide" }, "tout"), true);
  assert.equal(matchFilter({ state: "valide" }, "attente"), false);
  assert.equal(matchFilter({ state: "reserves", reserves_open: 1 }, "attente"), true);
  assert.equal(matchFilter({ state: "refuse" }, "refuse"), true);
  assert.equal(matchFilter({ state: "refuse" }, "valide"), false);
});
