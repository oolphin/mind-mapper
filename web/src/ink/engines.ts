// Moteurs de lecture de l'écriture, du plus discret au plus puissant.
//
// 1. Moteur intégré (handwriting.ts) : toujours là, rien ne sort du navigateur.
// 2. Moteur du navigateur (API Handwriting Recognition) : présent sur certains navigateurs
//    Chromium (ChromeOS notamment) ; la reconnaissance se fait sur l'appareil.
// 3. Moteur renforcé : un modèle de vision hébergé par l'administrateur (désactivé par défaut).
//    Seule l'image des traits d'écriture lui est envoyée.
import { bbox, type Stroke, unionBox } from "./geometry.ts";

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

/**
 * Image PNG des traits (noir sur blanc), mise à l'échelle pour une écriture d'environ 60 px
 * de haut : c'est ce qu'on envoie au moteur renforcé.
 */
export function renderPng(strokes: readonly Stroke[], textHeight: number): string | null {
  if (typeof document === "undefined" || !strokes.length) return null;
  const box = unionBox(strokes.map((s) => bbox(s.pts)));
  const k = Math.min(6, Math.max(0.3, 60 / Math.max(textHeight, 1)));
  const pad = 24;
  const w = Math.min(2400, Math.ceil(box.w * k + 2 * pad)), h = Math.min(2400, Math.ceil(box.h * k + 2 * pad));
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = "#000";
  ctx.lineWidth = 4;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const s of strokes) {
    ctx.beginPath();
    s.pts.forEach((p, i) => {
      const x = (p.x - box.x) * k + pad, y = (p.y - box.y) * k + pad;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    if (s.pts.length === 1) ctx.lineTo((s.pts[0].x - box.x) * k + pad + 0.5, (s.pts[0].y - box.y) * k + pad);
    ctx.stroke();
  }
  return canvas.toDataURL("image/png");
}
