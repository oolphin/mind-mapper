// Lecture de l'écriture manuscrite, entièrement dans le navigateur.
//
// 1. Les tracés sont rangés en lignes (recouvrement vertical), puis en caractères
//    (recouvrement horizontal), les points et accents étant rattachés à leur lettre.
// 2. Chaque caractère est comparé aux modèles ($P) : ceux livrés avec l'application et ceux
//    appris sur l'écriture de l'utilisateur, qui comptent davantage.
// 3. La taille et la position sur la ligne départagent les formes jumelles (o / O / 0, c / C,
//    p / P, g / 9…), les points, virgules et tirets sont reconnus à leur géométrie.
// 4. Les mots sont relus avec le vocabulaire : un mot connu proche de ce qui a été tracé est
//    préféré à une suite de lettres sans sens. Les nombres, adresses IP et dates ne sont
//    jamais « corrigés ».
//
// Limite connue : l'écriture cursive liée (toutes les lettres d'un mot d'un seul trait) n'est
// pas découpée en lettres par ce moteur ; elle reste lisible par le moteur du navigateur quand
// il existe, ou par le moteur renforcé si l'administrateur l'a activé.
import { bbox, type Box, median, type Pt, type Stroke, unionBox } from "./geometry.ts";
import { GLYPHS, SAME_SHAPE } from "./glyphs.ts";
import { type Lexicon, fold, lexicon as makeLexicon } from "./lexicon.ts";
import { type Cloud, cloud, greedyMatch } from "./pdollar.ts";

export interface Template { ch: string; cloud: Cloud; top: number; bottom: number; user: boolean }

/** Un caractère appris : ses traits, tracés entre une ligne de tête (y = 0) et la ligne de base (y = 1). */
export interface InkSample { ch: string; strokes: Pt[][] }

let builtin: Template[] | null = null;

export function builtinTemplates(): Template[] {
  if (!builtin) builtin = GLYPHS.map((g) => ({ ch: g.ch, cloud: cloud(g.strokes), top: g.top, bottom: g.bottom, user: false }));
  return builtin;
}

/** Modèles tirés des caractères appris par l'utilisateur. */
export function userTemplates(samples: readonly InkSample[]): Template[] {
  return samples.filter((s) => s.strokes.some((st) => st.length > 0)).map((s) => {
    const b = bbox(s.strokes.flat());
    return { ch: s.ch, cloud: cloud(s.strokes), top: b.y, bottom: b.y + b.h, user: true };
  });
}

export interface Candidate { ch: string; cost: number }
export interface CharGuess { box: Box; strokes: string[]; candidates: Candidate[] }
export interface WordGuess {
  text: string;
  /** Autres lectures possibles, de la plus probable à la moins probable. */
  alternatives: string[];
  /** 0 à 1 : en dessous de 0,5, le mot est signalé dans l'aperçu. */
  confidence: number;
  box: Box;
  chars: CharGuess[];
}
export interface LineGuess { text: string; words: WordGuess[]; box: Box; strokes: string[] }

export interface ReadOptions {
  templates?: Template[];
  lexicon?: Lexicon;
}

// Coût ajouté quand la taille ou la position sur la ligne ne colle pas au modèle.
const SIZE_WEIGHT = 0.9;
// Bonus des modèles appris (multiplie la distance).
const USER_BONUS = 0.82;
// Tolérance pour préférer un mot connu à la lecture lettre à lettre (par lettre).
const LEX_MARGIN = 0.35;

interface Box2 { s: Stroke; b: Box }

const boxOf = (s: Stroke): Box => bbox(s.pts);

/** Hauteur de référence d'un ensemble de tracés d'écriture. */
export function textHeight(strokes: readonly Stroke[]): number {
  const hs = strokes.map(boxOf).map((b) => Math.max(b.h, b.w * 0.35)).filter((h) => h > 0);
  return median(hs) || 1;
}

