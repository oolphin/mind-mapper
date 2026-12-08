import assert from "node:assert/strict";
import { test } from "node:test";
import { busyWeekendDays, capacityMinutes, computeLoad, type LoadItem, loadLevel, minutesIn, presetRange, shiftRange } from "../src/workload.ts";

const at = (d: number, h: number, m = 0) => new Date(2026, 11, d, h, m); // décembre 2026 : le 7 est un lundi
const iso = (d: Date) => d.toISOString();
const item = (id: string, parent: string | null, from: Date, to: Date, people: string[], kind: LoadItem["kind"] = "tache"): LoadItem => ({
  id, parent_id: parent, title: id, kind, start: iso(from), end: iso(to), duration_min: Math.round((to.getTime() - from.getTime()) / 60000), people,
});

test("capacité : une nuit de 22 h à 6 h donne 8 h, une semaine 5 × 7 h", () => {
  assert.equal(capacityMinutes(at(8, 22), at(9, 6), 7, false), 8 * 60);
  assert.equal(capacityMinutes(at(7, 0), at(14, 0), 7, false), 35 * 60);
  assert.equal(capacityMinutes(at(7, 0), at(14, 0), 7, true), 49 * 60);
  // Samedi seul, week-end non travaillé : rien.
  assert.equal(capacityMinutes(at(12, 0), at(13, 0), 7, false), 0);
});

test("seule la part d'une tâche dans la période compte", () => {
  const it = item("a", null, at(8, 22), at(9, 2), []);
  assert.equal(minutesIn(it, at(8, 0), at(9, 0)), 120);
  assert.equal(minutesIn(it, at(10, 0), at(11, 0)), 0);
  assert.equal(minutesIn({ ...it, end: it.start, duration_min: 0 }, at(8, 0), at(9, 0)), 0);
});

test("charge par personne, sommes dans les phases et conflits", () => {
  const items = [
    item("P", null, at(8, 22), at(9, 4), [], "phase"),
    item("Couper", "P", at(8, 22), at(9, 0), ["ana", "bob"]),
    item("Brancher", "P", at(8, 23), at(9, 1), ["ana"]),
    item("Rallumer", "P", at(9, 1), at(9, 4), ["bob"]),
  ];
  const load = computeLoad(items, ["ana", "bob", "cyr"], { from: at(8, 22), to: at(9, 6), hoursPerDay: 7, weekends: false });
  assert.equal(load.capacity, 8 * 60);
  const ana = load.people.find((p) => p.id === "ana")!;
  assert.equal(ana.minutes, 240);
  assert.equal(ana.tasks, 2);
  assert.equal(ana.pct, 50);
  assert.equal(load.people.find((p) => p.id === "cyr")!.pct, 0);
  assert.equal(load.cells.get("P")!.get("bob"), 300);
  assert.deepEqual(load.clashes.get("Couper|ana"), ["Brancher"]);
  assert.equal(load.clashes.has("Couper|bob"), false);
});

test("niveaux de couleur", () => {
  assert.equal(loadLevel(null), "libre");
  assert.equal(loadLevel(40), "ok");
  assert.equal(loadLevel(85), "haut");
  assert.equal(loadLevel(120), "trop");
});

test("périodes prêtes à l'emploi et décalage", () => {
  const s = { start: iso(at(7, 9)), end: iso(at(9, 6)), window_start: iso(at(8, 22)), window_end: iso(at(9, 6)) };
  assert.equal(presetRange("fenetre", s).from.getTime(), at(8, 22).getTime());
  assert.equal(presetRange("semaine", s, at(10, 12)).from.getTime(), at(7, 0).getTime());
  const r = shiftRange({ from: at(7, 0), to: at(14, 0) }, 1);
  assert.equal(r.from.getTime(), at(14, 0).getTime());
});

test("week-end automatique : compté seulement s'il porte une tâche", () => {
  // Nuit du vendredi 12 au samedi 13 décembre 2026.
  const items = [item("a", null, at(11, 22), at(12, 2), ["ana"]), item("b", null, at(12, 2), at(12, 5), ["ana"])];
  assert.deepEqual([...busyWeekendDays(items)], ["2026-12-12"]);
  const range = { from: at(11, 20), to: at(12, 7), hoursPerDay: 7 };
  assert.equal(computeLoad(items, ["ana"], { ...range, weekends: false }).capacity, 4 * 60);
  assert.equal(computeLoad(items, ["ana"], { ...range, weekends: "auto" }).capacity, 11 * 60);
  assert.equal(computeLoad(items, ["ana"], { ...range, weekends: "auto" }).people[0].pct, 63.6);
});
