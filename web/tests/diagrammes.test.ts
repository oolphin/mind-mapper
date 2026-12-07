import assert from "node:assert/strict";
import { test } from "node:test";
import {
  buildDiagram, clip, DIAGRAM_KINDS, type DiagramInput, type DiagramNode, fmtMin, isDiagramKind, leafPreds, ranks, squarify,
} from "../src/diagrams.ts";

const n = (id: string, parent: string | null, position = 0, extra: Partial<DiagramNode> = {}): DiagramNode => ({
  id, parent_id: parent, position, kind: parent ? "tache" : "phase", title: id, status: "a_faire",
  due_at: null, start_at: null, is_key_point: false, assignees: [], duration_min: null, ...extra,
});

// Deux phases : Préparer (Inventaire, Commande), Basculer (Couper > Débrancher, Rallumer, jalon Go)
const nodes = [
  n("Préparer", null, 0), n("Basculer", null, 1),
  n("Inventaire", "Préparer", 0, { status: "termine", assignees: [{ user_id: "ana", is_lead: true }], duration_min: 120 }),
  n("Commande", "Préparer", 1, { status: "en_cours", assignees: [{ user_id: "bob", is_lead: false }], due_at: "2027-03-10T17:00:00Z" }),
  n("Couper", "Basculer", 0),
  n("Débrancher", "Couper", 0, { status: "bloque", assignees: [{ user_id: "bob", is_lead: true }, { user_id: "ana", is_lead: false }] }),
  n("Rallumer", "Basculer", 1, { assignees: [{ user_id: "ana", is_lead: true }] }),
  n("Go", "Basculer", 2, { kind: "jalon", is_key_point: true, due_at: "2027-03-12T22:00:00Z" }),
];
const deps = [{ node_id: "Basculer", depends_on_id: "Préparer" }, { node_id: "Rallumer", depends_on_id: "Débrancher" }];
const t0 = Date.parse("2027-03-12T20:00:00Z");
const at = (min: number) => new Date(t0 + min * 60000).toISOString();
const schedule = [
  { id: "Inventaire", start: at(0), end: at(120), duration_min: 120, slack_min: 0, critical: true },
  { id: "Commande", start: at(0), end: at(60), duration_min: 60, slack_min: 60, critical: false },
  { id: "Débrancher", start: at(120), end: at(180), duration_min: 60, slack_min: 0, critical: true },
  { id: "Rallumer", start: at(180), end: at(240), duration_min: 60, slack_min: 0, critical: true },
  { id: "Go", start: at(120), end: at(120), duration_min: 0, slack_min: 120, critical: false },
];
const input = (extra: Partial<DiagramInput> = {}): DiagramInput => ({
  nodes, deps, title: "DC27 · Déménagement", nameOf: (id) => ({ ana: "Ana", bob: "Bob" })[id] ?? "?",
  schedule, t: (fr, vars) => (vars ? fr.replace(/\{(\w+)\}/g, (_m, k: string) => String(vars[k])) : fr),
  statusLabel: (s) => s, fmtTime: (iso) => iso.slice(11, 16), fmtDay: (iso) => iso.slice(0, 10),
  now: t0 + 150 * 60000,
  actuals: [
    { node_id: "Inventaire", started_at: at(0), finished_at: at(140) },
    { node_id: "Commande", started_at: at(10), finished_at: null },
  ],
  plans: [{ id: "p1", label: "Serveurs", new_cidr: "10.20.0.0/24", old_cidr: "192.168.1.0/24", new_vlan: 20, old_vlan: 10, new_gateway: "10.20.0.1" }],
  mappings: [{ id: "m1", hostname: "srv-ad01", kind: "serveur", subnet_plan_id: "p1", old_ip: "192.168.1.10", new_ip: "10.20.0.10", status: "valide" }],
  ...extra,
});

const finite = (v: number) => Number.isFinite(v);

