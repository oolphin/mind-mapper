import assert from "node:assert/strict";
import { test } from "node:test";
import {
  boardItems, boardLanes, bucketOf, byDay, dayKey, filterRows, hideCollapsed, monthDays, moveToDay, NOBODY_KEY, NO_FILTER,
  pathOf, treeOrder, type ViewNode, weekDays, wipState,
} from "../src/workViews.ts";

const n = (id: string, parent: string | null, position = 0, extra: Partial<ViewNode> = {}): ViewNode => ({
  id, parent_id: parent, position, kind: parent ? "tache" : "phase", title: id, status: "a_faire",
  due_at: null, start_at: null, is_key_point: false, assignees: [], ...extra,
});

// Phase P1 (Préparer, Basculer > Couper, Rallumer), phase P2 (Tester), phase vide P3
const all = [
  n("P2", null, 1), n("Tester", "P2", 0, { assignees: [{ user_id: "bob", is_lead: false }] }),
  n("P1", null, 0), n("Basculer", "P1", 1), n("Préparer", "P1", 0, { status: "termine", assignees: [{ user_id: "ana", is_lead: true }] }),
  n("Rallumer", "Basculer", 1, { assignees: [{ user_id: "bob", is_lead: false }, { user_id: "ana", is_lead: true }] }),
  n("Couper", "Basculer", 0, { status: "en_cours" }),
  n("P3", null, 2),
];

test("ordre de lecture : parent puis enfants, par position", () => {
  const rows = treeOrder(all);
  assert.deepEqual(rows.map((r) => `${"  ".repeat(r.depth)}${r.node.id}`),
    ["P1", "  Préparer", "  Basculer", "    Couper", "    Rallumer", "P2", "  Tester", "P3"]);
  assert.equal(rows.find((r) => r.node.id === "Couper")!.rootId, "P1");
  assert.equal(rows.find((r) => r.node.id === "Basculer")!.kids, 2);
});

test("une tâche dont le parent a disparu reste visible à la racine", () => {
  const rows = treeOrder([n("Orpheline", "absent"), n("P", null)]);
  assert.deepEqual(rows.map((r) => r.node.id).sort(), ["Orpheline", "P"]);
});

test("chemin d'une tâche, de la phase au parent", () => {
  assert.deepEqual(pathOf("Couper", new Map(all.map((x) => [x.id, x]))), ["P1", "Basculer"]);
});

test("filtre : la tâche retenue garde ses ancêtres, sans accent ni majuscule", () => {
  const rows = filterRows(treeOrder(all), { ...NO_FILTER, text: "rallumer" });
  assert.deepEqual(rows.map((r) => r.node.id), ["P1", "Basculer", "Rallumer"]);
  const bob = filterRows(treeOrder(all), { ...NO_FILTER, person: "bob" });
  assert.deepEqual(bob.map((r) => r.node.id), ["P1", "Basculer", "Rallumer", "P2", "Tester"]);
  const open = filterRows(treeOrder(all), { ...NO_FILTER, hideDone: true });
  assert.ok(!open.some((r) => r.node.id === "Préparer"));
  const nobody = filterRows(treeOrder(all), { ...NO_FILTER, person: NOBODY_KEY });
  assert.ok(nobody.some((r) => r.node.id === "Couper") && !nobody.some((r) => r.node.id === "Tester"));
});

test("une section repliée cache tout ce qu'elle contient, pas ses voisines", () => {
  const rows = hideCollapsed(treeOrder(all), new Set(["Basculer"]));
  assert.deepEqual(rows.map((r) => r.node.id), ["P1", "Préparer", "Basculer", "P2", "Tester", "P3"]);
});

test("tableau : seules les tâches sans sous-tâche, hors phases", () => {
  assert.deepEqual(boardItems(all).map((x) => x.id).sort(), ["Couper", "Préparer", "Rallumer", "Tester"]);
});

