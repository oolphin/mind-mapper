// Diagrammes de gouvernance : matrice des risques, parties prenantes, SWOT, MoSCoW,
// circuit des changements ITIL et carte des dépendances applicatives.
//
// Les cinq premiers lisent les registres saisis sous le diagramme (GET /entries), MoSCoW lit la
// priorité posée sur les tâches. Même principe que diagrams.ts : on rend une scène, la vue la dessine.

import {
  buildTree, clip, type DiagramEntry, type DiagramInput, fit, leavesOf, ranks, scene, type Scene, seg, type Tone, walk,
  curveH,
} from "./diagrams.ts";
import {
  APP_KINDS, ATTITUDES, CHANGE_STEPS, CHANGE_TYPES, choiceLabel, MOSCOW, RISK_LEVELS, RISK_STATES, riskLevel, SWOT,
} from "./registers.ts";

/** Coupe un texte en deux lignes au plus, au mot près, pour une largeur donnée. */
export function wrap2(text: string, width: number, size = 11): string[] {
  const max = Math.max(4, Math.floor(width / (size * 0.58)));
  if (text.length <= max) return [text];
  const words = text.split(" ");
  let first = "";
  while (words.length && `${first} ${words[0]}`.trim().length <= max) first = `${first} ${words.shift()}`.trim();
  if (!first) return [clip(text, width, size)];
  return [first, clip(words.join(" "), width, size)];
}

const of = (input: DiagramInput, kind: string) => (input.entries ?? []).filter((e) => e.kind === kind);
const ADD_HINT = "Ajoutez des lignes dans le registre sous le diagramme.";

// --- Matrice des risques --------------------------------------------------------------------

const PROB = ["Rare", "Peu probable", "Possible", "Probable", "Quasi certain"];
const IMPACT = ["Négligeable", "Mineur", "Modéré", "Majeur", "Critique"];

/** Code court d'un risque : R1, R2… pour les menaces, O1, O2… pour les opportunités. */
export function riskCodes(risks: DiagramEntry[]): Map<string, string> {
  const out = new Map<string, string>();
  let r = 0, o = 0;
  for (const e of risks) out.set(e.id, e.category === "opportunite" ? `O${++o}` : `R${++r}`);
  return out;
}

