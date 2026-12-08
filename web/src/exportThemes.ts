// Thèmes de présentation des fichiers exportés (PowerPoint, PDF, Excel, rapport).
//
// Même calcul que le serveur (api/app/exports/themes.py) pour l'aperçu : la couleur du texte posé
// sur le fond garde au moins 4,5:1 de contraste sur toutes les couleurs du fond, et le fond du
// contenu (tableaux, graphiques) reste clair.
//
// Ce fichier n'a pas de dépendance, pour être testé tel quel (tests/themes-export.test.ts).

export type ExportStyle = "classique" | "uni" | "degrade" | "bandeau" | "diagonale";
export type ExportDirection = "horizontal" | "vertical" | "diagonal";
export type ExportBand = "haut" | "gauche" | "bas";
export type ExportFont = "calibri" | "arial" | "segoe" | "verdana" | "trebuchet" | "georgia";

export interface ExportTheme {
  key: string;
  name: string;
  style: ExportStyle;
  background: string;
  background2: string;
  direction: ExportDirection;
  band: ExportBand;
  accent: string | null;
  surface: string;
  text: string | null;
  scope: "tout" | "couverture";
  font: ExportFont;
}

export interface ExportThemes { items: ExportTheme[]; default: string; allow_custom: boolean }

/** Libellés (phrases françaises, traduites à l'affichage). */
export const STYLES: { id: ExportStyle; label: string; hint: string; colors: 1 | 2 }[] = [
  { id: "classique", label: "Classique", hint: "Fond blanc, filet et couverture à la couleur d'accent", colors: 1 },
  { id: "uni", label: "Fond uni", hint: "Une seule couleur de fond", colors: 1 },
  { id: "degrade", label: "Dégradé", hint: "Deux couleurs fondues l'une dans l'autre", colors: 2 },
  { id: "bandeau", label: "Bandeau", hint: "Un fond et un bandeau d'une seconde couleur", colors: 2 },
  { id: "diagonale", label: "Diagonale", hint: "Deux couleurs séparées en biais", colors: 2 },
];
export const FONTS: { id: ExportFont; label: string; css: string }[] = [
  { id: "calibri", label: "Calibri", css: "Calibri, Carlito, Inter, sans-serif" },
  { id: "arial", label: "Arial", css: "Arial, 'Liberation Sans', sans-serif" },
  { id: "segoe", label: "Segoe UI", css: "'Segoe UI', Inter, sans-serif" },
  { id: "verdana", label: "Verdana", css: "Verdana, 'DejaVu Sans', sans-serif" },
  { id: "trebuchet", label: "Trebuchet MS", css: "'Trebuchet MS', sans-serif" },
  { id: "georgia", label: "Georgia", css: "Georgia, 'DejaVu Serif', serif" },
];

export const WHITE = "#ffffff";
export const DARK = "#111827";
export const INK = "#1f2933";
export const MIN_CONTRAST = 4.5;
export const MIN_SURFACE_LUM = 0.6;

const HEX = /^#[0-9a-f]{6}$/i;
const rgb = (c: string): [number, number, number] => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16)) as [number, number, number];

export function lum(c: string): number {
  const ch = (v: number) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; };
  const [r, g, b] = rgb(c);
  return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
}