/** Range les tracés d'écriture en lignes, de haut en bas. */
export function groupLines(strokes: readonly Stroke[], h0 = textHeight(strokes)): Stroke[][] {
  const items: Box2[] = strokes.map((s) => ({ s, b: boxOf(s) }));
  const tiny = (b: Box) => Math.hypot(b.w, b.h) < 0.38 * h0;
  const main = items.filter((it) => !tiny(it.b));
  const small = items.filter((it) => tiny(it.b));
  const parent = main.map((_, i) => i);
  const find = (i: number): number => (parent[i] === i ? i : (parent[i] = find(parent[i])));
  for (let i = 0; i < main.length; i++) {
    for (let j = i + 1; j < main.length; j++) {
      // Un trait plat (barre de t, tiret) est épaissi pour pouvoir chevaucher ses voisins.
      const pad = (x: Box): Box => (x.h < 0.3 * h0 ? { ...x, y: x.y - 0.3 * h0, h: x.h + 0.6 * h0 } : x);
      const a = pad(main[i].b), b = pad(main[j].b);
      const ov = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      const minH = Math.max(Math.min(a.h, b.h), 0.3 * h0);
      const gap = Math.max(0, b.x - (a.x + a.w), a.x - (b.x + b.w));
      const dc = Math.abs(a.y + a.h / 2 - (b.y + b.h / 2));
      if ((ov >= 0.45 * minH && gap < 3.2 * h0 && dc < 0.8 * Math.max(a.h, b.h, h0))
        || (ov > -0.2 * h0 && gap < 0.2 * h0 && touches([main[i]], main[j], 0.12 * h0))) parent[find(i)] = find(j);
    }
  }
  const groups = new Map<number, Box2[]>();
  main.forEach((it, i) => {
    const r = find(i);
    if (!groups.has(r)) groups.set(r, []);
    groups.get(r)!.push(it);
  });
  const lines = [...groups.values()].map((g) => ({ items: g, box: unionBox(g.map((x) => x.b)) }));
  // Points, accents, virgules : rattachés à la ligne la plus proche.
  for (const it of small) {
    const c = { x: it.b.x + it.b.w / 2, y: it.b.y + it.b.h / 2 };
    let best = -1, bestD = Infinity;
    lines.forEach((l, i) => {
      const lh = Math.max(l.box.h, h0);
      const dy = c.y < l.box.y - 0.9 * lh ? Infinity : c.y > l.box.y + l.box.h + 0.6 * lh ? Infinity
        : Math.max(0, l.box.y - c.y, c.y - (l.box.y + l.box.h));
      const dx = Math.max(0, l.box.x - c.x, c.x - (l.box.x + l.box.w));
      const d = dy + dx * 0.5;
      if (dx < 2 * h0 && d < bestD) { bestD = d; best = i; }
    });
    if (best >= 0) { lines[best].items.push(it); lines[best].box = unionBox([lines[best].box, it.b]); }
    else lines.push({ items: [it], box: it.b });
  }
  return lines.sort((a, b) => a.box.y - b.box.y || a.box.x - b.box.x).map((l) => l.items.map((x) => x.s));
}

interface Cluster { items: Box2[]; box: Box }

/** Découpe une ligne en caractères. */
export function segmentChars(line: readonly Stroke[]): Cluster[] {
  const items: Box2[] = line.map((s) => ({ s, b: boxOf(s) }));
  const h0 = median(items.map((it) => it.b.h).filter((h) => h > 0)) || 1;
  const tiny = (b: Box) => Math.hypot(b.w, b.h) < 0.33 * h0;
  const main = items.filter((it) => !tiny(it.b)).sort((a, b) => a.b.x + a.b.w / 2 - (b.b.x + b.b.w / 2));
  const small = items.filter((it) => tiny(it.b));
  const out: Cluster[] = [];
  for (const it of main) {
    const last = out[out.length - 1];
    if (last) {
      // Les traits presque verticaux (barre de H, de D…) sont un peu élargis.
      const e = 0.04 * h0;
      const ov = Math.min(last.box.x + last.box.w, it.b.x + it.b.w) - Math.max(last.box.x, it.b.x) + 2 * e;
      const narrow = Math.min(last.box.w, it.b.w) + 2 * e;
      if (ov >= 0.42 * narrow || (ov > -0.15 * h0 && touches(last.items, it, 0.11 * h0))) {
        last.items.push(it);
        last.box = unionBox([last.box, it.b]);
        continue;
      }
    }
    out.push({ items: [it], box: it.b });
  }
  // Une barre de « t » ou de « T » à cheval sur deux lettres : rattachée à celle qu'elle recouvre le plus.
  for (const it of small) {
    const cx = it.b.x + it.b.w / 2;
    let best: Cluster | null = null, bestOv = 0;
    for (const c of out) {
      const above = it.b.y + it.b.h <= c.box.y + 0.35 * c.box.h;
      const ov = Math.min(c.box.x + c.box.w + 0.15 * h0, cx) - Math.max(c.box.x - 0.15 * h0, cx);
      if (above && ov >= 0 && c.box.w + 1 > bestOv) { best = c; bestOv = c.box.w + 1; }
    }
    if (best) { best.items.push(it); best.box = unionBox([best.box, it.b]); }
    else out.push({ items: [it], box: it.b });
  }
  return out.sort((a, b) => a.box.x - b.box.x);
}

