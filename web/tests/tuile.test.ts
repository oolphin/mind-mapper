import assert from "node:assert/strict";
import { test } from "node:test";
import { moveChoice, readOpen, STATUSES, statusFromDigit, type TileInput, tileFacts, toggleOpen } from "../src/tileInfo.ts";

const base: TileInput = {
  kind: "tache", status: "a_faire", due_at: null, start_at: null, duration_min: null,
  rollback_plan: null, rollback_min: null, is_no_return: false, is_key_point: false, weight: 1,
};
const prog = { pct: 0, tasksDone: 0, tasksTotal: 1, itemsDone: 0, itemsTotal: 0, blockedBelow: 0 };
const ctx = { kids: 0, waiting: [], critical: false, people: [] };
const keys = (f: { key: string }[]) => f.map((x) => x.key);

test("tuile simple : statut, avancement, et personne affectée signalée", () => {
  assert.deepEqual(keys(tileFacts(base, prog, ctx)), ["status", "progress", "nobody"]);
});

test("une phase sans personne ne crie pas « personne n'est affecté »", () => {
  assert.deepEqual(keys(tileFacts({ ...base, kind: "phase" }, prog, ctx)), ["status", "progress"]);
});

test("tâche maître : sous-tâches comptées sans elle-même, même terminée", () => {
  const f = tileFacts({ ...base, status: "termine" }, { ...prog, pct: 100, tasksDone: 4, tasksTotal: 6 }, { ...ctx, kids: 5 });
  assert.deepEqual(f.find((x) => x.key === "subtasks"), { key: "subtasks", done: 3, total: 5 });
  assert.ok(!f.some((x) => x.key === "nobody"), "une tâche maître n'a pas besoin de personne à elle");
});

test("tout ce que la ligne tronquée cachait ressort, dans l'ordre de lecture", () => {
  const node: TileInput = {
    ...base, status: "en_cours", due_at: "2026-12-01T10:00:00Z", start_at: "2026-11-30T08:00:00Z", duration_min: 90,
    rollback_plan: "Remettre l'ancienne conf", rollback_min: 20, is_no_return: true, is_key_point: true, weight: 3,
  };
  const f = tileFacts(node, { ...prog, pct: 40, itemsDone: 2, itemsTotal: 5, blockedBelow: 1 },
    { kids: 0, waiting: ["VLAN MGMT"], critical: true, people: [{ name: "Guy", lead: true }, { name: "Alessandro", lead: false }], now: new Date("2026-12-07T08:00:00Z") });
  assert.deepEqual(keys(f), [
    "status", "progress", "points", "blocked", "waiting", "due", "start", "duration",
    "critical", "key_point", "no_return", "rollback", "weight",
  ]);
  assert.deepEqual(f.find((x) => x.key === "due"), { key: "due", at: node.due_at, late: true, hot: true });
  assert.ok(!f.some((x) => x.key === "nobody"), "les personnes ont leurs pastilles, pas de ligne en double");
});

test("échéance passée mais tâche terminée : pas de retard affiché", () => {
  const f = tileFacts({ ...base, status: "termine", due_at: "2026-12-01T10:00:00Z" }, prog, { ...ctx, now: new Date("2026-12-07T08:00:00Z") });
  assert.deepEqual(f.find((x) => x.key === "due"), { key: "due", at: "2026-12-01T10:00:00Z", late: false });
});

test("poids : affiché seulement s'il change de la valeur par défaut", () => {
  assert.ok(!tileFacts(base, prog, ctx).some((x) => x.key === "weight"));
  assert.ok(!tileFacts({ ...base, weight: undefined }, prog, ctx).some((x) => x.key === "weight"));
  assert.deepEqual(tileFacts({ ...base, weight: 0 }, prog, ctx).find((x) => x.key === "weight"), { key: "weight", weight: 0 });
});

test("menu de statut au clavier : flèches en boucle, Début, Fin, chiffres", () => {
  assert.equal(STATUSES.length, 4);
  assert.equal(moveChoice(0, "ArrowDown"), 1);
  assert.equal(moveChoice(3, "ArrowDown"), 0);
  assert.equal(moveChoice(0, "ArrowUp"), 3);
  assert.equal(moveChoice(2, "Home"), 0);
  assert.equal(moveChoice(0, "End"), 3);
  assert.equal(moveChoice(2, "a"), 2);
  assert.equal(statusFromDigit("1"), "a_faire");
  assert.equal(statusFromDigit("4"), "bloque");
  assert.equal(statusFromDigit("5"), null);
  assert.equal(statusFromDigit("0"), null);
  assert.equal(statusFromDigit("x"), null);
});

test("tuiles agrandies : lecture tolérante et ménage des tuiles disparues", () => {
  assert.deepEqual([...readOpen(null)], []);
  assert.deepEqual([...readOpen("pas du json")], []);
  assert.deepEqual([...readOpen('{"a":1}')], []);
  assert.deepEqual([...readOpen('["a", 3, "b"]')], ["a", "b"]);
  const open = toggleOpen(new Set(["a", "gone"]), "b", ["a", "b"]);
  assert.deepEqual([...open].sort(), ["a", "b"]);
  assert.deepEqual([...toggleOpen(open, "a")], ["b"]);
});