test("couloirs par personne : le responsable d'abord, les tâches sans personne en dernier", () => {
  const lanes = boardLanes(boardItems(all), all, "personne", ["bob", "ana"]);
  assert.deepEqual(lanes.map((l) => l.key), ["bob", "ana", NOBODY_KEY]);
  const ana = lanes.find((l) => l.key === "ana")!;
  assert.deepEqual(ana.cells.a_faire.map((x) => x.id), ["Rallumer"]);
  assert.deepEqual(ana.cells.termine.map((x) => x.id), ["Préparer"]);
  assert.deepEqual(lanes.at(-1)!.cells.en_cours.map((x) => x.id), ["Couper"]);
});

test("couloirs par phase, dans l'ordre de la carte", () => {
  const ordered = treeOrder(all).map((r) => r.node);
  const lanes = boardLanes(boardItems(ordered), ordered, "phase");
  assert.deepEqual(lanes.map((l) => l.key), ["P1", "P2"]);
  assert.equal(lanes[0].count, 3);
});

test("sans couloir, un seul ; un tableau vide garde ses colonnes", () => {
  assert.equal(boardLanes(boardItems(all), all, "aucun").length, 1);
  const empty = boardLanes([], [], "personne");
  assert.equal(empty.length, 1);
  assert.deepEqual(empty[0].cells.a_faire, []);
});

test("colonne triée : échéance la plus proche d'abord", () => {
  const items = [n("b", "P", 0, { due_at: "2026-12-10T10:00:00Z" }), n("a", "P", 1, { due_at: "2026-12-08T10:00:00Z" }), n("c", "P", 2)];
  assert.deepEqual(boardLanes(items, items, "aucun")[0].cells.a_faire.map((x) => x.id), ["a", "b", "c"]);
});

test("limite de colonne", () => {
  assert.equal(wipState(5, null), "libre");
  assert.equal(wipState(2, 3), "libre");
  assert.equal(wipState(3, 3), "plein");
  assert.equal(wipState(4, 3), "depasse");
});

test("mois affiché en semaines entières du lundi au dimanche", () => {
  const days = monthDays(2026, 11); // décembre 2026 : commence un mardi
  assert.equal(days.length % 7, 0);
  assert.equal(days[0].getDay(), 1);
  assert.equal(dayKey(days[0]), "2026-11-30");
  assert.equal(days.at(-1)!.getDay(), 0);
  assert.ok(days.some((d) => dayKey(d) === "2026-12-31"));
  assert.deepEqual(weekDays(new Date(2026, 11, 9)).map(dayKey), ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13"]);
});

test("calendrier : échéance d'abord, sinon début ; rien sans date", () => {
  const d1 = new Date(2026, 11, 8, 9, 30).toISOString(), d2 = new Date(2026, 11, 8, 14, 0).toISOString();
  const map = byDay([n("x", "P", 0, { due_at: d2 }), n("y", "P", 0, { start_at: d1 }), n("z", "P")]);
  assert.deepEqual(map.get("2026-12-08")!.map((x) => x.id), ["y", "x"]);
  assert.equal([...map.values()].flat().length, 2);
});

test("glisser sur un autre jour garde l'heure, 17 h sans date", () => {
  const before = new Date(2026, 11, 8, 9, 30).toISOString();
  const moved = new Date(moveToDay(before, "2026-12-15"));
  assert.equal(dayKey(moved), "2026-12-15");
  assert.equal(moved.getHours(), 9);
  assert.equal(moved.getMinutes(), 30);
  assert.equal(new Date(moveToDay(null, "2026-12-15")).getHours(), 17);
});

test("mes tâches rangées par date", () => {
  const now = new Date(2026, 11, 9, 12, 0); // mercredi midi
  const at = (d: number, h = 10) => new Date(2026, 11, d, h).toISOString();
  const b = (due: string | null, start: string | null = null, status: ViewNode["status"] = "a_faire") => bucketOf({ status, due_at: due, start_at: start }, now);
  assert.equal(b(at(8)), "retard");
  assert.equal(b(at(9, 8)), "aujourdhui"); // ce matin : encore aujourd'hui
  assert.equal(b(at(9, 18)), "aujourdhui");
  assert.equal(b(at(13)), "semaine"); // dimanche
  assert.equal(b(at(14)), "plus_tard");
  assert.equal(b(null), "sans_date");
  assert.equal(b(null, at(7)), "aujourdhui"); // commencée sans échéance : à suivre maintenant
  assert.equal(b(at(1), null, "termine"), "termine");
});