function matriceRisques(input: DiagramInput): Scene {
  const s = scene();
  const t = input.t;
  const risks = of(input, "risque");
  if (!risks.length) return { ...s, empty: `${t("Aucun risque dans le registre.")} ${t(ADD_HINT)}` };
  const codes = riskCodes(risks);
  const C = 96, x0 = 150, y0 = 50;
  // Cases colorées selon probabilité × impact
  for (let p = 5; p >= 1; p--) {
    for (let i = 1; i <= 5; i++) {
      const x = x0 + (i - 1) * C, y = y0 + (5 - p) * C;
      s.areas.push({ id: `c-${p}-${i}`, d: `M${x},${y} h${C} v${C} h${-C} Z`, tone: `r${riskLevel(p, i)}`, title: `${t("Probabilité")} ${p} × ${t("Impact")} ${i} = ${p * i}` });
    }
    s.labels.push({ id: `p-${p}`, x: x0 - 10, y: y0 + (5 - p) * C + C / 2 - 2, text: t(PROB[p - 1]), anchor: "end", size: 11 });
    s.labels.push({ id: `pn-${p}`, x: x0 - 10, y: y0 + (5 - p) * C + C / 2 + 12, text: String(p), anchor: "end", size: 10, muted: true });
  }
  for (let i = 1; i <= 5; i++) {
    s.labels.push({ id: `i-${i}`, x: x0 + (i - 0.5) * C, y: y0 + 5 * C + 18, text: t(IMPACT[i - 1]), anchor: "middle", size: 11 });
    s.labels.push({ id: `in-${i}`, x: x0 + (i - 0.5) * C, y: y0 + 5 * C + 32, text: String(i), anchor: "middle", size: 10, muted: true });
  }
  s.labels.push({ id: "ax-p", x: 22, y: y0 + 2.5 * C, text: t("Probabilité"), anchor: "middle", size: 12, bold: true, rotate: -90 });
  s.labels.push({ id: "ax-i", x: x0 + 2.5 * C, y: y0 + 5 * C + 54, text: t("Impact"), anchor: "middle", size: 12, bold: true });
  s.labels.push({ id: "titre", x: x0, y: y0 - 20, text: t("Risques ouverts placés selon leur probabilité et leur impact"), size: 12, muted: true });

  // Pastilles dans les cases (les risques clos restent dans la liste seulement)
  const cells = new Map<string, DiagramEntry[]>();
  for (const e of risks) {
    if (e.state === "clos") continue;
    const key = `${e.score_a ?? 3}-${e.score_b ?? 3}`;
    cells.set(key, [...(cells.get(key) ?? []), e]);
  }
  const PW = 38, PH = 22, PER_ROW = 2, MAX = 6;
  for (const [key, list] of cells) {
    const [p, i] = key.split("-").map(Number);
    const cx = x0 + (i - 1) * C, cy = y0 + (5 - p) * C;
    list.slice(0, MAX).forEach((e, k) => {
      const col = k % PER_ROW, row = Math.floor(k / PER_ROW);
      s.boxes.push({
        id: `m-${e.id}`, x: cx + 8 + col * (PW + 4), y: cy + 6 + row * (PH + 6), w: PW, h: PH, shape: "pill",
        tone: e.category === "opportunite" ? "accent" : "neutral", lines: [codes.get(e.id)!],
        title: `${codes.get(e.id)} · ${e.title}`, key: e.category === "opportunite",
      });
    });
    if (list.length > MAX) s.labels.push({ id: `more-${key}`, x: cx + C - 6, y: cy + C - 6, text: `+${list.length - MAX}`, anchor: "end", size: 11, bold: true });
  }

  // Liste triée par criticité
  const lx = x0 + 5 * C + 40;
  s.labels.push({ id: "l-h", x: lx, y: y0 - 20, text: t("Registre, du plus critique au moins critique"), size: 12, bold: true });
  const sorted = [...risks].sort((a, b) => (b.score_a ?? 3) * (b.score_b ?? 3) - (a.score_a ?? 3) * (a.score_b ?? 3) || a.title.localeCompare(b.title));
  const ROWS = 22, LH = 26;
  sorted.slice(0, ROWS).forEach((e, k) => {
    const y = y0 + k * LH;
    const p = e.score_a ?? 3, i = e.score_b ?? 3, lvl = riskLevel(p, i);
    const closed = e.state === "clos";
    s.boxes.push({ id: `lc-${e.id}`, x: lx, y, w: 40, h: 20, shape: "pill", tone: closed ? "muted" : `r${lvl}`, lines: [codes.get(e.id)!], heat: closed ? undefined : 0.55, title: t(RISK_LEVELS[lvl]) });
    s.labels.push({ id: `lt-${e.id}`, x: lx + 50, y: y + 14, text: clip(e.title, 250, 12), size: 12, muted: closed });
    s.labels.push({ id: `ls-${e.id}`, x: lx + 310, y: y + 14, text: `${p} × ${i} = ${p * i}`, size: 11, muted: true });
    s.labels.push({ id: `le-${e.id}`, x: lx + 380, y: y + 14, text: clip([t(choiceLabel(RISK_STATES, e.state)), e.owner].filter(Boolean).join(" · "), 220, 11), size: 11, muted: true });
  });
  if (sorted.length > ROWS) s.labels.push({ id: "l-more", x: lx, y: y0 + ROWS * LH + 14, text: t("+ {n} autres", { n: sorted.length - ROWS }), size: 11, muted: true });
  // Légende des niveaux
  RISK_LEVELS.forEach((l, k) => {
    const x = x0 + k * 120, y = y0 + 5 * C + 72;
    s.boxes.push({ id: `lg-${k}`, x, y, w: 16, h: 16, shape: "round", tone: `r${k}` as Tone, lines: [], heat: 0.55 });
    s.labels.push({ id: `lgt-${k}`, x: x + 22, y: y + 13, text: t(l), size: 11 });
  });
  return fit(s);
}

// --- Parties prenantes ----------------------------------------------------------------------

const ATTITUDE_TONE: Record<string, Tone> = { favorable: "termine", neutre: "a_faire", reserve: "c3", opposant: "bloque" };