export function contrast(a: string, b: string): number {
  const la = lum(a), lb = lum(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

export function mix(a: string, b: string, ratio: number): string {
  const x = rgb(a), y = rgb(b);
  return "#" + x.map((v, i) => Math.round(v * (1 - ratio) + y[i] * ratio).toString(16).padStart(2, "0")).join("");
}

const worst = (c: string, backs: string[]) => Math.min(...backs.map((b) => contrast(c, b)));

/** Texte lisible sur toutes ces couleurs : celui demandé s'il atteint 4,5:1, sinon blanc, presque noir ou noir. */
export function readableOn(backs: string[], wanted?: string | null): string {
  if (wanted && HEX.test(wanted) && worst(wanted, backs) >= MIN_CONTRAST) return wanted.toLowerCase();
  return [WHITE, DARK, "#000000"].reduce((best, c) => (worst(c, backs) > worst(best, backs) ? c : best));
}

export function inkOn(color: string, background = WHITE): string {
  const target = lum(background) > 0.18 ? DARK : WHITE;
  let ink = color;
  for (let i = 0; i < 24; i++) {
    if (contrast(ink, background) >= MIN_CONTRAST) return ink;
    ink = mix(ink, target, 0.12);
  }
  return target;
}

export function softText(text: string, backs: string[]): string {
  const avg = backs.length === 1 ? backs[0] : mix(backs[0], backs[backs.length - 1], 0.5);
  for (const r of [0.3, 0.2, 0.1]) {
    const c = mix(text, avg, r);
    if (worst(c, backs) >= MIN_CONTRAST) return c;
  }
  return text;
}

export interface Look {
  accent: string; accentInk: string; head: string; onHead: string; soft: string;
  surface: string; ink: string; muted: string;
  text: string; textMuted: string; textForced: boolean;
  /** Plus mauvais contraste du texte sur le fond (≥ 4,5 attendu). */
  textContrast: number;
  plain: boolean; font: string;
}

/** Couleurs de fond sous le texte de couverture. */
export function coverColors(th: ExportTheme, accent: string): string[] {
  if (th.style === "classique") return [accent];
  if (th.style === "degrade") return [th.background, mix(th.background, th.background2, 0.5), th.background2];
  return [th.background];
}

export function resolveLook(th: ExportTheme, appAccent: string): Look {
  const accent = (th.accent || appAccent || "#2563eb").toLowerCase();
  const surface = th.surface;
  const ink = contrast(INK, surface) >= MIN_CONTRAST ? INK : DARK;
  const head = mix(accent, "#000000", 0.2);
  const backs = coverColors(th, accent);
  const text = readableOn(backs, th.text);
  return {
    accent, accentInk: inkOn(accent, surface), head, onHead: readableOn([head]), soft: mix(accent, surface, 0.9),
    surface, ink, muted: softText(ink, [surface]),
    text, textMuted: softText(text, backs), textForced: !!th.text && text !== th.text.toLowerCase(),
    textContrast: Math.round(worst(text, backs) * 100) / 100,
    plain: th.style === "classique" || th.scope === "couverture",
    font: FONTS.find((f) => f.id === th.font)?.css ?? FONTS[0].css,
  };
}

/** Fond de la couverture en CSS (aperçu ; le PDF utilise le même dessin). */
export function coverBackground(th: ExportTheme, accent: string): string {
  const a = th.background, b = th.background2;
  switch (th.style) {
    case "classique": return accent;
    case "uni": return a;
    case "degrade": return `linear-gradient(${{ horizontal: "90deg", vertical: "180deg", diagonal: "135deg" }[th.direction]}, ${a}, ${b})`;
    case "bandeau": {
      const side = { haut: "180deg", gauche: "90deg", bas: "0deg" }[th.band];
      const size = th.band === "gauche" ? "22%" : "26%";
      return `linear-gradient(${side}, ${b} 0, ${b} ${size}, ${a} ${size}, ${a} 100%)`;
    }
    default: return `linear-gradient(150deg, ${a} 0, ${a} 64%, ${b} 64%, ${b} 100%)`;
  }
}

/** Fond d'une page intérieure en CSS (bandeau fin, diagonale réduite à un coin). */
export function pageBackground(th: ExportTheme, accent: string): string {
  if (th.style === "classique" || th.scope === "couverture") return WHITE;
  const a = th.background, b = th.background2;
  if (th.style === "bandeau") {
    const side = { haut: "180deg", gauche: "90deg", bas: "0deg" }[th.band];
    return `linear-gradient(${side}, ${b} 0, ${b} 4%, ${a} 4%, ${a} 100%)`;
  }
  if (th.style === "diagonale") return `linear-gradient(210deg, ${b} 0, ${b} 12%, ${a} 12%, ${a} 100%)`;
  return coverBackground(th, accent);
}

/** Erreurs qui empêchent l'enregistrement (le serveur refuse les mêmes). */
export function themeProblems(th: ExportTheme): string[] {
  const out: string[] = [];
  if (!th.name.trim()) out.push("Le thème doit avoir un nom.");
  for (const c of [th.background, th.background2, th.surface, th.accent, th.text]) {
    if (c !== null && !HEX.test(c)) out.push("Une couleur n'est pas au format #rrggbb.");
  }
  if (HEX.test(th.surface) && lum(th.surface) < MIN_SURFACE_LUM) {
    out.push("Le fond du contenu doit rester clair : tableaux et graphiques y sont posés.");
  }
  return [...new Set(out)];
}

/** Clé libre dérivée d'un nom : « Charte client » → « charte-client », « charte-client-2 »… */
export function themeKey(name: string, taken: readonly string[]): string {
  const base = name.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 32) || "theme";
  let key = base, n = 2;
  while (taken.includes(key)) key = `${base}-${n++}`;
  return key;
}

export function blankTheme(taken: readonly string[], name = "Nouveau thème"): ExportTheme {
  return {
    key: themeKey(name, taken), name, style: "uni", background: "#1e3a8a", background2: "#0ea5e9",
    direction: "diagonal", band: "gauche", accent: null, surface: WHITE, text: null, scope: "tout", font: "calibri",
  };
}

export function duplicateTheme(th: ExportTheme, taken: readonly string[], suffix = "copie"): ExportTheme {
  const name = `${th.name} (${suffix})`.slice(0, 60);
  return { ...th, name, key: themeKey(name, taken) };
}

/** Thème choisi par l'utilisateur pour ses exports (gardé dans le navigateur). */
const KEY = "mm.exporttheme";
const CUSTOM = "mm.exporttheme.custom";
export interface ExportChoice { key: string | null; custom: ExportTheme | null }

export function readChoice(store: Pick<Storage, "getItem"> | null): ExportChoice {
  try {
    const key = store?.getItem(KEY) ?? null;
    const raw = store?.getItem(CUSTOM);
    const custom = raw ? (JSON.parse(raw) as ExportTheme) : null;
    return { key, custom: custom && typeof custom === "object" && HEX.test(custom.background ?? "") ? custom : null };
  } catch {
    return { key: null, custom: null };
  }
}

export function writeChoice(store: Pick<Storage, "setItem" | "removeItem"> | null, c: ExportChoice): void {
  try {
    if (c.key) store?.setItem(KEY, c.key); else store?.removeItem(KEY);
    if (c.custom) store?.setItem(CUSTOM, JSON.stringify(c.custom)); else store?.removeItem(CUSTOM);
  } catch { /* navigation privée */ }
}

/** Thème réellement utilisé : le choix s'il existe encore, sinon celui par défaut. */
export function pickTheme(themes: ExportThemes, key: string | null): ExportTheme {
  return themes.items.find((x) => x.key === key) ?? themes.items.find((x) => x.key === themes.default) ?? themes.items[0];
}
