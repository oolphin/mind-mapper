// Analyse d'un dessin à main levée : ce que l'utilisateur a voulu dire.
//
// Le dessin est découpé en :
// - formes (rectangle, bulle, losange, triangle), d'un trait ou de plusieurs traits recollés ;
// - tableaux (grille de traits horizontaux et verticaux qui se croisent), avec le texte de
//   chaque case ;
// - connecteurs (traits, flèches, traits courbes ou coudés) qui relient deux formes, deux
//   textes, ou une forme et une tuile déjà présente sur la carte ;
// - texte manuscrit, rangé en lignes puis en blocs ;
// - traits restants, que l'on peut garder tels quels comme annotation.
//
// Le résultat est une proposition : l'aperçu la montre, l'utilisateur la corrige, puis elle
// est appliquée à la carte. Rien n'est écrit ici.
import {
  type Box, bbox, center, contains, coverage, diag, dist, distToBox, inflate, intersect, lineAngle, median, type Pt,
  type Stroke, unionBox,
} from "./geometry.ts";
import { groupLines, type LineGuess, readLine, type ReadOptions, textHeight } from "./handwriting.ts";
import { classify, type ClosedKind, closedShape, features, type Head, type Shape } from "./shapes.ts";

export type ItemKind = "phase" | "tache" | "jalon" | "note" | "tableau";

/** Ce qu'une proposition peut viser : un élément du dessin, ou une tuile existante (« tile:<id> »). */
export type Ref = string;

export interface Item {
  id: string;
  /** Forme tracée autour du texte ; text = texte seul. */
  shape: ClosedKind | "text" | "table";
  box: Box;
  kind: ItemKind;
  title: string;
  /** Lignes suivantes, devenues points de check-list. */
  checklist: string[];
  /** Lecture ligne à ligne, pour proposer les autres lectures dans l'aperçu. */
  lines: LineGuess[];
  strokes: string[];
  /** Strokes d'écriture seulement (relus par un autre moteur si besoin). */
  textStrokes: string[];
  /** Le plus faible indice de confiance de l'écriture lue (1 s'il n'y a pas de texte). */
  confidence: number;
  parent: Ref | null;
  /** Tableau : lignes de cases, la première étant les en-têtes si header. */
  table?: { rows: string[][]; header: boolean; cells: string[][][] };
  keyPoint?: boolean;
}

export type LinkKind = "parent" | "dep" | "none";
export interface Link { id: string; from: Ref; to: Ref; kind: LinkKind; arrow: boolean; strokes: string[] }

export interface Analysis {
  items: Item[];
  links: Link[];
  /** Traits que rien n'a expliqués : gardés en annotation si on le souhaite. */
  leftover: string[];
  /** Boîte de tout le dessin. */
  box: Box;
}

export interface Tile { id: string; box: Box; title: string }

export interface AnalyzeInput extends ReadOptions {
  strokes: Stroke[];
  /** Zoom de la carte au moment du dessin : les seuils sont pensés en pixels d'écran. */
  zoom: number;
  tiles?: Tile[];
}

// Seuils en pixels d'écran.
const SHAPE_MIN = 70;
const SHAPE_MAYBE = 40;
const CONNECTOR_MIN = 34;
const GRID_LINE_MIN = 40;

interface Info { s: Stroke; shape: Shape; box: Box; used: boolean }

const isAxis = (a: Pt, b: Pt) => {
  const ang = lineAngle(a, b);
  if (ang < 12 || ang > 168) return "h";
  if (Math.abs(ang - 90) < 12) return "v";
  return "";
};

/** Rature : les traits recouverts par un zigzag serré. Renvoie leurs identifiants. */
export function scratchTargets(scratch: Stroke, others: readonly Stroke[], zoom = 1): string[] {
  const s = classify(scratch.pts);
  // Une rature se fait en grand : une petite lettre en zigzag (s, z, w) n'en est pas une.
  if (s.kind !== "scratch" || diag(s.box) * zoom < 28) return [];
  const zone = inflate(s.box, 4);
  return others.filter((o) => o.id !== scratch.id && o.pts.length > 0
    && o.pts.filter((p) => contains(zone, p)).length >= Math.max(1, o.pts.length * 0.6)).map((o) => o.id);
}