function partiesPrenantes(input: DiagramInput): Scene {
  const s = scene();
  const t = input.t;
  const people = of(input, "partie_prenante");
  if (!people.length) return { ...s, empty: `${t("Aucune partie prenante dans le registre.")} ${t(ADD_HINT)}` };
  const x0 = 90, y0 = 50, W = 800, H = 500, U = W / 5, V = H / 5;
  // Quarts : la limite passe entre 2 et 3 (3, 4 et 5 comptent comme « élevé »).
  const mx = x0 + 2 * U, my = y0 + 3 * V;
  const quads: [string, string, number, number, number, number, Tone][] = [
    ["Satisfaire", "Pouvoir fort, intérêt faible", x0, y0, 2 * U, 3 * V, "c3"],
    ["Gérer de près", "Pouvoir fort, intérêt fort", mx, y0, 3 * U, 3 * V, "bloque"],
    ["Surveiller", "Pouvoir faible, intérêt faible", x0, my, 2 * U, 2 * V, "a_faire"],
    ["Tenir informé", "Pouvoir faible, intérêt fort", mx, my, 3 * U, 2 * V, "c0"],
  ];
  quads.forEach(([name, sub, x, y, w, h, tone], k) => {
    s.areas.push({ id: `q-${k}`, d: `M${x},${y} h${w} v${h} h${-w} Z`, tone, heat: 0.14 });
    s.labels.push({ id: `qn-${k}`, x: x + 10, y: y + 20, text: t(name), size: 14, bold: true });
    s.labels.push({ id: `qs-${k}`, x: x + 10, y: y + 36, text: t(sub), size: 10.5, muted: true });
  });
  s.lines.push({ id: "ax-y", d: seg([x0, y0 + H], [x0, y0 - 10]), kind: "axis", arrow: true });
  s.lines.push({ id: "ax-x", d: seg([x0, y0 + H], [x0 + W + 10, y0 + H]), kind: "axis", arrow: true });
  s.labels.push({ id: "ax-p", x: 40, y: y0 + H / 2, text: t("Pouvoir"), anchor: "middle", size: 12, bold: true, rotate: -90 });
  s.labels.push({ id: "ax-i", x: x0 + W / 2, y: y0 + H + 40, text: t("Intérêt"), anchor: "middle", size: 12, bold: true });
  for (let v = 1; v <= 5; v++) {
    s.labels.push({ id: `tx-${v}`, x: x0 + (v - 0.5) * U, y: y0 + H + 18, text: String(v), anchor: "middle", size: 10, muted: true });
    s.labels.push({ id: `ty-${v}`, x: x0 - 10, y: y0 + (5.5 - v) * V + 4, text: String(v), anchor: "end", size: 10, muted: true });
  }
  // Une case par couple (pouvoir, intérêt) ; plusieurs personnes dans la même case s'empilent.
  const cells = new Map<string, DiagramEntry[]>();
  for (const e of people) {
    const key = `${e.score_a ?? 3}-${e.score_b ?? 3}`;
    cells.set(key, [...(cells.get(key) ?? []), e]);
  }
  const BW = U - 10, BH = 24, MAX = 3;
  for (const [key, list] of cells) {
    const [p, i] = key.split("-").map(Number);
    const cx = x0 + (i - 1) * U + 5, top = y0 + (5 - p) * V + (p === 5 || p === 2 ? 42 : 6);
    const room = Math.max(1, Math.min(MAX, Math.floor((y0 + (6 - p) * V - top - 4) / (BH + 4))));
    list.slice(0, room).forEach((e, k) => {
      s.boxes.push({
        id: `pp-${e.id}`, x: cx, y: top + k * (BH + 4), w: BW, h: BH, shape: "pill", tone: ATTITUDE_TONE[e.category ?? "neutre"] ?? "a_faire",
        lines: [clip(e.title, BW - 12, 11)], title: [e.title, e.owner, t(choiceLabel(ATTITUDES, e.category))].filter(Boolean).join(" · "),
      });
    });
    if (list.length > room) s.labels.push({ id: `more-${key}`, x: cx + BW, y: top + room * (BH + 4) + 10, text: `+${list.length - room}`, anchor: "end", size: 11, bold: true });
  }
  ATTITUDES.forEach((a, k) => {
    const x = x0 + k * 150, y = y0 + H + 58;
    s.boxes.push({ id: `lg-${a.id}`, x, y, w: 16, h: 16, shape: "pill", tone: ATTITUDE_TONE[a.id], lines: [] });
    s.labels.push({ id: `lgt-${a.id}`, x: x + 22, y: y + 13, text: t(a.label), size: 11 });
  });
  return fit(s);
}

