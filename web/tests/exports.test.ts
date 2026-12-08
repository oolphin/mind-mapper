// Ce que les vues envoient au serveur pour un export de pilotage.
import assert from "node:assert/strict";
import { test } from "node:test";
import { exportBody, exportColumns, LIST_TO_EXPORT, TREE_TO_EXPORT, uniqueIds } from "../src/exportScope.ts";

test("colonnes de l'arbre : le N° avant le nom, puis l'ordre de l'écran", () => {
  assert.deepEqual(
    exportColumns(["prio", "id", "pct", "personnes"], TREE_TO_EXPORT, ["title", "kind"]),
    ["n", "wbs", "title", "kind", "priority", "pct", "assignees"],
  );
  // Sans N°, le nom reste en tête
  assert.deepEqual(exportColumns(["statut"], TREE_TO_EXPORT), ["title", "status"]);
});

test("colonnes de la liste : la phase suit le nom, pas de doublon", () => {
  assert.deepEqual(
    exportColumns(["personnes", "echeance", "personnes"], LIST_TO_EXPORT, ["title", "phase"]),
    ["title", "phase", "assignees", "due"],
  );
  // Une colonne inconnue est ignorée
  assert.deepEqual(exportColumns(["inconnue"], LIST_TO_EXPORT), ["title"]);
});

test("corps de la requête : tout ou seulement ce qui est affiché", () => {
  const scope = { view: "liste" as const, ids: ["b", "a"], columns: ["title"], filtered: true };
  assert.deepEqual(exportBody(scope, true), { view: "liste", ids: ["b", "a"], columns: ["title"] });
  assert.deepEqual(exportBody(scope, false), { view: "liste", columns: ["title"] });
  assert.deepEqual(exportBody(null, true), {});
  assert.deepEqual(exportBody({ view: "carte", filtered: false }, true), { view: "carte" });
});

test("une tâche affichée sous deux intervenants n'est exportée qu'une fois", () => {
  assert.deepEqual(uniqueIds(["a", "b", "a", "c", "b"]), ["a", "b", "c"]);
});
