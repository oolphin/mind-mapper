import assert from "node:assert/strict";
import { test } from "node:test";
import { computeProgress, overall, type ProgressInput, toPct, workByPerson } from "../src/progress.ts";

let seq = 0;
function n(over: Partial<ProgressInput> & { id?: string }): ProgressInput {
  return {
    id: over.id ?? `n${++seq}`, parent_id: null, status: "a_faire", title: over.id ?? "tâche", due_at: null,
    checklist: [], assignees: [], ...over,
  };
}
const items = (done: number, total: number) =>
  Array.from({ length: total }, (_, i) => ({ label: `point ${i + 1}`, is_done: i < done }));

test("arrondi : ni 0 % pour un début, ni 100 % avant la fin", () => {
  assert.equal(toPct(0), 0);
  assert.equal(toPct(0.001), 1);
  assert.equal(toPct(0.996), 99);
  assert.equal(toPct(1), 100);
});

test("tâche seule : check-list, puis statut", () => {
  const p = computeProgress([
    n({ id: "a", checklist: items(1, 4) }),
    n({ id: "b", status: "en_cours" }),
    n({ id: "c" }),
    n({ id: "d", status: "termine", checklist: items(0, 3) }),
  ]);
  assert.equal(p.get("a")!.pct, 25);
  assert.equal(p.get("b")!.pct, 50);
  assert.equal(p.get("c")!.pct, 0);
  assert.equal(p.get("d")!.pct, 100);
  assert.equal(p.get("a")!.state, "en_cours");
});

test("tâche maître : moyenne récursive des sous-tâches, à tous les niveaux", () => {
  const all = [
    n({ id: "phase" }),
    n({ id: "t1", parent_id: "phase", status: "termine" }),
    n({ id: "t2", parent_id: "phase" }),
    n({ id: "s1", parent_id: "t2", checklist: items(2, 2) }),
    n({ id: "s2", parent_id: "t2", checklist: items(0, 2) }),
  ];
  const p = computeProgress(all);
  assert.equal(p.get("t2")!.pct, 50);
  assert.equal(p.get("phase")!.pct, 75);
  assert.equal(p.get("phase")!.tasksTotal, 5);
  assert.equal(p.get("phase")!.tasksDone, 1);
  assert.equal(p.get("phase")!.itemsDone, 2);
  assert.equal(p.get("phase")!.itemsTotal, 4);
  assert.equal(p.get("s1")!.state, "termine");
});

test("poids : une sous-tâche lourde compte davantage, 0 la sort du calcul", () => {
  const p = computeProgress([
    n({ id: "m" }),
    n({ id: "a", parent_id: "m", status: "termine", weight: 3 }),
    n({ id: "b", parent_id: "m" }),
    n({ id: "z", parent_id: "m", weight: 0 }),
  ]);
  assert.equal(p.get("m")!.pct, 75);
});

test("la check-list d'une tâche maître compte comme une sous-tâche", () => {
  const p = computeProgress([
    n({ id: "m", checklist: items(1, 1) }),
    n({ id: "a", parent_id: "m" }),
  ]);
  assert.equal(p.get("m")!.pct, 50);
});

test("blocage remonté et état bloqué conservé", () => {
  const p = computeProgress([
    n({ id: "m" }),
    n({ id: "a", parent_id: "m", status: "bloque" }),
    n({ id: "b", parent_id: "a", status: "bloque" }),
  ]);
  assert.equal(p.get("m")!.blockedBelow, 2);
  assert.equal(p.get("a")!.state, "bloque");
});

test("données bancales : parent absent ou boucle, sans planter", () => {
  const p = computeProgress([
    n({ id: "orphan", parent_id: "gone", status: "termine" }),
    n({ id: "x", parent_id: "y" }),
    n({ id: "y", parent_id: "x" }),
  ]);
  assert.equal(p.get("orphan")!.pct, 100);
  assert.ok(p.has("x") && p.has("y"));
});

test("avancement global de l'intervention", () => {
  const all = [
    n({ id: "p1", status: "termine" }),
    n({ id: "p2", weight: 3 }),
    n({ id: "t", parent_id: "p2", status: "bloque", due_at: "2000-01-01T00:00:00Z", checklist: items(1, 2) }),
  ];
  const o = overall(all);
  assert.equal(o.pct, 63); // (1 + 3 × 0,5) / 4 = 0,625
  assert.equal(o.blocked, 1);
  assert.equal(o.late, 1);
  assert.equal(o.itemsDone, 1);
  assert.equal(o.tasksDone, 1);
});

test("à faire par intervenant", () => {
  const all = [
    n({ id: "phase", assignees: [{ user_id: "chef", is_lead: true }] }),
    n({ id: "a", parent_id: "phase", title: "Câbler", checklist: items(1, 3), assignees: [{ user_id: "paul" }] }),
    n({ id: "b", parent_id: "phase", title: "Basculer", status: "termine", assignees: [{ user_id: "paul" }] }),
    n({ id: "c", parent_id: "phase", title: "Tester", due_at: "2000-01-01T00:00:00Z", assignees: [{ user_id: "paul" }, { user_id: "lea" }] }),
    n({ id: "d", parent_id: "phase", title: "Personne" }),
  ];
  const w = workByPerson(all);
  const paul = w.find((g) => g.id === "paul")!;
  assert.equal(paul.tasksOpen, 2);
  assert.equal(paul.tasksTotal, 3);
  assert.equal(paul.done, 2); // 1 point coché + la tâche terminée
  assert.equal(paul.total, 5);
  assert.equal(paul.pct, 40);
  assert.equal(paul.todo[0].title, "Tester"); // en retard d'abord
  assert.deepEqual(paul.todo[1].remaining.map((r) => r.label), ["point 2", "point 3"]);
  assert.equal(w[0].id, "paul");
  assert.equal(w.at(-1)!.id, null);
  assert.deepEqual(w.at(-1)!.todo.map((t) => t.title), ["Personne"]);
  assert.equal(w.find((g) => g.id === "chef")!.todo[0].lead, true);
});
