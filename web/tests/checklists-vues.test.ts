// Check-lists dans les vues en lignes : réglage d'affichage (global + par tâche) et cellules.
import assert from "node:assert/strict";
import { test } from "node:test";
import { cellText, countDone, isDisplay, isShown, NO_DISPLAY, setAll, toggleOne } from "../src/checklistView.ts";

test("par défaut, rien n'est déplié", () => {
  assert.equal(isShown(NO_DISPLAY, "a"), false);
});

test("déplier une tâche, puis la replier", () => {
  const d = toggleOne(NO_DISPLAY, "a");
  assert.equal(isShown(d, "a"), true);
  assert.equal(isShown(d, "b"), false);
  assert.equal(isShown(toggleOne(d, "a"), "a"), false);
});

test("tout déplier : chaque tâche s'ouvre, et une tâche peut se replier à part", () => {
  const all = setAll(true);
  assert.equal(isShown(all, "a"), true);
  const d = toggleOne(all, "a");
  assert.equal(isShown(d, "a"), false);
  assert.equal(isShown(d, "b"), true);
});

test("basculer le global efface les exceptions", () => {
  const d = toggleOne(toggleOne(NO_DISPLAY, "a"), "b");
  assert.deepEqual(setAll(false), { all: false, ids: [] });
  assert.deepEqual(setAll(true).ids, []);
  assert.equal(d.ids.length, 2);
});

test("un réglage abîmé dans le navigateur est refusé", () => {
  assert.equal(isDisplay({ all: true, ids: ["a"] }), true);
  assert.equal(isDisplay({ all: "oui", ids: [] }), false);
  assert.equal(isDisplay({ all: true, ids: [1] }), false);
  assert.equal(isDisplay(null), false);
});

test("cellules : celles du collage, sinon l'intitulé en première colonne", () => {
  assert.equal(cellText({ label: "srv1", cells: ["srv1", "10.0.0.1"] }, 1), "10.0.0.1");
  assert.equal(cellText({ label: "srv1", cells: ["srv1"] }, 3), "");
  assert.equal(cellText({ label: "ajout manuel", cells: null }, 0), "ajout manuel");
  assert.equal(cellText({ label: "ajout manuel" }, 1), "");
});

test("compte des points cochés", () => {
  assert.deepEqual(countDone([{ is_done: true }, { is_done: false }, { is_done: true }]), { done: 2, total: 3 });
  assert.deepEqual(countDone([]), { done: 0, total: 0 });
});