// --- SWOT -----------------------------------------------------------------------------------

const SWOT_TONE: Record<string, Tone> = { forces: "c2", faiblesses: "c3", opportunites: "c0", menaces: "bloque" };
const SWOT_SUB: Record<string, string> = {
  forces: "Interne, favorable", faiblesses: "Interne, défavorable", opportunites: "Externe, favorable", menaces: "Externe, défavorable",
};

function swot(input: DiagramInput): Scene {
  const s = scene();
  const t = input.t;
  const items = of(input, "swot");
  if (!items.length) return { ...s, empty: `${t("La matrice SWOT est vide.")} ${t(ADD_HINT)}` };
  const W = 420, LH = 20, MAX = 18, x0 = 110, y0 = 60, GAP = 12;
  const by = (q: string) => items.filter((e) => (e.category ?? "forces") === q);
  const rowH = (a: string, b: string) => 56 + Math.min(MAX, Math.max(by(a).length, by(b).length, 1)) * LH + 16;
  const h1 = rowH("forces", "faiblesses"), h2 = rowH("opportunites", "menaces");
  const place: Record<string, [number, number, number]> = {
    forces: [x0, y0, h1], faiblesses: [x0 + W + GAP, y0, h1],
    opportunites: [x0, y0 + h1 + GAP, h2], menaces: [x0 + W + GAP, y0 + h1 + GAP, h2],
  };
  s.labels.push({ id: "h-pos", x: x0 + W / 2, y: y0 - 14, text: t("Favorable"), anchor: "middle", size: 12, bold: true, muted: true });
  s.labels.push({ id: "h-neg", x: x0 + W + GAP + W / 2, y: y0 - 14, text: t("Défavorable"), anchor: "middle", size: 12, bold: true, muted: true });
  s.labels.push({ id: "h-int", x: x0 - 24, y: y0 + h1 / 2, text: t("Origine interne"), anchor: "middle", size: 12, bold: true, muted: true, rotate: -90 });
  s.labels.push({ id: "h-ext", x: x0 - 24, y: y0 + h1 + GAP + h2 / 2, text: t("Origine externe"), anchor: "middle", size: 12, bold: true, muted: true, rotate: -90 });
  for (const q of SWOT) {
    const [x, y, h] = place[q.id];
    const list = by(q.id);
    s.boxes.push({ id: `q-${q.id}`, x, y, w: W, h, shape: "round", tone: SWOT_TONE[q.id], lines: [], title: t(q.label) });
    s.labels.push({ id: `qn-${q.id}`, x: x + 16, y: y + 26, text: `${t(q.label)} (${list.length})`, size: 15, bold: true });
    s.labels.push({ id: `qs-${q.id}`, x: x + 16, y: y + 44, text: t(SWOT_SUB[q.id]), size: 10.5, muted: true });
    list.slice(0, MAX).forEach((e, k) => {
      s.labels.push({ id: `it-${e.id}`, x: x + 20, y: y + 70 + k * LH, text: `• ${clip(e.title, W - 44, 12)}`, size: 12 });
    });
    if (!list.length) s.labels.push({ id: `none-${q.id}`, x: x + 20, y: y + 70, text: t("Rien de noté"), size: 12, muted: true });
    if (list.length > MAX) s.labels.push({ id: `more-${q.id}`, x: x + 20, y: y + 70 + MAX * LH, text: t("+ {n} autres", { n: list.length - MAX }), size: 11, muted: true });
  }
  return fit(s);
}

// --- MoSCoW ---------------------------------------------------------------------------------

const MOSCOW_TONE: Record<string, Tone> = { must: "bloque", should: "c3", could: "c0", wont: "muted", none: "neutral" };

