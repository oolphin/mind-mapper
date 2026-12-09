// Analyse du dessin dans un travailleur (Web Worker) : la page reste fluide pendant la lecture.
// Même origine que l'application : compatible avec la CSP (script-src 'self').
import { analyze, type Analysis, type Tile } from "./analyze.ts";
import type { Stroke } from "./geometry.ts";
import { builtinTemplates, type InkSample, userTemplates } from "./handwriting.ts";
import { lexicon, wordsOf } from "./lexicon.ts";

export interface Job { id: number; strokes: Stroke[]; zoom: number; tiles: Tile[]; samples: InkSample[]; words: string[] }
export interface Done { id: number; analysis: Analysis }

let lastSamples: InkSample[] | null = null, templates = builtinTemplates();
let lastWords: string[] | null = null, lex = lexicon();

export function run(job: Job): Analysis {
  if (job.samples !== lastSamples) { templates = [...userTemplates(job.samples), ...builtinTemplates()]; lastSamples = job.samples; }
  if (job.words !== lastWords) { lex = lexicon(wordsOf(job.words)); lastWords = job.words; }
  return analyze({ strokes: job.strokes, zoom: job.zoom, tiles: job.tiles, templates, lexicon: lex });
}

const ctx = globalThis as unknown as { onmessage: ((e: MessageEvent<Job>) => void) | null; postMessage: (d: Done) => void; document?: unknown };
if (typeof ctx.document === "undefined" && typeof window === "undefined") {
  ctx.onmessage = (e) => ctx.postMessage({ id: e.data.id, analysis: run(e.data) });
}
