import { strict as assert } from "node:assert";
import { test } from "node:test";
import {
  slotFreezeLabel,
  dayKey, fieldsIn, fromLocalInput, inlineRuns, insertField, monthGrid, nextVersion, riskLevel, spreadByDay, tally, toLocalInput,
} from "../src/changes.ts";

test("niveau de risque comme le serveur", () => {
  assert.equal(riskLevel(1, 3), "faible");
  assert.equal(riskLevel(2, 2), "moyen");
  assert.equal(riskLevel(3, 3), "eleve");
  assert.equal(riskLevel(3, 5), "critique");
});

test("décompte des avis", () => {
  assert.deepEqual(tally([{ decision: "approuve" }, { decision: "refuse" }], 2), { yes: 1, no: 1, label: "1 / 2" });
  assert.equal(tally([], 0).label, "0 / 1");
});

test("aller-retour des champs date et heure", () => {
  const iso = "2027-03-06T21:00:00.000Z";
  assert.equal(fromLocalInput(toLocalInput(iso)), iso);
  assert.equal(fromLocalInput(""), null);
  assert.equal(toLocalInput(null), "");
});

test("grille du mois : semaines du lundi au dimanche", () => {
  const weeks = monthGrid(2027, 2); // mars 2027 commence un lundi
  assert.equal(weeks[0][0].getDate(), 1);
  assert.equal(weeks[0][0].getDay(), 1);
  assert.equal(weeks.length, 5);
  assert.ok(weeks.every((w) => w.length === 7));
  const feb = monthGrid(2026, 1); // février 2026 : commence un dimanche
  assert.equal(feb[0][6].getDate(), 1);
  assert.equal(feb[0][0].getMonth(), 0);
});

test("créneau étalé sur les jours qu'il touche", () => {
  const night = { start: new Date(2027, 2, 6, 22).toISOString(), end: new Date(2027, 2, 7, 2).toISOString() };
  const midnight = { start: new Date(2027, 2, 8, 20).toISOString(), end: new Date(2027, 2, 9, 0).toISOString() };
  const days = spreadByDay([night, midnight]);
  assert.deepEqual([...days.keys()], ["2027-03-06", "2027-03-07", "2027-03-08"]);
  assert.equal(dayKey(new Date(2027, 0, 5)), "2027-01-05");
});

test("champs d'un texte et insertion", () => {
  assert.deepEqual(fieldsIn("{{projet.titre}} et {{ date }} puis {{projet.titre}}"), ["projet.titre", "date"]);
  const inline = insertField("Bonjour ", 8, "projet.chefs", false);
  assert.equal(inline.body, "Bonjour {{projet.chefs}}");
  const block = insertField("# Réseau\nTexte", 8, "tableau:adressage", true);
  assert.equal(block.body, "# Réseau\n\n{{tableau:adressage}}\n\nTexte");
  assert.equal(block.body.slice(0, block.cursor).endsWith("}}\n"), true);
});

test("gras, italique et code comme le serveur", () => {
  assert.deepEqual(inlineRuns("x **g** *i* `c`").map((r) => r.kind), ["", "b", "", "i", "", "c"]);
});

test("version suivante à la livraison", () => {
  assert.equal(nextVersion("0.3", false), "1.0");
  assert.equal(nextVersion("1.0", false), "1.1");
  assert.equal(nextVersion("1.4", true), "2.0");
  assert.equal(nextVersion("v2", false), "v2");
});

test("slotFreezeLabel ne répète pas « Gel »", () => {
  assert.equal(slotFreezeLabel("Gel de clôture", "Gel"), "Gel de clôture");
  assert.equal(slotFreezeLabel("Clôture comptable", "Gel"), "Gel · Clôture comptable");
  assert.equal(slotFreezeLabel("Freeze before audit", "Freeze"), "Freeze before audit");
});