function moscow(input: DiagramInput): Scene {
  const s = scene();
  const t = input.t;
  const root = buildTree(input);
  const all: { id: string; title: string; status: DiagramInput["nodes"][number]["status"]; moscow: string | null }[] = [];
  const leaves = new Set(leavesOf(root).map((l) => l.id));
  walk(root, (x) => {
    const n = x.node;
    if (!n) return;
    if (n.moscow || (leaves.has(x.id) && n.kind !== "phase")) all.push({ id: n.id, title: n.title, status: n.status, moscow: n.moscow ?? null });
  });
  if (!all.length) return { ...s, empty: t("Aucune tâche à dessiner.") };
  const cols = [...MOSCOW.map((m) => ({ id: m.id, label: m.label })), { id: "none", label: "Pas encore classées" }];
  const W = 220, GAP = 16, BH = 42, MAX = 30, x0 = 20, y0 = 20;
  cols.forEach((c, k) => {
    const x = x0 + k * (W + GAP);
    const list = all.filter((a) => (a.moscow ?? "none") === c.id);
    const [head, ...rest] = t(c.label).split(" : ");
    s.boxes.push({ id: `h-${c.id}`, x, y: y0, w: W, h: 52, shape: "round", tone: MOSCOW_TONE[c.id], heat: c.id === "none" || c.id === "wont" ? undefined : 0.3,
      lines: [`${head} (${list.length})`, rest.join(" : ")], title: t(c.label) });
    const done = list.filter((a) => a.status === "termine").length;
    if (list.length) s.labels.push({ id: `p-${c.id}`, x: x + W / 2, y: y0 + 70, text: t("{done}/{total} terminées", { done, total: list.length }), anchor: "middle", size: 11, muted: true });
    list.slice(0, MAX).forEach((a, i) => {
      s.boxes.push({ id: `t-${a.id}`, node: a.id, x, y: y0 + 82 + i * (BH + 6), w: W, h: BH, shape: "rect", tone: a.status,
        lines: [clip(a.title, W - 16, 12), input.statusLabel(a.status)], title: a.title });
    });
    if (list.length > MAX) s.labels.push({ id: `m-${c.id}`, x: x + 4, y: y0 + 82 + MAX * (BH + 6) + 12, text: t("+ {n} autres", { n: list.length - MAX }), size: 11, muted: true });
  });
  return fit(s);
}

// --- Circuit des changements ITIL -----------------------------------------------------------

const LANES = [
  { id: "demandeur", label: "Demandeur" },
  { id: "gestion", label: "Gestionnaire des changements" },
  { id: "cab", label: "CAB (comité des changements)" },
  { id: "technique", label: "Équipe technique" },
];
/** Couloir et colonne de chaque étape. */
const STEP_AT: Record<string, [lane: number, col: number]> = {
  soumis: [0, 0], evalue: [1, 1], approuve: [2, 2], planifie: [1, 3], realise: [3, 4], revu: [1, 5], clos: [1, 6], refuse: [2, 7],
};
const TYPE_TONE: Record<string, Tone> = { standard: "termine", normal: "en_cours", urgent: "bloque" };

