import assert from "node:assert/strict";
import { test } from "node:test";
import { bucketOf, groupTasks, loadLevel, matchTeam, teamColor, TEAM_COLORS } from "../src/teamsView.ts";

const now = new Date("2026-12-08T12:00:00Z");

test("couleur d'équipe : celle choisie, sinon toujours la même pour un nom", () => {
  assert.equal(teamColor("Réseau", "#112233"), "#112233");
  assert.equal(teamColor("Réseau", "rouge"), teamColor("Réseau"));
  assert.equal(teamColor("Réseau"), teamColor("Réseau", null));
  assert.ok(TEAM_COLORS.includes(teamColor("Systèmes")));
});

test("rangement des tâches de la fiche", () => {
  assert.equal(bucketOf({ status: "termine", due_at: "2026-12-01T00:00:00Z" }, now), "terminees");
  assert.equal(bucketOf({ status: "en_cours", due_at: "2026-12-01T00:00:00Z" }, now), "en_retard");
  assert.equal(bucketOf({ status: "bloque", due_at: null }, now), "en_cours");
  assert.equal(bucketOf({ status: "a_faire", due_at: "2026-12-20T00:00:00Z" }, now), "a_venir");
  const g = groupTasks([
    { status: "termine", due_at: null, finished_at: "2026-12-02T00:00:00Z" },
    { status: "termine", due_at: null, finished_at: "2026-12-05T00:00:00Z" },
    { status: "a_faire", due_at: null },
  ], now);
  assert.deepEqual(g.terminees.map((x) => x.finished_at), ["2026-12-05T00:00:00Z", "2026-12-02T00:00:00Z"]);
  assert.equal(g.a_venir.length, 1);
});

test("niveau de charge d'un membre", () => {
  assert.equal(loadLevel({ overdue: 0, in_progress: 0, upcoming: 0 }), "libre");
  assert.equal(loadLevel({ overdue: 0, in_progress: 1, upcoming: 3 }), "normal");
  assert.equal(loadLevel({ overdue: 0, in_progress: 3, upcoming: 4 }), "charge");
  assert.equal(loadLevel({ overdue: 1, in_progress: 0, upcoming: 0 }), "retard");
});

test("recherche d'une équipe par nom, description ou manager", () => {
  const team = { name: "Réseau Lyon", description: "Switchs et routeurs", managers: ["Alice Martin"] };
  assert.ok(matchTeam(team, ""));
  assert.ok(matchTeam(team, "lyon"));
  assert.ok(matchTeam(team, "ROUTEURS"));
  assert.ok(matchTeam(team, "alice"));
  assert.ok(!matchTeam(team, "wifi"));
});