export function analyze(input: AnalyzeInput): Analysis {
  const zoom = input.zoom > 0 ? input.zoom : 1;
  const px = (n: number) => n / zoom;
  const tiles = input.tiles ?? [];
  const infos: Info[] = input.strokes.filter((s) => s.pts.length > 0).map((s) => ({ s, shape: classify(s.pts), box: bbox(s.pts), used: false }));
  const byId = new Map(infos.map((i) => [i.s.id, i]));
  const all = infos.map((i) => i.box);
  const items: Item[] = [];
  const links: Link[] = [];
  let seq = 0;
  const nid = (p: string) => `${p}${++seq}`;
  const smallStrokes = infos.filter((i) => diag(i.box) * zoom < SHAPE_MAYBE).map((i) => i.s);
  const h0 = smallStrokes.length ? textHeight(smallStrokes) : px(24);

  // 1. Formes fermées d'un seul trait.
  const shapes: { kind: ClosedKind; box: Box; strokes: string[] }[] = [];
  const isClosed = (k: Shape["kind"]): k is ClosedKind => k === "rect" || k === "ellipse" || k === "diamond" || k === "triangle";
  for (const it of infos) {
    if (!isClosed(it.shape.kind)) continue;
    const size = diag(it.box) * zoom;
    if (size < SHAPE_MAYBE) continue;
    // Entre les deux seuils : forme seulement si elle entoure du texte, ou si elle est seule.
    const inner = infos.filter((o) => o !== it && coverage(o.box, it.box) > 0.8 && diag(o.box) < 0.6 * diag(it.box));
    const lonely = !infos.some((o) => o !== it && distToBox(center(o.box), inflate(it.box, diag(it.box) * 0.6)) === 0 && diag(o.box) < diag(it.box) && !inner.includes(o));
    if (size >= SHAPE_MIN || inner.length > 0 || lonely) {
      shapes.push({ kind: it.shape.kind, box: it.box, strokes: [it.s.id] });
      it.used = true;
    }
  }

  // 2. Pointes de flèche dessinées à part : rattachées au bout de trait le plus proche.
  const heads = new Map<string, Head>();
  for (const v of infos) {
    if (v.shape.kind !== "vee" || v.used) continue;
    const vee = v.shape;
    const size = diag(v.box);
    let best: Info | null = null, bestEnd: "a" | "b" = "b", bestD = Infinity;
    for (const l of infos) {
      if (l === v || l.used || (l.shape.kind !== "line" && l.shape.kind !== "path")) continue;
      const len = dist(l.shape.a, l.shape.b);
      if (len < 1.4 * size) continue;
      for (const end of ["a", "b"] as const) {
        const d = dist(vee.tip, l.shape[end]);
        if (d < Math.max(0.45 * size, px(10)) && d < bestD) { best = l; bestEnd = end; bestD = d; }
      }
    }
    if (best) {
      const prev = heads.get(best.s.id) ?? (best.shape.kind === "line" || best.shape.kind === "path" ? best.shape.head : "");
      heads.set(best.s.id, prev === "" ? bestEnd : prev === bestEnd ? prev : "ab");
      v.used = true;
      (best as Info & { extra?: string[] }).extra = [...((best as Info & { extra?: string[] }).extra ?? []), v.s.id];
    }
  }
  const headOf = (it: Info): Head => heads.get(it.s.id) ?? (it.shape.kind === "line" || it.shape.kind === "path" ? it.shape.head : "");
  const extraOf = (it: Info): string[] => (it as Info & { extra?: string[] }).extra ?? [];

  // 3. Tableaux : traits horizontaux et verticaux qui se croisent, cadre compris.
  type Seg = { a: Pt; b: Pt; dir: "h" | "v"; src: string; shapeIndex?: number };
  const segs: Seg[] = [];
  for (const it of infos) {
    if (it.used || it.shape.kind !== "line" || headOf(it) !== "") continue;
    const len = dist(it.shape.a, it.shape.b) * zoom;
    const dir = isAxis(it.shape.a, it.shape.b);
    if (len >= GRID_LINE_MIN && dir) segs.push({ a: it.shape.a, b: it.shape.b, dir, src: it.s.id });
  }
  shapes.forEach((sh, i) => {
    if (sh.kind !== "rect") return;
    const b = sh.box;
    const tl = { x: b.x, y: b.y }, tr = { x: b.x + b.w, y: b.y }, bl = { x: b.x, y: b.y + b.h }, br = { x: b.x + b.w, y: b.y + b.h };
    segs.push({ a: tl, b: tr, dir: "h", src: sh.strokes[0], shapeIndex: i }, { a: bl, b: br, dir: "h", src: sh.strokes[0], shapeIndex: i },
      { a: tl, b: bl, dir: "v", src: sh.strokes[0], shapeIndex: i }, { a: tr, b: br, dir: "v", src: sh.strokes[0], shapeIndex: i });
  });
  const ext = px(10);
  const stretch = (s: Seg): [Pt, Pt] => {
    const d = dist(s.a, s.b) || 1;
    const ux = (s.b.x - s.a.x) / d, uy = (s.b.y - s.a.y) / d;
    return [{ x: s.a.x - ux * ext, y: s.a.y - uy * ext }, { x: s.b.x + ux * ext, y: s.b.y + uy * ext }];
  };
  // Un trait de grille croise au moins deux traits perpendiculaires ; les autres sont écartés
  // tant qu'il en reste (un trait qui vient seulement toucher un cadre n'en fait pas un tableau).
  const alive = segs.map(() => true);
  const crosses = (i: number, j: number) => {
    const [a, b] = stretch(segs[i]), [c, d] = stretch(segs[j]);
    return !!intersect(a, b, c, d);
  };
  for (let changed = true; changed;) {
    changed = false;
    for (let i = 0; i < segs.length; i++) {
      if (!alive[i]) continue;
      let n = 0;
      for (let j = 0; j < segs.length && n < 2; j++) if (alive[j] && segs[j].dir !== segs[i].dir && crosses(i, j)) n++;
      if (n < 2) { alive[i] = false; changed = true; }
    }
  }
  const comp = segs.map((_, i) => i);
  const find = (i: number): number => (comp[i] === i ? i : (comp[i] = find(comp[i])));
  for (let i = 0; i < segs.length; i++) {
    for (let j = i + 1; j < segs.length; j++) {
      if (!alive[i] || !alive[j] || segs[i].dir === segs[j].dir) continue;
      if (segs[i].src === segs[j].src && segs[i].shapeIndex !== undefined) { comp[find(i)] = find(j); continue; }
      const [a, b] = stretch(segs[i]), [c, d] = stretch(segs[j]);
      if (intersect(a, b, c, d)) comp[find(i)] = find(j);
    }
  }
  const groups = new Map<number, Seg[]>();
  segs.forEach((s, i) => {
    if (!alive[i]) return;
    const r = find(i);
    if (!groups.has(r)) groups.set(r, []);
    groups.get(r)!.push(s);
  });
  const tableBoxes: { box: Box; xs: number[]; ys: number[]; strokes: string[]; shapeIdx: Set<number> }[] = [];
  const cluster = (vals: number[], tol: number) => {
    const s = [...vals].sort((a, b) => a - b);
    const out: number[][] = [];
    for (const v of s) {
      const last = out[out.length - 1];
      if (last && v - last[last.length - 1] <= tol) last.push(v); else out.push([v]);
    }
    return out.map((g) => g.reduce((x, y) => x + y, 0) / g.length);
  };
  for (const g of groups.values()) {
    const hs = g.filter((s) => s.dir === "h"), vs = g.filter((s) => s.dir === "v");
    if (hs.length < 2 || vs.length < 2) continue;
    const box = unionBox(g.map((s) => bbox([s.a, s.b])));
    const tol = Math.max(px(12), 0.04 * Math.max(box.w, box.h));
    const ys = cluster([box.y, box.y + box.h, ...hs.map((s) => (s.a.y + s.b.y) / 2)], tol);
    const xs = cluster([box.x, box.x + box.w, ...vs.map((s) => (s.a.x + s.b.x) / 2)], tol);
    if (ys.length < 3 || xs.length < 3) continue;
    ys[0] = box.y; ys[ys.length - 1] = box.y + box.h; xs[0] = box.x; xs[xs.length - 1] = box.x + box.w;
    const shapeIdx = new Set(g.filter((s) => s.shapeIndex !== undefined).map((s) => s.shapeIndex!));
    tableBoxes.push({ box, xs, ys, strokes: [...new Set(g.map((s) => s.src))], shapeIdx });
  }
  const dropShapes = new Set<number>();
  for (const t of tableBoxes) {
    for (const id of t.strokes) { const it = byId.get(id); if (it) it.used = true; }
    t.shapeIdx.forEach((i) => dropShapes.add(i));
  }

  // 4. Rectangles faits de plusieurs traits (deux équerres, quatre côtés…).
  const open = infos.filter((it) => !it.used && (it.shape.kind === "line" || it.shape.kind === "path") && headOf(it) === ""
    && diag(it.box) * zoom >= CONNECTOR_MIN * 0.6);
  const endsOf = (it: Info): [Pt, Pt] => [it.s.pts[0], it.s.pts[it.s.pts.length - 1]];
  for (const start of open) {
    if (start.used) continue;
    const chain: Info[] = [start];
    let pts: Pt[] = [...start.s.pts];
    const tolFor = (a: Info, b: Info) => Math.max(px(14), 0.18 * Math.min(diag(a.box), diag(b.box)));
    let closed = false;
    while (chain.length < 4) {
      const tail = pts[pts.length - 1];
      let next: Info | null = null, rev = false, bestD = Infinity;
      for (const o of open) {
        if (o.used || chain.includes(o)) continue;
        const [a, b] = endsOf(o);
        const tol = tolFor(chain[chain.length - 1], o);
        if (dist(tail, a) < tol && dist(tail, a) < bestD) { next = o; rev = false; bestD = dist(tail, a); }
        if (dist(tail, b) < tol && dist(tail, b) < bestD) { next = o; rev = true; bestD = dist(tail, b); }
      }
      if (!next) break;
      chain.push(next);
      pts = pts.concat(rev ? [...next.s.pts].reverse() : next.s.pts);
      if (chain.length >= 2 && dist(pts[0], pts[pts.length - 1]) < tolFor(chain[0], next)) { closed = true; break; }
    }
    if (!closed || chain.length < 2) continue;
    const f = features(pts);
    if (diag(f.box) * zoom < SHAPE_MAYBE) continue;
    const c = closedShape(pts);
    if (c.score < 0.3) continue;
    shapes.push({ kind: c.kind, box: f.box, strokes: chain.map((x) => x.s.id) });
    for (const x of chain) x.used = true;
  }

  // 5. Connecteurs : traits assez longs encore libres.
  // Un trait de la taille d'une lettre n'est un connecteur que si ses deux bouts touchent une forme
  // ou une tuile ; plus long, il en est un d'office.
  const longEnough = Math.max(px(CONNECTOR_MIN), 2.6 * h0);
  const nearFrame = (p: Pt) => [...shapes.map((s) => s.box), ...tableBoxes.map((t) => t.box), ...tiles.map((t) => t.box)]
    .some((b) => distToBox(p, b) <= Math.max(px(16), 0.1 * Math.min(b.w, b.h)) && !contains(inflate(b, -px(10)), p));
  const connectors = infos.filter((it) => {
    if (it.used || (it.shape.kind !== "line" && it.shape.kind !== "path")) return false;
    const size = Math.max(dist(it.shape.a, it.shape.b), diag(it.box));
    if (size >= longEnough) return true;
    return size * zoom >= CONNECTOR_MIN * 0.7 && nearFrame(it.shape.a) && nearFrame(it.shape.b);
  });
  for (const c of connectors) c.used = true;

  // 6. Écriture : tout le reste, rangé dans la forme, la case ou le bloc qui le contient.
  const textInfos = infos.filter((it) => !it.used);
  const keptShapes = shapes.filter((_, i) => !dropShapes.has(i));
  const inShape = new Map<number, Stroke[]>();
  const inCell = new Map<number, Map<string, Stroke[]>>();
  const free: Stroke[] = [];
  for (const it of textInfos) {
    const c = center(it.box);
    const ti = tableBoxes.findIndex((t) => contains(t.box, c));
    if (ti >= 0) {
      const t = tableBoxes[ti];
      const r = t.ys.findIndex((y, i) => i < t.ys.length - 1 && c.y >= y && c.y < t.ys[i + 1]);
      const col = t.xs.findIndex((x, i) => i < t.xs.length - 1 && c.x >= x && c.x < t.xs[i + 1]);
      const key = `${Math.max(r, 0)}:${Math.max(col, 0)}`;
      if (!inCell.has(ti)) inCell.set(ti, new Map());
      const m = inCell.get(ti)!;
      if (!m.has(key)) m.set(key, []);
      m.get(key)!.push(it.s);
      it.used = true;
      continue;
    }
    // La plus petite forme qui contient le centre du trait.
    let best = -1, bestArea = Infinity;
    keptShapes.forEach((sh, i) => {
      const inner = sh.kind === "rect" ? sh.box : inflate(sh.box, -0.08 * Math.min(sh.box.w, sh.box.h));
      if (contains(inner, c) && diag(it.box) < 0.8 * diag(sh.box) && sh.box.w * sh.box.h < bestArea) { best = i; bestArea = sh.box.w * sh.box.h; }
    });
    if (best >= 0) {
      if (!inShape.has(best)) inShape.set(best, []);
      inShape.get(best)!.push(it.s);
      it.used = true;
      continue;
    }
    free.push(it.s);
  }
  const read = (strokes: Stroke[]): LineGuess[] => groupLines(strokes).map((l) => readLine(l, input));
  const minConf = (lines: LineGuess[]) => Math.min(1, ...lines.flatMap((l) => l.words.map((w) => w.confidence)));

  // Formes, avec leur texte.
  const shapeItem = new Map<number, string>();
  keptShapes.forEach((sh, i) => {
    const text = inShape.get(i) ?? [];
    const lines = read(text);
    const { title, checklist } = splitText(lines.map((l) => l.text));
    const id = nid("f");
    shapeItem.set(i, id);
    items.push({
      id, shape: sh.kind, box: sh.box,
      kind: sh.kind === "diamond" ? "jalon" : sh.kind === "ellipse" ? "note" : "tache",
      title, checklist, lines, strokes: [...sh.strokes, ...text.map((s) => s.id)], textStrokes: text.map((s) => s.id),
      confidence: minConf(lines), parent: null, keyPoint: sh.kind === "triangle" || undefined,
    });
  });

  // Tableaux, avec le texte de chaque case ; le titre est la ligne écrite juste au-dessus.
  tableBoxes.forEach((t, ti) => {
    const cellsMap = inCell.get(ti) ?? new Map<string, Stroke[]>();
    const rows: string[][] = [], cells: string[][][] = [];
    const lines: LineGuess[] = [];
    for (let r = 0; r < t.ys.length - 1; r++) {
      const row: string[] = [], rowCells: string[][] = [];
      for (let c = 0; c < t.xs.length - 1; c++) {
        const st = cellsMap.get(`${r}:${c}`) ?? [];
        const ls = read(st);
        lines.push(...ls);
        row.push(ls.map((l) => l.text).join(" ").trim());
        rowCells.push(st.map((s) => s.id));
      }
      rows.push(row);
      cells.push(rowCells);
    }
    const textIds = cells.flat(2);
    items.push({
      id: nid("t"), shape: "table", box: t.box, kind: "tableau", title: "", checklist: [], lines,
      strokes: [...t.strokes, ...textIds], textStrokes: textIds, confidence: minConf(lines), parent: null,
      table: { rows, header: looksLikeHeader(rows), cells },
    });
  });

  // Texte libre : lignes regroupées en blocs (lignes proches et alignées).
  const textLines = groupLines(free, h0).map((l) => ({ strokes: l, box: unionBox(l.map((s) => bbox(s.pts))) }));
  const blocks: { strokes: Stroke[]; box: Box; lines: Stroke[][] }[] = [];
  for (const l of textLines) {
    const lh = Math.max(l.box.h, h0);
    const host = blocks.find((b) => {
      const last = b.lines[b.lines.length - 1];
      const lb = unionBox(last.map((s) => bbox(s.pts)));
      const gap = l.box.y - (lb.y + lb.h);
      const overlapX = Math.min(lb.x + lb.w, l.box.x + l.box.w) - Math.max(lb.x, l.box.x);
      return gap < 1.1 * lh && gap > -0.5 * lh && (overlapX > 0 || Math.abs(lb.x - l.box.x) < 2 * lh);
    });
    if (host) { host.lines.push(l.strokes); host.strokes.push(...l.strokes); host.box = unionBox([host.box, l.box]); }
    else blocks.push({ strokes: [...l.strokes], box: l.box, lines: [l.strokes] });
  }
  // Titre d'un tableau : un bloc d'une ligne posé juste au-dessus.
  for (const it of items.filter((x) => x.kind === "tableau")) {
    const cap = blocks.findIndex((b) => b.lines.length === 1 && b.box.y + b.box.h <= it.box.y + px(4)
      && it.box.y - (b.box.y + b.box.h) < 2.2 * Math.max(b.box.h, h0)
      && Math.min(b.box.x + b.box.w, it.box.x + it.box.w) - Math.max(b.box.x, it.box.x) > 0);
    if (cap >= 0) {
      const lines = blocks[cap].lines.map((l) => readLine(l, input));
      it.title = lines.map((l) => l.text).join(" ");
      it.lines.unshift(...lines);
      it.strokes.push(...blocks[cap].strokes.map((s) => s.id));
      it.textStrokes.push(...blocks[cap].strokes.map((s) => s.id));
      it.confidence = Math.min(it.confidence, minConf(lines));
      it.box = unionBox([it.box, blocks[cap].box]);
      blocks.splice(cap, 1);
    }
  }
  const leftover: string[] = [];
  for (const b of blocks) {
    // Un « bloc » d'un seul petit trait isolé n'est pas du texte : on le garde en dessin.
    if (b.strokes.length === 1 && diag(b.box) * zoom < 12) { leftover.push(b.strokes[0].id); continue; }
    const lines = b.lines.map((l) => readLine(l, input));
    const texts = lines.map((l) => l.text);
    const { title, checklist } = splitText(texts);
    const words = texts.join(" ").split(/\s+/).filter(Boolean).length;
    items.push({
      id: nid("x"), shape: "text", box: b.box,
      kind: checklist.length ? "tache" : words <= 5 ? "tache" : "note",
      title, checklist, lines, strokes: b.strokes.map((s) => s.id), textStrokes: b.strokes.map((s) => s.id),
      confidence: minConf(lines), parent: null,
    });
  }

  // 7. Liens : chaque bout de connecteur accroché à l'élément ou à la tuile la plus proche.
  const targets: { ref: Ref; box: Box }[] = [
    ...items.map((i) => ({ ref: i.id, box: i.box })),
    ...tiles.map((t) => ({ ref: `tile:${t.id}`, box: t.box })),
  ];
  const attach = (p: Pt): Ref | null => {
    let best: Ref | null = null, bestD = Infinity;
    for (const t of targets) {
      const tol = Math.max(px(18), 0.12 * Math.min(t.box.w, t.box.h));
      const d = distToBox(p, t.box);
      // À égalité (bout dans deux boîtes), la plus petite boîte gagne.
      const score = d + (d === 0 ? Math.sqrt(t.box.w * t.box.h) * 1e-3 : 0);
      if (d <= tol && score < bestD) { best = t.ref; bestD = score; }
    }
    return best;
  };
  for (const c of connectors) {
    if (c.shape.kind !== "line" && c.shape.kind !== "path") continue;
    const from = attach(c.shape.a), to = attach(c.shape.b);
    const ids = [c.s.id, ...extraOf(c)];
    if (!from || !to || from === to) { leftover.push(...ids); continue; }
    const head = headOf(c);
    const arrow = head === "a" || head === "b";
    links.push({
      id: nid("l"), from: head === "a" ? to : from, to: head === "a" ? from : to, kind: "parent", arrow, strokes: ids,
    });
  }
  orient(items, links);

  for (const it of infos) if (!it.used && !items.some((x) => x.strokes.includes(it.s.id)) && !leftover.includes(it.s.id)) leftover.push(it.s.id);
  // Traits rattachés comme pointes à un connecteur qui n'a rien relié.
  const box = all.length ? unionBox(all) : { x: 0, y: 0, w: 0, h: 0 };
  return { items, links, leftover: [...new Set(leftover)], box };
}

