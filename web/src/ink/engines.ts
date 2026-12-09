// Moteurs de lecture de l'écriture, du plus discret au plus puissant.
//
// 1. Moteur intégré (handwriting.ts) : toujours là, rien ne sort du navigateur.
// 2. Moteur du navigateur (API Handwriting Recognition) : présent sur certains navigateurs
//    Chromium (ChromeOS notamment) ; la reconnaissance se fait sur l'appareil.
// 3. Aide extérieure : le moteur de l'installation (réglé par l'administrateur) ou le service
//    personnel de l'utilisateur (son propre compte). Coupée par défaut ; seule l'image des
//    traits lui est envoyée, pour l'écriture seule ou pour tout le dessin.
import { type Box, bbox, type Stroke, unionBox } from "./geometry.ts";

interface HwPoint { x: number; y: number; t?: number }
interface HwStroke { addPoint(p: HwPoint): void }
interface HwDrawing { addStroke(s: HwStroke): void; getPrediction(): Promise<{ text: string }[]> }
interface HwRecognizer { startDrawing(hints?: object): HwDrawing; finish(): void }
interface HwNavigator {
  createHandwritingRecognizer?: (c: { languages: string[] }) => Promise<HwRecognizer>;
  queryHandwritingRecognizer?: (c: { languages: string[] }) => Promise<unknown>;
}
declare const HandwritingStroke: { new(): HwStroke } | undefined;

let browserCache: Promise<HwRecognizer | null> | null = null;

/** Moteur d'écriture du navigateur, s'il existe pour la langue (sinon null). */
export function browserRecognizer(lang: "fr" | "en"): Promise<HwRecognizer | null> {
  if (browserCache) return browserCache;
  const nav = (typeof navigator !== "undefined" ? navigator : {}) as HwNavigator;
  if (!nav.createHandwritingRecognizer || typeof HandwritingStroke === "undefined") return (browserCache = Promise.resolve(null));
  browserCache = (async () => {
    try {
      if (nav.queryHandwritingRecognizer && !(await nav.queryHandwritingRecognizer({ languages: [lang] }))) return null;
      return await nav.createHandwritingRecognizer!({ languages: [lang] });
    } catch {
      return null;
    }
  })();
  return browserCache;
}

/** Lit une ligne de tracés avec le moteur du navigateur (null s'il n'y en a pas). */
export async function readWithBrowser(lines: Stroke[][], lang: "fr" | "en"): Promise<string[] | null> {
  const rec = await browserRecognizer(lang);
  if (!rec || typeof HandwritingStroke === "undefined") return null;
  const out: string[] = [];
  for (const line of lines) {
    const drawing = rec.startDrawing({ recognitionType: "text", textContext: "" });
    for (const s of line) {
      const hs = new HandwritingStroke();
      s.pts.forEach((p, i) => hs.addPoint({ x: p.x, y: p.y, t: p.t ?? i * 8 }));
      drawing.addStroke(hs);
    }
    const pred = await drawing.getPrediction();
    out.push(pred[0]?.text ?? "");
  }
  return out;
}

/** Place des traits dans l'image envoyée : x_image = (x - box.x) * k + pad. */
export interface Frame { box: Box; k: number; pad: number; w: number; h: number }

function draw(strokes: readonly Stroke[], k: number, color: boolean): { png: string; frame: Frame } | null {
  if (typeof document === "undefined" || !strokes.length) return null;
  const box = unionBox(strokes.map((s) => bbox(s.pts)));
  const pad = 24;
  // Pas plus de 2400 px de côté : on réduit l'échelle plutôt que de couper le dessin.
  k = Math.min(k, (2400 - 2 * pad) / Math.max(box.w, 1), (2400 - 2 * pad) / Math.max(box.h, 1));
  const w = Math.ceil(box.w * k + 2 * pad), h = Math.ceil(box.h * k + 2 * pad);
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, w, h);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const s of strokes) {
    ctx.strokeStyle = color && s.color ? s.color : "#000";
    ctx.lineWidth = color ? Math.max(2, Math.min(6, (s.width ?? 3) * k)) : 4;
    ctx.beginPath();
    s.pts.forEach((p, i) => {
      const x = (p.x - box.x) * k + pad, y = (p.y - box.y) * k + pad;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    if (s.pts.length === 1) ctx.lineTo((s.pts[0].x - box.x) * k + pad + 0.5, (s.pts[0].y - box.y) * k + pad);
    ctx.stroke();
  }
  return { png: canvas.toDataURL("image/png"), frame: { box, k, pad, w, h } };
}

/**
 * Image PNG des traits (noir sur blanc), mise à l'échelle pour une écriture d'environ 60 px
 * de haut : c'est ce qu'on envoie pour une lecture de l'écriture.
 */
export function renderPng(strokes: readonly Stroke[], textHeight: number): string | null {
  return draw(strokes, Math.min(6, Math.max(0.3, 60 / Math.max(textHeight, 1))), false)?.png ?? null;
}

/** Image de tout le dessin, environ 1600 px sur le grand côté, pour une analyse complète. */
export function renderDrawing(strokes: readonly Stroke[]): { png: string; frame: Frame } | null {
  if (!strokes.length) return null;
  const box = unionBox(strokes.map((s) => bbox(s.pts)));
  return draw(strokes, Math.min(3, Math.max(0.4, 1600 / Math.max(box.w, box.h, 1))), true);
}
