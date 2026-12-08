import assert from "node:assert/strict";
import { test } from "node:test";
import {
  branchIndex, branchMinutes, dropSpot, elapsedMinutes, filterTree, isTreeFilter, NO_TREE_FILTER, shortIds, sortTree, spotOf, stepMove,
  type TreeNode, treeMatches,
} from "../src/treeGrid.ts";
import { NOBODY_KEY, treeOrder } from "../src/workViews.ts";

const n = (id: string, parent: string | null, position = 0, extra: Partial<TreeNode> = {}): TreeNode => ({
  id, parent_id: parent, position, kind: parent ? "tache" : "phase", title: id, status: "a_faire",
  due_at: null, start_at: null, is_key_point: false, assignees: [], ...extra,
});
const now = new Date(2026, 11, 8, 10, 0);
const all = [
  n("P1", null, 0), n("Préparer", "P1", 0, { status: "termine", duration_min: 30, moscow: "should" }),
  n("Basculer", "P1", 1), n("Couper", "Basculer", 0, { duration_min: 60, moscow: "must", assignees: [{ user_id: "ana", is_lead: true }] }),
  n("Rallumer", "Basculer", 1, { duration_min: null, due_at: new Date(2026, 11, 7).toISOString(), checklist: [{ label: "Vérifier le switch cœur", is_done: false }] }),
  n("P2", null, 1), n("Tester", "P2", 0, { duration_min: 45, moscow: "could", is_key_point: true }),
];

test("le filtre garde les ancêtres d'une tâche trouvée, en contexte", () => {
  const rows = filterTree(treeOrder(all), { ...NO_TREE_FILTER, text: "switch" }, now);
  assert.deepEqual(rows.map((r) => [r.node.id, r.hit]), [["P1", false], ["Basculer", false], ["Rallumer", true]]);
});

test("sans filtre, tout est retenu", () => {
  assert.equal(filterTree(treeOrder(all), NO_TREE_FILTER, now).every((r) => r.hit), true);
});

test("afficher, priorité minimale, personne et échéance", () => {
  const ids = (f: Partial<typeof NO_TREE_FILTER>) => all.filter((x) => treeMatches(x, { ...NO_TREE_FILTER, ...f }, now)).map((x) => x.id);
  assert.deepEqual(ids({ show: "terminees" }), ["Préparer"]);
  assert.deepEqual(ids({ show: "retard" }), ["Rallumer"]);
  assert.deepEqual(ids({ show: "cles" }), ["Tester"]);
  assert.deepEqual(ids({ prio: "should" }), ["Préparer", "Couper"]);
  assert.deepEqual(ids({ person: "ana" }), ["Couper"]);
  assert.equal(ids({ person: NOBODY_KEY }).includes("Couper"), false);
  assert.deepEqual(ids({ due: "depassee" }), ["Rallumer"]);
  assert.deepEqual(ids({ due: "semaine" }), ["Rallumer"]);
  assert.equal(ids({ due: "sans" }).includes("Rallumer"), false);
  assert.deepEqual(ids({ kind: "phase" }), ["P1", "P2"]);
});

test("un filtre relu du navigateur est vérifié", () => {
  assert.equal(isTreeFilter(NO_TREE_FILTER), true);
  assert.equal(isTreeFilter({ ...NO_TREE_FILTER, status: "nimporte" }), false);
  assert.equal(isTreeFilter(null), false);
});

test("numéros courts dans l'ordre de la carte et couleur par branche", () => {
  const rows = treeOrder(all);
  const ids = shortIds(rows);
  assert.equal(ids.get("P1"), 1);
  assert.equal(ids.get("Tester"), 7);
  const br = branchIndex(rows);
  assert.equal(br.get("Couper"), 0);
  assert.equal(br.get("Tester"), 1);
  // Un seul centre : la couleur suit ses enfants directs.
  const centre = [n("C", null), ...all.map((x) => (x.parent_id ? x : { ...x, parent_id: "C" }))];
  const br2 = branchIndex(treeOrder(centre));
  assert.equal(br2.get("C"), -1);
  assert.equal(br2.get("Couper"), 0);
  assert.equal(br2.get("Tester"), 1);
});

test("durée d'une branche : somme de ses feuilles", () => {
  const m = branchMinutes(all, (x) => x.duration_min ?? null);
  assert.equal(m.get("Basculer"), 60);
  assert.equal(m.get("P1"), 90);
  assert.equal(m.get("Rallumer"), null);
});

test("temps écoulé : de la première prise en main à la dernière fin, ou jusqu'à maintenant", () => {
  const t0 = Date.UTC(2026, 11, 8, 22, 0);
  const at = (m: number) => new Date(t0 + m * 60000).toISOString();
  const acts = new Map([
    ["Couper", { started_at: at(0), finished_at: at(95) }],
    ["Rallumer", { started_at: at(100), finished_at: null }],
  ]);
  const m = elapsedMinutes(all, acts, t0 + 130 * 60000);
  assert.equal(m.get("Couper"), 95);
  assert.equal(m.get("Rallumer"), 30);
  assert.equal(m.get("Basculer"), 130);
  assert.equal(m.get("Tester"), null);
});

test("tri par colonne : chaque fratrie, descendants collés, vides en bas", () => {
  const own = sortTree(treeOrder(all), (x) => x.duration_min ?? null, true);
  assert.deepEqual(own.map((r) => r.node.id), ["P1", "Préparer", "Basculer", "Couper", "Rallumer", "P2", "Tester"]);
  const m = branchMinutes(all, (x) => x.duration_min ?? null);
  const branch = sortTree(treeOrder(all), (x) => m.get(x.id) ?? null, true);
  assert.deepEqual(branch.map((r) => r.node.id), ["P1", "Basculer", "Couper", "Rallumer", "Préparer", "P2", "Tester"]);
});

test("reclasser : monter, descendre, indenter, désindenter", () => {
  const rows = all.map((x) => ({ ...x }));
  assert.equal(stepMove(rows, "Préparer", "haut"), null);
  assert.deepEqual(stepMove(rows, "Préparer", "bas"), { parent: "P1", index: 1 });
  assert.deepEqual(stepMove(rows, "Basculer", "haut"), { parent: "P1", index: 0 });
  assert.deepEqual(stepMove(rows, "Basculer", "droite"), { parent: "Préparer", index: 0 });
  assert.equal(stepMove(rows, "Couper", "droite"), null);
  assert.deepEqual(stepMove(rows, "Rallumer", "gauche"), { parent: "P1", index: 2 });
  assert.equal(stepMove(rows, "P1", "gauche"), null);
  assert.deepEqual(stepMove(rows, "P2", "haut"), { parent: null, index: 0 });
});

test("reclasser par glisser-déposer : avant, après, dedans, jamais dans sa propre branche", () => {
  assert.deepEqual(dropSpot(all, "Tester", "Couper", "avant"), { parent: "Basculer", index: 0 });
  assert.deepEqual(dropSpot(all, "Tester", "Couper", "apres"), { parent: "Basculer", index: 1 });
  assert.deepEqual(dropSpot(all, "Tester", "Préparer", "dans"), { parent: "Préparer", index: 0 });
  assert.deepEqual(dropSpot(all, "Préparer", "Basculer", "apres"), { parent: "P1", index: 1 });
  assert.equal(dropSpot(all, "Basculer", "Couper", "dans"), null);
  assert.equal(dropSpot(all, "P1", "P1", "avant"), null);
  assert.deepEqual(spotOf(all, "Rallumer"), { parent: "Basculer", index: 1 });
});
