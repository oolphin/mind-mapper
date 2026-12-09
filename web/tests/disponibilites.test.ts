import assert from "node:assert/strict";
import { test } from "node:test";
import { absentMinutes, daysOf, isoDay, type Period, periodDuring, personCapacity } from "../src/availability.ts";
import { computeLoad, type LoadItem } from "../src/workload.ts";

const at = (d: number, h: number, m = 0) => new Date(2026, 11, d, h, m); // décembre 2026 : le 7 est un lundi
const iso = (d: Date) => d.toISOString();
const period = (user: string, kind: Period["kind"], from: Date, to: Date, id = `${user}${kind}`): Period => ({
  id, user_id: user, kind, start_at: iso(from), end_at: iso(to),
});

test("jours ISO : lundi 1, dimanche 7", () => {
  assert.equal(isoDay(at(7, 9)), 1);
  assert.equal(isoDay(at(13, 9)), 7);
});

test("capacité : un congé le mercredi retire la journée, une astreinte ne retire rien", () => {
  const week = [at(7, 0), at(14, 0)] as const;
  assert.equal(personCapacity(week[0], week[1], 7, false, null), 5 * 7 * 60);
  const off = [period("a", "conge", at(9, 0), at(10, 0))];
  assert.equal(personCapacity(week[0], week[1], 7, false, null, off), 4 * 7 * 60);
  const onCall = [period("a", "astreinte", at(9, 0), at(10, 0))];
  assert.equal(personCapacity(week[0], week[1], 7, false, null, onCall), 5 * 7 * 60);
});

test("capacité : temps partiel sur quatre jours de 6 h", () => {
  const cap = personCapacity(at(7, 0), at(14, 0), 7, false, { hours_per_day: 6, work_days: [1, 2, 3, 4] });
  assert.equal(cap, 4 * 6 * 60);
});

test("capacité : une demi-journée d'absence laisse le reste du jour", () => {
  // Nuit d'intervention de 20 h à 6 h, absente jusqu'à 22 h : 2 h de moins le premier soir.
  const cap = personCapacity(at(8, 20), at(9, 6), 10, false, null, [period("a", "absence", at(8, 12), at(8, 22))]);
  assert.equal(cap, 8 * 60);
});

test("absences qui se chevauchent comptées une seule fois", () => {
  const list = [period("a", "conge", at(7, 8), at(7, 12), "1"), period("a", "formation", at(7, 10), at(7, 14), "2")];
  assert.equal(absentMinutes(list, at(7, 0).getTime(), at(8, 0).getTime()), 6 * 60);
});

test("absence pendant une tâche, et jours touchés par une période", () => {
  const list = [period("a", "conge", at(9, 0), at(11, 0)), period("b", "astreinte", at(9, 0), at(10, 0))];
  assert.equal(periodDuring(list, "a", iso(at(10, 22)), iso(at(11, 2)))?.kind, "conge");
  assert.equal(periodDuring(list, "a", iso(at(11, 8)), iso(at(11, 9))), null);
  assert.equal(periodDuring(list, "b", iso(at(9, 8)), iso(at(9, 9))), null);
  assert.equal(periodDuring(list, "b", iso(at(9, 8)), iso(at(9, 9)), false)?.kind, "astreinte");
  assert.equal(daysOf(list[0]).length, 2);
});

test("charge : chaque personne a sa propre capacité", () => {
  const items: LoadItem[] = [
    { id: "t", parent_id: null, title: "t", kind: "tache", start: iso(at(7, 9)), end: iso(at(7, 16)), duration_min: 7 * 60, people: ["a", "b"] },
  ];
  const from = at(7, 0), to = at(14, 0);
  const off = [period("b", "conge", at(8, 0), at(12, 0))];
  const load = computeLoad(items, ["a", "b"], {
    from, to, hoursPerDay: 7, weekends: false,
    capacityOf: (p, wk) => personCapacity(from, to, 7, wk, null, p === "b" ? off : []),
  });
  const by = new Map(load.people.map((p) => [p.id, p]));
  assert.equal(by.get("a")!.pct, 20);
  // Congé du mardi au vendredi : il ne reste que le lundi.
  assert.equal(by.get("b")!.capacity, 7 * 60);
  assert.equal(by.get("b")!.pct, 100);
});
