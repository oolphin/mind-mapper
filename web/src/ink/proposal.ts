// Proposition modifiable tirée de l'analyse d'un dessin, et sa traduction en requête pour
// l'API. Rien ici ne touche à l'écran : l'aperçu (DrawLayer) s'en sert, les tests aussi.
import type { AnnotationInput, InkSampleData, InkStrokeData, SketchInput, SketchNodeInput } from "../api.ts";
import type { Analysis, Item, ItemKind, LinkKind, Ref } from "./analyze.ts";
import { type Box, bbox, median, type Stroke, unionBox } from "./geometry.ts";
import type { WordGuess } from "./handwriting.ts";

export interface DraftItem {
  /** Clé stable d'une analyse à l'autre : les traits qui composent l'élément. */
  key: string;
  id: string;
  include: boolean;
  kind: ItemKind;
  shape: Item["shape"];
  title: string;
  /** Points de check-list, un par ligne. */
  checklist: string;
  rows?: string[][];
  header?: boolean;
  parent: Ref | null;
  box: Box;
  confidence: number;
  /** L'utilisateur a corrigé l'élément : une nouvelle analyse ne l'écrase plus. */
  edited: boolean;
  keyPoint: boolean;
  source: Item;
}
export interface DraftLink { key: string; id: string; from: Ref; to: Ref; kind: LinkKind; arrow: boolean; include: boolean }
export type KeepInk = "none" | "leftover" | "all";
export interface Draft { items: DraftItem[]; links: DraftLink[]; keep: KeepInk }

const keyOf = (ids: readonly string[]) => [...ids].sort().join(",");

export function draftFrom(a: Analysis, previous?: Draft): Draft {
  const before = new Map((previous?.items ?? []).map((i) => [i.key, i]));
  const items: DraftItem[] = a.items.map((it) => {
    const key = keyOf(it.strokes);
    const old = before.get(key);
    const fresh: DraftItem = {
      key, id: it.id, include: true, kind: it.kind, shape: it.shape, title: it.title, checklist: it.checklist.join("\n"),
      rows: it.table?.rows.map((r) => [...r]), header: it.table?.header, parent: it.parent, box: it.box,
      confidence: it.confidence, edited: false, keyPoint: !!it.keyPoint, source: it,
    };
    // Élément déjà corrigé à la main : on garde la correction, avec le nouvel identifiant.
    return old?.edited ? { ...old, id: it.id, box: it.box, source: it, parent: remap(old.parent, previous!, a) } : fresh;
  });
  const oldLinks = new Map((previous?.links ?? []).map((l) => [l.key, l]));
  const links: DraftLink[] = a.links.map((l) => {
    const key = keyOf(l.strokes);
    const old = oldLinks.get(key);
    return { key, id: l.id, from: l.from, to: l.to, arrow: l.arrow, kind: old ? old.kind : l.kind, include: old ? old.include : true };
  });
  // Un lien corrigé (nature changée) suit dans le parent des éléments.
  for (const l of links) {
    const child = items.find((i) => i.id === l.to);
    if (child && !child.edited) {
      if (l.kind === "parent" && l.include) child.parent = l.from;
      else if (child.parent === l.from) child.parent = null;
    }
  }
  return { items, links, keep: previous?.keep ?? "leftover" };
}

/** Un parent désigné par l'identifiant d'une ancienne analyse, retrouvé par ses traits. */
function remap(ref: Ref | null, prev: Draft, a: Analysis): Ref | null {
  if (!ref || ref.startsWith("tile:")) return ref;
  const old = prev.items.find((i) => i.id === ref);
  if (!old) return null;
  return a.items.find((i) => keyOf(i.strokes) === old.key)?.id ?? null;
}

/** Les éléments qui deviendront des tuiles (ni bulles, ni exclus). */
const isNode = (i: DraftItem) => i.include && i.kind !== "note" && i.kind !== "dessin";

export interface BuildOptions {
  strokes: readonly Stroke[];
  leftover: readonly string[];
  /** Libellés par défaut, déjà traduits. */
  labels: { table: string; untitled: string; column: (n: number) => string };
}