function itil(input: DiagramInput): Scene {
  const s = scene();
  const t = input.t;
  const changes = of(input, "changement");
  const LW = 170, COL = 188, BW = 164, BH = 52, LH = 82, x0 = 20, y0 = 20;
  const gx = (c: number) => x0 + LW + 12 + c * COL;
  const gy = (l: number) => y0 + l * LH + (LH - BH) / 2;
  const width = LW + 12 + 8 * COL;
  LANES.forEach((l, k) => {
    const y = y0 + k * LH;
    s.areas.push({ id: `lane-${l.id}`, d: `M${x0},${y} h${width} v${LH} h${-width} Z`, tone: k % 2 ? "lane" : "muted" });
    s.boxes.push({ id: `ln-${l.id}`, x: x0 + 6, y: y + 10, w: LW - 12, h: LH - 20, shape: "rect", tone: "phase", lines: wrap2(t(l.label), LW - 24, 12), title: t(l.label) });
  });
  const count = (id: string) => changes.filter((c) => (c.state ?? "soumis") === id).length;
  for (const st of CHANGE_STEPS) {
    const [l, c] = STEP_AT[st.id];
    const n = count(st.id);
    s.boxes.push({ id: `st-${st.id}`, x: gx(c), y: gy(l), w: BW, h: BH, shape: st.id === "clos" || st.id === "refuse" ? "pill" : "round",
      tone: st.id === "refuse" ? "bloque" : st.id === "clos" ? "termine" : "accent", key: n > 0,
      lines: [...wrap2(t(st.label), BW - 14, 12), n === 1 ? t("1 changement") : n ? t("{n} changements", { n }) : "—"], title: t(st.label) });
  }
  // Enchaînement normal, puis les deux écarts : refus au CAB, standard pré-approuvé.
  const order = ["soumis", "evalue", "approuve", "planifie", "realise", "revu", "clos"];
  for (let k = 0; k + 1 < order.length; k++) {
    const [la, ca] = STEP_AT[order[k]], [lb, cb] = STEP_AT[order[k + 1]];
    s.lines.push({ id: `f-${k}`, d: curveH(gx(ca) + BW, gy(la) + BH / 2, gx(cb), gy(lb) + BH / 2), kind: "flow", arrow: true });
  }
  const [ar, ac] = STEP_AT.approuve, [rr, rc] = STEP_AT.refuse;
  s.lines.push({ id: "f-refus", d: seg([gx(ac) + BW, gy(ar) + BH / 2], [gx(rc), gy(rr) + BH / 2]), kind: "dep", arrow: true });
  const [sl, sc] = STEP_AT.soumis, [pl, pc] = STEP_AT.planifie;
  const yTop = y0 + 6;
  s.lines.push({ id: "f-std", d: seg([gx(sc) + BW / 2, gy(sl)], [gx(sc) + BW / 2, yTop], [gx(pc) + BW / 2, yTop], [gx(pc) + BW / 2, gy(pl)]), kind: "dep", arrow: true });
  s.labels.push({ id: "std-t", x: gx(2) + BW / 2, y: yTop + 14, text: t("Changement standard : pré-approuvé, sans passage au CAB"), anchor: "middle", size: 10.5, muted: true });

  // Les changements de l'intervention, sous l'étape où ils en sont.
  const top = y0 + LANES.length * LH + 30;
  s.labels.push({ id: "list-h", x: x0, y: top - 8, text: changes.length ? t("Changements de l'intervention") : t("Aucun changement dans le registre. Le circuit s'affiche seul ; ajoutez les demandes sous le diagramme."), size: 12, bold: !!changes.length, muted: !changes.length });
  const MAX = 12, CH = 58;
  for (const st of CHANGE_STEPS) {
    const [, c] = STEP_AT[st.id];
    const list = changes.filter((x) => (x.state ?? "soumis") === st.id);
    list.slice(0, MAX).forEach((x, i) => {
      const when = x.due_at ? input.fmtDay(x.due_at) : "";
      s.boxes.push({ id: `ch-${x.id}`, x: gx(c), y: top + 6 + i * (CH + 6), w: BW, h: CH, shape: "rect", tone: TYPE_TONE[x.category ?? "normal"] ?? "en_cours",
        lines: [...wrap2(x.title, BW - 14, 12), clip([t(choiceLabel(CHANGE_TYPES, x.category)).split(" (")[0], when].filter(Boolean).join(" · "), BW - 14, 10)],
        title: [x.title, x.owner, x.notes].filter(Boolean).join(" · "), critical: x.category === "urgent" });
    });
    if (list.length > MAX) s.labels.push({ id: `m-${st.id}`, x: gx(c), y: top + 6 + MAX * (CH + 6) + 12, text: t("+ {n} autres", { n: list.length - MAX }), size: 11, muted: true });
  }
  return fit(s);
}

// --- Carte des dépendances applicatives -----------------------------------------------------

const APP_TONE: Record<string, Tone> = { application: "c0", base: "c4", service: "c5", infra: "c7", externe: "c3" };