/**
 * Sens et nature des liens.
 * - Trait simple : rattachement. La racine est l'élément accroché à une tuile existante, sinon
 *   le plus relié (à égalité, le plus grand puis le plus haut) ; les liens partent d'elle.
 * - Flèches : un élément d'où partent plusieurs flèches vers des éléments qui n'en reçoivent
 *   qu'une est un parent (arborescence) ; sinon la flèche dit « avant » (dépendance).
 * - Entre deux tuiles existantes : toujours une dépendance (le rattachement se fait à la main).
 */
export function orient(items: Item[], links: Link[]): void {
  const isTile = (r: Ref) => r.startsWith("tile:");
  const byId = new Map(items.map((i) => [i.id, i]));
  const out = new Map<Ref, number>(), inn = new Map<Ref, number>();
  for (const l of links.filter((x) => x.arrow)) {
    out.set(l.from, (out.get(l.from) ?? 0) + 1);
    inn.set(l.to, (inn.get(l.to) ?? 0) + 1);
  }
  for (const l of links) {
    if (isTile(l.from) && isTile(l.to)) { l.kind = "dep"; continue; }
    if (l.arrow) l.kind = (out.get(l.from) ?? 0) >= 2 && (inn.get(l.to) ?? 0) === 1 ? "parent" : "dep";
  }
  // Traits simples : orientés depuis la racine de chaque groupe.
  const plain = links.filter((l) => !l.arrow && l.kind === "parent");
  const adj = new Map<Ref, Link[]>();
  for (const l of plain) {
    for (const r of [l.from, l.to]) { if (!adj.has(r)) adj.set(r, []); adj.get(r)!.push(l); }
  }
  const seen = new Set<Ref>();
  const degree = (r: Ref) => adj.get(r)?.length ?? 0;
  const nodes = [...adj.keys()].sort((a, b) => {
    const ta = isTile(a) ? 1 : 0, tb = isTile(b) ? 1 : 0;
    if (ta !== tb) return tb - ta;
    if (degree(b) !== degree(a)) return degree(b) - degree(a);
    const ia = byId.get(a), ib = byId.get(b);
    const area = (i?: Item) => (i ? i.box.w * i.box.h : 0);
    if (area(ib) !== area(ia)) return area(ib) - area(ia);
    return (ia?.box.y ?? 0) - (ib?.box.y ?? 0);
  });
  const done = new Set<string>();
  for (const root of nodes) {
    if (seen.has(root)) continue;
    const queue = [root];
    seen.add(root);
    while (queue.length) {
      const cur = queue.shift()!;
      for (const l of adj.get(cur) ?? []) {
        if (done.has(l.id)) continue;
        done.add(l.id);
        const other = l.from === cur ? l.to : l.from;
        if (seen.has(other) || isTile(other)) {
          // Boucle, ou deux tuiles : dépendance dans le sens de lecture (gauche → droite, haut → bas).
          l.kind = "dep";
          continue;
        }
        l.from = cur; l.to = other;
        seen.add(other);
        queue.push(other);
      }
    }
  }
  // Un seul parent par élément ; les autres liens deviennent des dépendances.
  for (const it of items) {
    const parents = links.filter((l) => l.kind === "parent" && l.to === it.id);
    if (parents[0]) it.parent = parents[0].from;
    for (const extra of parents.slice(1)) extra.kind = "dep";
  }
  // Une tuile existante ne peut pas devenir l'enfant d'un élément nouveau.
  for (const l of links) if (l.kind === "parent" && isTile(l.to)) l.kind = "dep";
  // Bulles reliées à d'autres éléments : ce sont des branches, pas des notes isolées.
  for (const it of items) {
    const linked = links.some((l) => l.kind !== "none" && (l.from === it.id || l.to === it.id));
    if (linked && it.kind === "note") it.kind = "tache";
    const hasKids = links.some((l) => l.kind === "parent" && l.from === it.id);
    if (hasKids && !it.parent && it.kind === "tache") it.kind = "phase";
  }
}