/** Le tracé touche-t-il (à tol près) l'un des tracés du caractère ? */
function touches(items: readonly Box2[], it: Box2, tol: number): boolean {
  const t2 = tol * tol;
  for (const o of items) {
    if (it.b.x > o.b.x + o.b.w + tol || o.b.x > it.b.x + it.b.w + tol || it.b.y > o.b.y + o.b.h + tol || o.b.y > it.b.y + it.b.h + tol) continue;
    for (const p of it.s.pts) for (const q of o.s.pts) {
      const dx = p.x - q.x, dy = p.y - q.y;
      if (dx * dx + dy * dy <= t2) return true;
    }
  }
  return false;
}

interface LineMetrics { base: number; unit: number; mixed: boolean; medH: number; split: number }

function metrics(clusters: readonly Cluster[]): LineMetrics {
  const big = clusters.filter((c) => c.box.h > 0);
  const medH = median(big.map((c) => c.box.h)) || 1;
  const base = median(big.map((c) => c.box.y + c.box.h));
  // Hauteur au-dessus de la ligne de base : les jambages (g, p, y) ne faussent pas la mesure.
  const hs = big.map((c) => base - c.box.y).filter((h) => h > 0).sort((a, b) => a - b);
  const lo = hs[Math.floor(hs.length * 0.2)] ?? medH, hi = hs[Math.min(hs.length - 1, Math.floor(hs.length * 0.9))] ?? medH;
  const mixed = hs.length >= 3 && hi / Math.max(lo, 1e-6) > 1.3;
  return { base, unit: mixed ? hi : medH, mixed, medH, split: (lo + hi) / 2 };
}

const DIGITS = "0123456789";
/** Lettres jumelles dont la minuscule ne dépasse pas le haut des minuscules : la taille tranche. */
const SIZE_CASE = new Set(["c", "o", "s", "v", "w", "x", "z", "u", "m", "n"]);
const PUNCT_ONLY = new Set([".", ",", "-", "_", ":", "'", "/"]);

/** Ponctuation reconnue à sa forme et à sa place sur la ligne, ou null. */
function punctuation(c: Cluster, m: LineMetrics): string | null {
  const b = c.box;
  const small = Math.max(b.w, b.h) < 0.3 * m.medH;
  if (c.items.length === 2 && Math.max(b.w, b.h * 0.5) < 0.3 * m.medH) {
    const [p, q] = c.items.map((x) => x.b);
    if (Math.max(p.w, p.h, q.w, q.h) < 0.25 * m.medH && Math.abs(p.y - q.y) > 0.25 * m.medH) return ":";
  }
  if (small) {
    if (b.y > m.base - 0.35 * m.medH) return b.y + b.h > m.base + 0.15 * m.medH ? "," : ".";
    if (b.y + b.h < m.base - 0.6 * m.medH) return "'";
    return ".";
  }
  if (c.items.length === 1 && b.w > 2.2 * b.h && b.h < 0.3 * m.medH) {
    return b.y > m.base - 0.18 * m.medH ? "_" : "-";
  }
  return null;
}

/** Candidats pour un caractère, triés du plus probable au moins probable. */
function guessChar(c: Cluster, m: LineMetrics, templates: readonly Template[]): Candidate[] {
  const p = punctuation(c, m);
  if (p) return [{ ch: p, cost: 0.2 }];
  const cl = cloud(c.items.map((it) => it.s.pts));
  const best = new Map<string, number>();
  // Position mesurée dans le repère de ligne (0 = haut des majuscules, 1 = ligne de base).
  const top = (c.box.y - (m.base - m.unit)) / m.unit;
  const bottom = (c.box.y + c.box.h - (m.base - m.unit)) / m.unit;
  const descends = c.box.y + c.box.h > m.base + 0.22 * m.medH;
  for (const tpl of templates) {
    let d = greedyMatch(cl, tpl.cloud, (best.get(tpl.ch) ?? Infinity) / (tpl.user ? USER_BONUS : 1) + 3);
    if (tpl.user) d *= USER_BONUS;
    if (m.mixed) d += SIZE_WEIGHT * (Math.abs(top - tpl.top) * 0.8 + Math.abs(Math.min(bottom, 1.4) - tpl.bottom) * 0.6);
    const tplDesc = tpl.bottom > 1.15;
    if (descends !== tplDesc) d += 0.45;
    if (d < (best.get(tpl.ch) ?? Infinity)) best.set(tpl.ch, d);
  }
  return [...best].map(([ch, cost]) => ({ ch, cost })).sort((a, b) => a.cost - b.cost).slice(0, 8);
}