/** Traduit la proposition en requête d'application (POST /sketch/apply). */
export function toSketchInput(d: Draft, o: BuildOptions): SketchInput {
  const nodes: SketchNodeInput[] = [];
  const annotations: AnnotationInput[] = [];
  const byId = new Map(d.items.map((i) => [i.id, i]));
  const resolve = (ref: Ref | null): string | null => {
    if (!ref) return null;
    if (ref.startsWith("tile:")) return ref.slice(5);
    const it = byId.get(ref);
    return it && isNode(it) ? it.id : null;
  };
  for (const it of d.items) {
    if (!it.include) continue;
    const lines = it.checklist.split("\n").map((l) => l.trim()).filter(Boolean);
    if (it.kind === "dessin") {
      // Gardé tel quel : une annotation par croquis, qu'on peut ensuite déplacer seule.
      const own = o.strokes.filter((st) => it.source.strokes.includes(st.id));
      if (own.length) annotations.push(inkAnnotation(own));
      continue;
    }
    if (it.kind === "note") {
      const text = [it.title.trim(), ...lines].filter(Boolean).join("\n");
      if (!text) continue;
      annotations.push({ kind: "note", x: it.box.x, y: it.box.y, w: Math.max(it.box.w, 60), h: Math.max(it.box.h, 30), text, shape: it.shape === "rect" ? "rect" : "bubble" });
      continue;
    }
    const node: SketchNodeInput = {
      ref: it.id, parent: resolve(it.parent), kind: it.kind === "tableau" ? "tache" : it.kind,
      title: (it.title.trim() || (it.kind === "tableau" ? o.labels.table : o.labels.untitled)).slice(0, 200),
      x: Math.round(it.box.x), y: Math.round(it.box.y), is_key_point: it.keyPoint,
    };
    if (it.kind === "tableau" && it.rows?.length) {
      const width = Math.max(...it.rows.map((r) => r.length));
      const head = it.header ? it.rows[0] : null;
      const body = (it.header ? it.rows.slice(1) : it.rows).filter((r) => r.some((c) => c.trim()));
      node.columns = Array.from({ length: width }, (_, i) => (head?.[i]?.trim() || o.labels.column(i + 1)).slice(0, 80));
      node.checklist = body.map((r) => ({ label: (r.find((c) => c.trim()) ?? "").trim().slice(0, 300), cells: r.map((c) => c.trim().slice(0, 300)) }))
        .filter((r) => r.label);
    } else if (lines.length) {
      node.checklist = lines.map((label) => ({ label: label.slice(0, 300) }));
    }
    nodes.push(node);
  }
  // Un parent exclu ou devenu bulle : l'enfant remonte à la racine.
  const refs = new Set(nodes.map((n) => n.ref));
  for (const n of nodes) if (n.parent && !refs.has(n.parent) && byId.has(n.parent)) n.parent = null;
  const dependencies = d.links
    .filter((l) => l.include && l.kind === "dep")
    .map((l) => ({ before: resolve(l.from), after: resolve(l.to) }))
    .filter((x): x is { before: string; after: string } => !!x.before && !!x.after && x.before !== x.after);
  // Traits déjà gardés dans un croquis : pas deux fois.
  const inFigures = new Set(d.items.filter((i) => i.include && i.kind === "dessin").flatMap((i) => i.source.strokes));
  // Liens qui ne créent rien (ignorés, ou qui touchent un dessin) : gardés avec le reste du dessin.
  const unusedLinks = new Set(d.links.filter((l) => !l.include || l.kind === "none" || !resolve(l.from) || !resolve(l.to))
    .flatMap((l) => l.key.split(",")));
  const rest = (s: Stroke) => o.leftover.includes(s.id) || unusedLinks.has(s.id);
  const keep = (d.keep === "all" ? o.strokes : d.keep === "leftover" ? o.strokes.filter(rest) : []).filter((s) => !inFigures.has(s.id));
  if (keep.length) annotations.push(inkAnnotation(keep));
  return { nodes, dependencies, annotations };
}

/** Annotation « dessin gardé tel quel » : points relatifs au coin, arrondis au dixième. */
export function inkAnnotation(strokes: readonly Stroke[]): AnnotationInput {
  const box = unionBox(strokes.map((s) => bbox(s.pts)));
  const data: InkStrokeData[] = strokes.map((s) => ({
    p: s.pts.flatMap((p) => [Math.round((p.x - box.x) * 10) / 10, Math.round((p.y - box.y) * 10) / 10]),
    ...(s.color ? { c: s.color } : {}),
    ...(s.width ? { w: Math.min(40, Math.max(0.5, Math.round(s.width * 10) / 10)) } : {}),
  }));
  return { kind: "ink", x: Math.round(box.x * 10) / 10, y: Math.round(box.y * 10) / 10, w: Math.max(box.w, 1), h: Math.max(box.h, 1), strokes: data };
}

/**
 * Corriger un mot, c'est aussi apprendre : si le mot corrigé a autant de caractères que le mot
 * tracé, chaque caractère tracé devient un modèle pour la lettre corrigée. Les traits sont
 * ramenés au repère de ligne (y = 0 en haut des majuscules, y = 1 sur la ligne de base).
 */
export function samplesFromCorrection(word: WordGuess, corrected: string, strokes: ReadonlyMap<string, Stroke>): InkSampleData[] {
  const letters = [...corrected.replace(/\s+/g, "")];
  if (letters.length !== word.chars.length || !letters.length) return [];
  const base = median(word.chars.map((c) => c.box.y + c.box.h));
  const top = Math.min(...word.chars.map((c) => c.box.y));
  const unit = Math.max(base - top, 1);
  const out: InkSampleData[] = [];
  word.chars.forEach((c, i) => {
    const ch = letters[i];
    if (ch === word.text[i] && word.confidence > 0.8) return;
    const parts = c.strokes.map((id) => strokes.get(id)).filter((s): s is Stroke => !!s);
    if (!parts.length) return;
    out.push({
      ch,
      strokes: parts.map((s) => s.pts.slice(0, 200).flatMap((p) => [
        Math.round(((p.x - c.box.x) / unit) * 1000) / 1000, Math.round(((p.y - top) / unit) * 1000) / 1000,
      ])),
    });
  });
  return out;
}

/** Fusionne de nouveaux caractères appris (les plus récents d'abord, 12 au plus par caractère). */
export function mergeSamples(old: readonly InkSampleData[], added: readonly InkSampleData[], perChar = 12, max = 600): InkSampleData[] {
  const out: InkSampleData[] = [];
  const count = new Map<string, number>();
  for (const s of [...added, ...old]) {
    const n = count.get(s.ch) ?? 0;
    if (n >= perChar) continue;
    count.set(s.ch, n + 1);
    out.push(s);
    if (out.length >= max) break;
  }
  return out;
}

/** Caractères appris rendus au format du reconnaisseur. */
export function samplesToStrokes(samples: readonly InkSampleData[]): { ch: string; strokes: { x: number; y: number }[][] }[] {
  return samples.map((s) => ({
    ch: s.ch,
    strokes: s.strokes.map((flat) => {
      const pts: { x: number; y: number }[] = [];
      for (let i = 0; i + 1 < flat.length; i += 2) pts.push({ x: flat[i], y: flat[i + 1] });
      return pts;
    }),
  }));
}