const BULLET = /^\s*(?:[-*•·+>]|\d{1,2}[.)]|[a-z][.)])\s+/i;

/** Première ligne = titre ; lignes à puces ou suivantes = check-list (à partir de 3 lignes). */
export function splitText(lines: readonly string[]): { title: string; checklist: string[] } {
  const clean = lines.map((l) => l.trim()).filter(Boolean);
  if (!clean.length) return { title: "", checklist: [] };
  const bullets = clean.filter((l) => BULLET.test(l)).length;
  if (bullets >= 2 || clean.length >= 3) {
    const [first, ...rest] = clean;
    const head = BULLET.test(first) ? "" : first;
    const list = (head ? rest : clean).map((l) => l.replace(BULLET, "").trim()).filter(Boolean);
    return { title: head, checklist: list };
  }
  return { title: clean.join(" "), checklist: [] };
}

/** Première ligne d'en-têtes : du texte sans chiffres, alors que les lignes suivantes en ont. */
export function looksLikeHeader(rows: readonly string[][]): boolean {
  if (rows.length < 2) return false;
  const first = rows[0].filter(Boolean);
  if (!first.length) return false;
  const digits = (s: string) => /\d/.test(s);
  if (first.some(digits)) return rows.slice(1).every((r) => r.some(digits));
  return true;
}

/** Hauteur d'écriture typique du dessin (pour les tests et l'aperçu). */
export function inkHeight(strokes: readonly Stroke[]): number {
  return median(strokes.map((s) => bbox(s.pts).h));
}
