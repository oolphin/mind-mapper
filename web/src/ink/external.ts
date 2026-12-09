// Dessin lu par un service extérieur (IA de vision) : sa réponse, en pixels de l'image envoyée,
// est ramenée sur la carte et rattachée aux traits, pour arriver dans le même aperçu que
// l'analyse locale. Rien n'est appliqué sans relecture.
import type { DrawnReading } from "../api.ts";
import type { Analysis, Item, Link } from "./analyze.ts";
import type { Frame } from "./engines.ts";
import { type Box, bbox, center, contains, diag, dist, distToBox, inflate, type Stroke, unionBox } from "./geometry.ts";

const area = (b: Box) => b.w * b.h;

export function fromDrawing(r: DrawnReading, frame: Frame, strokes: readonly Stroke[]): Analysis {
  const toMap = ([x, y, w, h]: [number, number, number, number]): Box => ({
    x: frame.box.x + (x - frame.pad) / frame.k, y: frame.box.y + (y - frame.pad) / frame.k, w: w / frame.k, h: h / frame.k,
  });
  const els = r.elements.map((e) => ({ e, box: toMap(e.box), strokes: [] as string[] }));
  const leftover: string[] = [];
  // Chaque trait va au plus petit élément qui le contient (à 6 % près, les modèles arrondissent).
  for (const s of strokes) {
    const b = bbox(s.pts);
    const mid = center(b);
    const inside = els.filter((x) => {
      const zone = inflate(x.box, 0.06 * Math.max(x.box.w, x.box.h) + 4);
      return contains(zone, mid) && s.pts.filter((p) => contains(zone, p)).length >= 0.7 * s.pts.length;
    });
    inside.sort((a, b2) => area(a.box) - area(b2.box));
    if (inside[0]) inside[0].strokes.push(s.id); else leftover.push(s.id);
  }
  const items: Item[] = els.map(({ e, box, strokes: ids }, i) => ({
    id: `e${i + 1}`,
    shape: e.type === "dessin" ? "figure" : e.type === "tableau" ? "table" : "rect",
    box: ids.length ? unionBox([box, ...ids.map((id) => bbox(strokes.find((s) => s.id === id)!.pts))]) : box,
    kind: e.type,
    title: e.title,
    checklist: e.checklist,
    lines: [],
    strokes: ids.length ? ids : [`ext:${e.id}`],
    textStrokes: [],
    // Lu par le service : pas de mot « à vérifier » marqué, mais l'aperçu reste modifiable.
    confidence: 0.9,
    parent: null,
    ...(e.type === "tableau" && e.rows.length ? { table: { rows: e.rows, header: e.rows.length > 1, cells: e.rows.map((row) => row.map(() => [])) } } : {}),
    ...(e.type === "dessin" ? { figure: "croquis" as const } : {}),
  }));
  const ref = new Map(r.elements.map((e, i) => [e.id, `e${i + 1}`]));
  const drawn = new Set(items.filter((i) => i.kind === "dessin").map((i) => i.id));
  const links: Link[] = r.links.flatMap((l, i) => {
    const from = ref.get(l.from), to = ref.get(l.to);
    if (!from || !to || from === to) return [];
    const kind = drawn.has(from) || drawn.has(to) ? "none" : l.type;
    return [{ id: `x${i + 1}`, from, to, kind, arrow: l.type === "dep", strokes: [`extlink:${i}`] }];
  });
  // Traits hors des éléments : ceux qui vont d'un élément à un autre sont les liens lus par le
  // service (et leurs pointes) ; ils ne doivent pas rester en plus comme dessin.
  const near = (p: { x: number; y: number }, b: Box) => distToBox(p, b) <= Math.max(14, 0.12 * Math.min(b.w, b.h));
  const linkOf = new Map<string, Link>();
  for (const l of links) linkOf.set([l.from, l.to].sort().join("|"), l);
  const taken = new Set<string>();
  for (const id of leftover) {
    const s = strokes.find((x) => x.id === id)!;
    const a = s.pts[0], b = s.pts[s.pts.length - 1];
    const ea = items.find((it) => near(a, it.box)), eb = items.find((it) => near(b, it.box) && it !== ea);
    const l = ea && eb ? linkOf.get([ea.id, eb.id].sort().join("|")) : undefined;
    if (!l) continue;
    l.strokes = [...l.strokes.filter((x) => !x.startsWith("extlink:")), id];
    taken.add(id);
  }
  for (const id of leftover) {
    if (taken.has(id)) continue;
    const s = strokes.find((x) => x.id === id)!;
    if (diag(bbox(s.pts)) > 40) continue;
    // Petite pointe de flèche posée au bout d'un lien déjà retrouvé.
    for (const l of links) {
      const shaft = l.strokes.map((x) => strokes.find((y) => y.id === x)).find((y) => !!y);
      if (shaft && [shaft.pts[0], shaft.pts[shaft.pts.length - 1]].some((e) => s.pts.some((p) => dist(p, e) < 12))) {
        l.strokes.push(id); taken.add(id); break;
      }
    }
  }
  leftover.splice(0, leftover.length, ...leftover.filter((id) => !taken.has(id)));
  for (const l of links) {
    const child = items.find((i) => i.id === l.to);
    if (l.kind === "parent" && child && !child.parent) child.parent = l.from;
  }
  const box = strokes.length ? unionBox(strokes.map((s) => bbox(s.pts))) : { x: 0, y: 0, w: 0, h: 0 };
  return { items, links, leftover, box };
}