function carteApplicative(input: DiagramInput): Scene {
  const s = scene();
  const t = input.t;
  const apps = of(input, "application");
  if (!apps.length) return { ...s, empty: `${t("Aucune application dans le registre.")} ${t(ADD_HINT)}` };
  const ids = apps.map((a) => a.id);
  const deps = new Map(apps.map((a) => [a.id, new Set(a.links.filter((l) => ids.includes(l) && l !== a.id))]));
  // Rang = longueur de la chaîne de dépendances sous l'application ; les socles à droite.
  const rk = ranks(ids, deps);
  const max = Math.max(0, ...rk.values());
  const W = 210, H = 64, CG = 90, RG = 20, x0 = 30, y0 = 50;
  const cols: DiagramEntry[][] = [];
  for (const a of apps) (cols[max - rk.get(a.id)!] ??= []).push(a);
  const pos = new Map<string, { x: number; y: number }>();
  // Première colonne par criticité, les suivantes à hauteur moyenne de ceux qui en dépendent
  // (moins de croisements).
  const users = (id: string) => apps.filter((a) => deps.get(a.id)!.has(id) && pos.has(a.id)).map((a) => pos.get(a.id)!.y);
  const mean = (ys: number[]) => (ys.length ? ys.reduce((x, y) => x + y, 0) / ys.length : Infinity);
  cols.forEach((col, c) => {
    col.sort((a, b) => (c ? mean(users(a.id)) - mean(users(b.id)) : 0) || (b.score_a ?? 0) - (a.score_a ?? 0) || a.title.localeCompare(b.title));
    col.forEach((a, r) => pos.set(a.id, { x: x0 + c * (W + CG), y: y0 + r * (H + RG) }));
  });
  const used = new Map<string, number>();
  for (const a of apps) for (const d of deps.get(a.id)!) used.set(d, (used.get(d) ?? 0) + 1);
  for (const a of apps) {
    const p = pos.get(a.id)!;
    for (const d of deps.get(a.id)!) {
      const q = pos.get(d)!;
      // Dépendance vers la droite en principe ; une boucle repart vers la gauche.
      const fwd = q.x > p.x;
      s.lines.push({ id: `d-${a.id}-${d}`, d: fwd ? curveH(p.x + W, p.y + H / 2, q.x, q.y + H / 2) : curveH(p.x, p.y + H / 2 + 8, q.x + W, q.y + H / 2 + 8), kind: fwd ? "flow" : "dep", arrow: true });
    }
    const crit = a.score_a ?? 0;
    const sub = [t(choiceLabel(APP_KINDS, a.category)), crit ? t("criticité {n}/5", { n: crit }) : ""].filter(Boolean).join(" · ");
    const n = used.get(a.id) ?? 0;
    s.boxes.push({ id: `app-${a.id}`, x: p.x, y: p.y, w: W, h: H, shape: a.category === "base" ? "note" : a.category === "externe" ? "pill" : "round",
      tone: APP_TONE[a.category ?? "application"] ?? "c0", critical: crit >= 4,
      lines: [clip(a.title, W - 16, 12), clip(sub, W - 16, 10), ...(n ? [n === 1 ? t("1 application en dépend") : t("{n} applications en dépendent", { n })] : [])], title: [a.title, a.owner, a.notes].filter(Boolean).join(" · ") });
  }
  s.labels.push({ id: "sens", x: x0, y: y0 - 24, text: t("Chaque flèche va d'une application vers ce dont elle dépend ; bord rouge : criticité 4 ou 5."), size: 11, muted: true });
  let bottom = 0;
  for (const p of pos.values()) bottom = Math.max(bottom, p.y + H);
  APP_KINDS.forEach((k, i) => {
    const x = x0 + i * 170, y = bottom + 30;
    s.boxes.push({ id: `lg-${k.id}`, x, y, w: 16, h: 16, shape: "round", tone: APP_TONE[k.id], lines: [] });
    s.labels.push({ id: `lgt-${k.id}`, x: x + 22, y: y + 13, text: t(k.label), size: 11 });
  });
  return fit(s);
}

export const PILOTAGE_BUILDERS = {
  matrice_risques: matriceRisques,
  parties_prenantes: partiesPrenantes,
  swot,
  moscow,
  itil_changements: itil,
  carte_applicative: carteApplicative,
};

/** Phrases posées par ces dessins, pour vérifier qu'elles sont traduites. */
export const PILOTAGE_PHRASES = [
  ...PROB, ...IMPACT, ...LANES.map((l) => l.label), ...Object.values(SWOT_SUB), ADD_HINT, "Pas encore classées",
  "Satisfaire", "Gérer de près", "Surveiller", "Tenir informé",
  "Pouvoir fort, intérêt faible", "Pouvoir fort, intérêt fort", "Pouvoir faible, intérêt faible", "Pouvoir faible, intérêt fort",
];