/** Choisit la casse des lettres jumelles (o/O, c/C…) d'après les autres lettres du mot. */
function caseOf(chars: readonly CharGuess[], m: LineMetrics): string[] {
  const picks = chars.map((c) => c.candidates[0]?.ch ?? "?");
  const upper = picks.filter((ch) => /\p{Lu}/u.test(ch) && !SAME_SHAPE.has(ch.toLowerCase())).length;
  const lower = picks.filter((ch) => /\p{Ll}/u.test(ch) && !SAME_SHAPE.has(ch)).length;
  return picks.map((ch, i) => {
    const low = ch.toLowerCase();
    if (!SAME_SHAPE.has(low)) return ch;
    if (low === "p" || low === "y") {
      const b = chars[i].box;
      return b.y + b.h > m.base + 0.22 * m.medH ? low : low.toUpperCase();
    }
    if (m.mixed && SIZE_CASE.has(low)) {
      return m.base - chars[i].box.y < m.split ? low : low.toUpperCase();
    }
    if (upper > lower) return low.toUpperCase();
    if (lower > upper) return low;
    return ch;
  });
}

/** Coût d'une lettre du vocabulaire pour un caractère tracé (casse et accents tolérés). */
function letterCost(c: CharGuess, letter: string): number {
  const f = fold(letter);
  let best = Infinity;
  for (const cand of c.candidates) {
    const k = fold(cand.ch);
    const extra = k === f ? (cand.ch.toLowerCase() === letter.toLowerCase() ? 0 : 0.15) : sameDigit(k, f) ? 0.35 : Infinity;
    best = Math.min(best, cand.cost + extra);
  }
  const worst = c.candidates[c.candidates.length - 1]?.cost ?? 3;
  return Number.isFinite(best) ? best : worst + 0.9;
}

/** Formes que l'on confond entre lettres et chiffres. */
function sameDigit(a: string, b: string): boolean {
  const pairs = ["o0", "l1", "i1", "s5", "z2", "b8", "g9", "q9", "t7"];
  return pairs.some((p) => (p[0] === a && p[1] === b) || (p[0] === b && p[1] === a));
}

const DEL = 2.4, INS = 2.4;

/** Alignement d'un mot du vocabulaire sur les caractères tracés (distance d'édition pondérée). */
function wordCost(chars: readonly CharGuess[], word: string): number {
  const letters = [...word];
  const n = chars.length, k = letters.length;
  let prev = new Array(k + 1).fill(0).map((_, j) => j * INS);
  for (let i = 1; i <= n; i++) {
    const cur = new Array(k + 1).fill(0);
    cur[0] = prev[0] + DEL;
    for (let j = 1; j <= k; j++) {
      cur[j] = Math.min(prev[j - 1] + letterCost(chars[i - 1], letters[j - 1]), prev[j] + DEL, cur[j - 1] + INS);
    }
    prev = cur;
  }
  return prev[k];
}

