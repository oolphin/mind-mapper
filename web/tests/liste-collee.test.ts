import assert from "node:assert/strict";
import { test } from "node:test";
import { tableColumns, cleanLabel, duplicates, fromLines, fromTable, guessTable, parsePasted, splitDelimited } from "../src/pasteList.ts";

test("puces, numéros et cases retirés", () => {
  assert.deepEqual(cleanLabel("- Prévenir le support"), { label: "Prévenir le support", done: null });
  assert.deepEqual(cleanLabel("  • Sauvegarder   la conf "), { label: "Sauvegarder la conf", done: null });
  assert.deepEqual(cleanLabel("12) Couper le lien"), { label: "Couper le lien", done: null });
  assert.deepEqual(cleanLabel("b. Tester"), { label: "Tester", done: null });
  assert.deepEqual(cleanLabel("- [x] Brancher"), { label: "Brancher", done: true });
  assert.deepEqual(cleanLabel("[ ] Brancher"), { label: "Brancher", done: false });
  assert.deepEqual(cleanLabel("☑ Valider"), { label: "Valider", done: true });
  // Un libellé qui commence par une lettre et un point sans espace n'est pas une puce.
  assert.equal(cleanLabel("V.Lan 20 créé").label, "V.Lan 20 créé");
  assert.equal(cleanLabel("10.0.0.1 répond au ping").label, "10.0.0.1 répond au ping");
});

test("texte : une ligne = un élément, intertitres repérés", () => {
  const src = parsePasted("Avant la bascule :\n\n- Prévenir le support\r\n* [x] Sauvegarder\n## Après\n1. Tester\n");
  assert.equal(src.sheets.length, 0);
  assert.deepEqual(fromLines(src.lines), [
    { label: "Avant la bascule", done: false, blocking: false, heading: true },
    { label: "Prévenir le support", done: false, blocking: false, heading: undefined },
    { label: "Sauvegarder", done: true, blocking: false, heading: undefined },
    { label: "Après", done: false, blocking: false, heading: true },
    { label: "Tester", done: false, blocking: false, heading: undefined },
  ]);
});

test("cellules copiées depuis Excel : en-tête, colonne Fait et Bloquant devinés", () => {
  const src = parsePasted("N°\tAction\tFait\tBloquant\n1\tCâbler le switch\tx\t\n2\tTester le ping\t\toui\n");
  const rows = src.sheets[0].rows;
  const choice = guessTable(rows);
  assert.deepEqual(choice, { column: 1, header: true, doneCol: 2, blockCol: 3, table: true });
  assert.deepEqual(fromTable(rows, { ...choice, table: false }), [
    { label: "Câbler le switch", done: true, blocking: false },
    { label: "Tester le ping", done: false, blocking: true },
  ]);
});

test("tableau sans en-tête : la colonne au texte le plus long", () => {
  const rows = parsePasted("1\tSW-01\tMigrer le cœur de réseau\n2\tSW-02\tMigrer l'accès étage 2\n").sheets[0].rows;
  const choice = guessTable(rows);
  assert.equal(choice.header, false);
  assert.equal(choice.column, 2);
  assert.equal(fromTable(rows, choice).length, 2);
});

test("une seule ligne de cellules : une cellule = un élément", () => {
  const rows = parsePasted("Câbler\tTester\tValider").sheets[0].rows;
  assert.deepEqual(rows, [["Câbler"], ["Tester"], ["Valider"]]);
});

test("cellule Excel sur plusieurs lignes, guillemets", () => {
  assert.deepEqual(splitDelimited('a\t"deux\nlignes"\n"dit ""ok"""\tb\n', "\t"), [["a", "deux\nlignes"], ['dit "ok"', "b"]]);
});

test("CSV à points-virgules et tableau Markdown", () => {
  assert.deepEqual(parsePasted("Action;Fait\nCâbler;x\nTester;\n").sheets[0].rows, [["Action", "Fait"], ["Câbler", "x"], ["Tester", ""]]);
  const md = parsePasted("| Tâche | OK |\n|---|:-:|\n| Câbler | ✓ |\n| Tester | |").sheets[0].rows;
  assert.deepEqual(fromTable(md, { ...guessTable(md), table: false }), [
    { label: "Câbler", done: true, blocking: false },
    { label: "Tester", done: false, blocking: false },
  ]);
});

test("doublons : déjà présents ou répétés dans la liste", () => {
  const items = [{ label: "Sauvegarde" }, { label: "Bascule" }, { label: "  bascule " }].map((x) => ({ ...x, done: false, blocking: false }));
  assert.deepEqual(duplicates(items, ["SAUVEGARDE"]), [true, false, true]);
});

test("texte vide", () => {
  assert.deepEqual(parsePasted(" \n\n"), { sheets: [], lines: [] });
});

test("fête : seulement les check-lists qui passent à tout coché", async () => {
  const { newlyCleared } = await import("../src/pasteList.ts");
  const a = (done: boolean[]) => done.map((d) => ({ is_done: d }));
  const first = newlyCleared(null, [{ id: "x", checklist: a([true]) }]);
  assert.deepEqual(first.ids, []);
  const step = newlyCleared(new Map([["x", false], ["y", false], ["z", true]]), [
    { id: "x", checklist: a([true, true]) }, { id: "y", checklist: a([true, false]) },
    { id: "z", checklist: a([true]) }, { id: "nouvelle", checklist: a([true]) },
  ]);
  assert.deepEqual(step.ids, ["x"]);
  assert.equal(newlyCleared(step.now, [{ id: "y", checklist: [] }]).ids.length, 0);
});

test("en-tête sans mot connu (Server Name, IP) et tableau gardé", () => {
  const rows = parsePasted("Server Name\tIP\tFait\nSRV-FIC-01\t10.1.0.12\tx\nSRV-GIT-02\t10.1.0.20\t\n").sheets[0].rows;
  const choice = guessTable(rows);
  assert.equal(choice.header, true);
  assert.equal(choice.column, 0);
  assert.equal(choice.doneCol, 2);
  assert.deepEqual(tableColumns(rows, choice), { idx: [0, 1], names: ["Server Name", "IP"] });
  assert.deepEqual(fromTable(rows, choice), [
    { label: "SRV-FIC-01", done: true, blocking: false, cells: ["SRV-FIC-01", "10.1.0.12"] },
    { label: "SRV-GIT-02", done: false, blocking: false, cells: ["SRV-GIT-02", "10.1.0.20"] },
  ]);
  // Sans en-tête, les colonnes prennent la lettre du tableur ; une colonne vide est écartée.
  const plain = [["a", "", "1"], ["b", "", "2"]];
  assert.deepEqual(tableColumns(plain, { column: 0, header: false, doneCol: null, blockCol: null, table: true }).names, ["A", "C"]);
  // Une première ligne de données (avec chiffres) n'est pas prise pour un en-tête.
  assert.equal(guessTable([["SRV-01", "10.0.0.1"], ["SRV-02", "10.0.0.2"]]).header, false);
});