test("chaque type de diagramme se dessine sans valeur impossible, dans les limites de la scène", () => {
  for (const kind of DIAGRAM_KINDS) {
    const s = buildDiagram(kind, input());
    assert.equal(s.empty, undefined, `${kind} : ${s.empty}`);
    assert.ok(s.w > 0 && s.h > 0, `${kind} : taille nulle`);
    assert.ok(s.boxes.length + s.areas.length + s.lines.length > 0, `${kind} : rien de dessiné`);
    for (const b of s.boxes) {
      assert.ok([b.x, b.y, b.w, b.h].every(finite), `${kind} : boîte ${b.id} mal placée`);
      assert.ok(b.x >= -1 && b.y >= -1 && b.x + b.w <= s.w + 1 && b.y + b.h <= s.h + 1, `${kind} : boîte ${b.id} hors de la scène`);
    }
    for (const l of [...s.lines, ...s.areas]) assert.ok(!/NaN|Infinity|undefined/.test(l.d), `${kind} : tracé ${l.id} invalide`);
    for (const group of [s.boxes, s.lines, s.areas, s.labels] as { id: string }[][]) {
      const seen = new Set<string>();
      for (const x of group) { assert.ok(!seen.has(x.id), `${kind} : identifiant ${x.id} en double`); seen.add(x.id); }
    }
  }
});

test("une carte vide donne un message au lieu d'un dessin", () => {
  for (const kind of DIAGRAM_KINDS) {
    if (kind === "topologie" || kind === "etats" || kind === "cycle_v") continue;
    const s = buildDiagram(kind, input({ nodes: [], deps: [] }));
    assert.ok(s.empty, `${kind} devrait être vide`);
  }
  assert.ok(buildDiagram("topologie", input({ plans: [] })).empty);
  assert.ok(buildDiagram("pert", input({ schedule: null })).empty);
  assert.ok(buildDiagram("precedences", input({ deps: [] })).empty);
  assert.ok(buildDiagram("raci", input({ nodes: nodes.map((x) => ({ ...x, assignees: [] })) })).empty);
});

test("les boîtes renvoient vers la tâche de la carte", () => {
  const s = buildDiagram("organigramme", input());
  const linked = new Set(s.boxes.map((b) => b.node).filter(Boolean));
  for (const x of nodes) assert.ok(linked.has(x.id), `${x.id} absente de l'organigramme`);
  assert.equal(s.boxes.find((b) => b.node === "Débrancher")!.lines[1], "2.1.1");
});

test("le filtre garde la tâche trouvée et ses parents", () => {
  const s = buildDiagram("arbre", input({ filter: { text: "rallumer", person: "", hideDone: false } }));
  assert.deepEqual(s.boxes.map((b) => b.node).filter(Boolean).sort(), ["Basculer", "Rallumer"]);
});

test("précédences : une dépendance de phase vaut pour ses tâches, sans liens redondants", () => {
  const p = leafPreds(nodes, deps);
  assert.deepEqual([...p.get("Débrancher")!].sort(), ["Commande", "Inventaire"]);
  // Rallumer attend Débrancher, qui attend déjà la phase Préparer : seul Débrancher reste.
  assert.deepEqual([...p.get("Rallumer")!], ["Débrancher"]);
  const r = ranks([...p.keys()], p);
  assert.equal(r.get("Inventaire"), 0);
  assert.equal(r.get("Débrancher"), 1);
  assert.equal(r.get("Rallumer"), 2);
});

test("une boucle de dépendances ne bloque pas le calcul des rangs", () => {
  const loop = new Map([["a", new Set(["b"])], ["b", new Set(["a"])]]);
  const r = ranks(["a", "b"], loop);
  assert.ok(finite(r.get("a")!) && finite(r.get("b")!));
});

test("PERT : chemin critique et dates au plus tôt", () => {
  const s = buildDiagram("pert", input());
  const box = s.boxes.find((b) => b.id === "Rallumer")!;
  assert.ok(box.critical);
  assert.ok(buildDiagram("organigramme", input()).boxes.find((b) => b.node === "Go")!.key);
  assert.equal(box.lines[1], "23:00 → 00:00");
  assert.ok(s.lines.some((l) => l.id === "e-Débrancher-Rallumer" && l.kind === "crit"));
  assert.ok(s.boxes.find((b) => b.id === "Commande")!.lines[2].includes("marge 1h"));
});

test("couloirs : une bande par personne, la tâche suit son responsable", () => {
  const s = buildDiagram("couloirs", input());
  assert.deepEqual(s.labels.map((l) => l.text), ["Ana", "Bob", "Sans personne"]);
  const bob = s.areas.find((a) => a.id === "lane-bob")!;
  const y = s.boxes.find((b) => b.id === "Débrancher")!.y;
  const [, top] = bob.d.match(/^M[\d.]+,([\d.]+)/)!.map(Number);
  assert.ok(y > top);
});