function readWord(chars: CharGuess[], m: LineMetrics, lex: Lexicon): WordGuess {
  const box = unionBox(chars.map((c) => c.box));
  const letters = caseOf(chars, m);
  let raw = letters.join("");
  const rawCost = chars.reduce((s, c) => s + (c.candidates[0]?.cost ?? 3), 0);
  // Nombre, adresse, date : on garde les chiffres et on ne passe pas par le vocabulaire.
  const digitish = chars.filter((c) => {
    const d = c.candidates.find((x) => DIGITS.includes(x.ch));
    return PUNCT_ONLY.has(c.candidates[0]?.ch) || (d && d.cost <= c.candidates[0].cost + 0.35);
  }).length;
  if (chars.length >= 2 && digitish >= Math.ceil(chars.length * 0.7)) {
    raw = chars.map((c) => {
      if (PUNCT_ONLY.has(c.candidates[0].ch)) return c.candidates[0].ch;
      const d = c.candidates.find((x) => DIGITS.includes(x.ch));
      return d && d.cost <= c.candidates[0].cost + 0.6 ? d.ch : c.candidates[0].ch;
    }).join("");
    return { text: raw, alternatives: [letters.join("")].filter((a) => a !== raw), confidence: confidence(rawCost, chars.length), box, chars };
  }
  const n = chars.length;
  const scored: { w: string; cost: number }[] = [];
  for (let len = Math.max(1, n - 1); len <= n + 1; len++) {
    for (const w of lex.byLength.get(len) ?? []) {
      const cost = wordCost(chars, w);
      if (cost < rawCost + LEX_MARGIN * n + 1.2) scored.push({ w, cost });
    }
  }
  scored.sort((a, b) => a.cost - b.cost);
  const alts: string[] = [];
  let text = raw, cost = rawCost;
  const best = scored[0];
  if (best && best.cost <= rawCost + LEX_MARGIN * n) {
    text = withCase(best.w, letters);
    cost = best.cost;
  }
  for (const s of scored) {
    const v = withCase(s.w, letters);
    if (v !== text && !alts.includes(v)) alts.push(v);
    if (alts.length >= 3) break;
  }
  if (raw !== text && !alts.includes(raw)) alts.push(raw);
  // Écart avec la deuxième lecture : petit écart = lecture incertaine.
  const second = scored.find((s) => withCase(s.w, letters) !== text);
  const margin = second ? (second.cost - cost) / n : 1;
  const conf = Math.min(confidence(cost, n), 0.45 + Math.min(margin, 1) * 0.6);
  return { text, alternatives: alts.slice(0, 4), confidence: conf, box, chars };
}

function confidence(cost: number, n: number): number {
  const per = cost / Math.max(n, 1);
  return Math.max(0, Math.min(1, 1.25 - per * 0.45));
}

/** Recopie la casse tracée sur un mot du vocabulaire (sigles gardés en majuscules). */
function withCase(word: string, traced: readonly string[]): string {
  if (word.length > 1 && word === word.toUpperCase() && /\p{L}/u.test(word)) return word;
  const chars = [...word];
  // Même longueur : chaque lettre prend la casse tracée à sa place.
  if (chars.length === traced.length) {
    return chars.map((c, i) => (/\p{Lu}/u.test(traced[i]) ? c.toUpperCase() : /\p{Ll}/u.test(traced[i]) ? c.toLowerCase() : c)).join("");
  }
  const letters = traced.filter((c) => /\p{L}/u.test(c));
  const ups = letters.filter((c) => /\p{Lu}/u.test(c)).length;
  if (letters.length > 1 && ups >= letters.length * 0.7) return word.toUpperCase();
  const low = word.toLowerCase();
  if (letters.length && /\p{Lu}/u.test(letters[0])) return low.charAt(0).toUpperCase() + low.slice(1);
  return low;
}

/** Lit une ligne de tracés. */
export function readLine(line: readonly Stroke[], opts: ReadOptions = {}): LineGuess {
  const templates = opts.templates ?? builtinTemplates();
  const lex = opts.lexicon ?? makeLexicon();
  const clusters = segmentChars(line);
  const box = unionBox(line.map(boxOf));
  const ids = line.map((s) => s.id);
  if (!clusters.length) return { text: "", words: [], box, strokes: ids };
  const m = metrics(clusters);
  const chars: CharGuess[] = clusters.map((c) => ({
    box: c.box, strokes: c.items.map((x) => x.s.id), candidates: guessChar(c, m, templates),
  }));
  // Espaces : un écart nettement plus grand que l'écart habituel entre deux lettres.
  const gaps = chars.slice(1).map((c, i) => c.box.x - (chars[i].box.x + chars[i].box.w));
  const medGap = median(gaps.filter((g) => g > 0));
  const space = Math.max(0.42 * m.medH, Math.min(0.95 * m.medH, 2.3 * medGap));
  const words: CharGuess[][] = [[chars[0]]];
  gaps.forEach((g, i) => {
    if (g > space) words.push([]);
    words[words.length - 1].push(chars[i + 1]);
  });
  const read = words.map((w) => readWord(w, m, lex));
  return { text: read.map((w) => w.text).join(" "), words: read, box, strokes: ids };
}

/** Lit un bloc de texte : une chaîne par ligne. */
export function readText(strokes: readonly Stroke[], opts: ReadOptions = {}): LineGuess[] {
  return groupLines(strokes).map((l) => readLine(l, opts));
}