test("matrice d'affectation : R pour le responsable, P pour les autres", () => {
  const s = buildDiagram("raci", input());
  assert.equal(s.boxes.find((b) => b.id === "x-Débrancher-bob")!.lines[0], "R");
  assert.equal(s.boxes.find((b) => b.id === "x-Débrancher-ana")!.lines[0], "P");
  assert.equal(s.boxes.find((b) => b.id === "x-Rallumer-bob"), undefined);
});

test("anneau : les parts font le tour, le centre donne le taux de tâches finies", () => {
  const s = buildDiagram("anneau", input());
  assert.equal(s.areas.length, 4);
  assert.equal(s.labels.find((l) => l.id === "c1")!.text, "20 %");
});

test("squarify : les surfaces suivent les valeurs et couvrent le rectangle", () => {
  const r = squarify([6, 6, 4, 3, 2, 2, 1], 0, 0, 600, 400);
  const area = r.reduce((a, b) => a + b.w * b.h, 0);
  assert.ok(Math.abs(area - 600 * 400) < 1);
  assert.ok(Math.abs(r[0].w * r[0].h - (6 / 24) * 240000) < 1);
  for (const b of r) assert.ok(b.x >= -0.01 && b.y >= -0.01 && b.x + b.w <= 600.01 && b.y + b.h <= 400.01);
});

test("petits utilitaires", () => {
  assert.equal(clip("Bascule complète du cœur de réseau", 80), "Bascule co…");
  assert.equal(clip("Court", 80), "Court");
  assert.equal(fmtMin(90), "1h30");
  assert.equal(fmtMin(45), "45min");
  assert.equal(fmtMin(1500), "1j1h");
  assert.ok(isDiagramKind("ishikawa"));
  assert.ok(!isDiagramKind("camembert"));
});

test("chaque nom du catalogue a sa traduction anglaise", async () => {
  const { EN } = await import("../src/en.ts");
  const { DIAGRAMS, FAMILY_LABEL } = await import("../src/diagrams.ts");
  for (const k of [...DIAGRAMS.flatMap((d) => [d.label, d.aka, d.tip]), ...Object.values(FAMILY_LABEL)]) {
    assert.ok(k in EN, `pas de traduction pour « ${k} »`);
  }
});

test("Gantt prévu / réel : écart à l'arrivée et tâche pas commencée", () => {
  const s = buildDiagram("gantt_reel", input());
  // Inventaire : prévu jusqu'à 22:00, fini à 22:20
  assert.equal(s.labels.find((l) => l.id === "gap-Inventaire")!.text, "+20min");
  // Le jalon Go était prévu à 22:00, il est 22:30 et il est encore à faire : signalé
  assert.ok(s.labels.some((l) => l.id === "nd-Go"));
  // Commande commencée, pas finie : barre réelle jusqu'à maintenant
  assert.ok(s.boxes.some((b) => b.id === "r-Commande"));
});

test("valeur acquise : VP, VA et CR à un instant donné", async () => {
  const s = buildDiagram("courbe_s", input());
  // À 22:30 : VP = 120 (Inventaire) + 60 (Commande) + 30 (moitié de Débrancher) = 210 ; VA = 120 (Inventaire finie)
  // CR = 140 (Inventaire) + 140 (Commande, en cours depuis 20:10) + 30 (Débrancher, bloquée, début estimé à 22:00) = 310
  assert.equal(s.labels.find((l) => l.id === "spi")!.text.endsWith("0.57"), true);
  assert.equal(s.labels.find((l) => l.id === "cpi")!.text.endsWith("0.39"), true);
});

test("Gantt par personne : deux tâches en même temps sont signalées", () => {
  const s = buildDiagram("gantt_personnes", input());
  // Ana a Inventaire (20:00-22:00) et Go (22:00, jalon) : pas de chevauchement réel
  assert.ok(!s.boxes.find((b) => b.id === "ana-Inventaire")!.critical);
  const busy = buildDiagram("gantt_personnes", input({ nodes: nodes.map((x) => (x.id === "Commande" ? { ...x, assignees: [{ user_id: "ana", is_lead: true }] } : x)) }));
  assert.ok(busy.boxes.find((b) => b.id === "ana-Commande")!.critical);
});

test("Eisenhower : un point clé proche de son échéance est urgent et important", () => {
  const s = buildDiagram("eisenhower", input());
  assert.ok(s.boxes.some((b) => b.id === "faire-Go"));
});

test("flux cumulés : vide tant que rien n'a commencé", () => {
  assert.ok(buildDiagram("flux_cumules", input({ actuals: [], nodes: nodes.map((x) => ({ ...x, status: "a_faire" })) })).empty);
});
