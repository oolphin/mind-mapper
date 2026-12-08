// Couleurs de repérage des tâches, sous-tâches, jalons, phases et interventions.
//
// Une couleur est enregistrée telle quelle (#rrggbb). À l'écran, elle ne sert jamais de fond plein :
// elle est mélangée à la surface du thème (color-mix en CSS), ce qui garde le texte lisible en clair
// comme en sombre, quelle que soit la teinte choisie. Une tâche sans couleur prend celle de son
// parent le plus proche qui en a une, en plus discret : colorer une phase suffit à repérer toute
// sa branche.
//
// Ce fichier n'a pas de dépendance, pour être testé tel quel (tests/couleurs.test.ts).

/** Teintes proposées d'office. Les noms sont des phrases françaises, traduites à l'affichage. */
export const PALETTE: readonly { hex: string; name: string }[] = [
  { hex: "#dc2626", name: "Rouge" },
  { hex: "#ea580c", name: "Orange" },
  { hex: "#d97706", name: "Ambre" },
  { hex: "#65a30d", name: "Vert pomme" },
  { hex: "#16a34a", name: "Vert" },
  { hex: "#0d9488", name: "Sarcelle" },
  { hex: "#0891b2", name: "Cyan" },
  { hex: "#2563eb", name: "Bleu" },
  { hex: "#4f46e5", name: "Indigo" },
  { hex: "#9333ea", name: "Violet" },
  { hex: "#db2777", name: "Rose" },
  { hex: "#64748b", name: "Ardoise" },
];

/** Jeux de teintes proposés d'office pour les tâches, au choix de l'administrateur. */
export type TaskPaletteKey = "standard" | "pastel" | "sobre" | "daltonien" | "aucune";
export const TASK_PALETTES: Record<Exclude<TaskPaletteKey, "aucune">, { label: string; colors: readonly { hex: string; name: string }[] }> = {
  standard: { label: "Vive (12 teintes)", colors: PALETTE },
  pastel: {
    label: "Pastel",
    colors: [
      { hex: "#f4a6a6", name: "Rouge" }, { hex: "#f8c39a", name: "Orange" }, { hex: "#f6dc8c", name: "Ambre" },
      { hex: "#c5e39a", name: "Vert pomme" }, { hex: "#a5dbb5", name: "Vert" }, { hex: "#9ed9d1", name: "Sarcelle" },
      { hex: "#a4d4ec", name: "Cyan" }, { hex: "#a9c1f5", name: "Bleu" }, { hex: "#bdb8f2", name: "Indigo" },
      { hex: "#d8b4f5", name: "Violet" }, { hex: "#f3b2d0", name: "Rose" }, { hex: "#c3cbd6", name: "Ardoise" },
    ],
  },
  sobre: {
    label: "Sobre",
    colors: [
      { hex: "#8c2f39", name: "Bordeaux" }, { hex: "#9a5b13", name: "Bronze" }, { hex: "#6b7a2a", name: "Olive" },
      { hex: "#2f6b4f", name: "Sapin" }, { hex: "#1f5f6b", name: "Pétrole" }, { hex: "#2b4c7e", name: "Marine" },
      { hex: "#51458a", name: "Aubergine" }, { hex: "#4b5563", name: "Anthracite" },
    ],
  },
  // Okabe-Ito : teintes qui restent distinctes pour les personnes daltoniennes.
  daltonien: {
    label: "Adaptée au daltonisme",
    colors: [
      { hex: "#e69f00", name: "Orange" }, { hex: "#56b4e9", name: "Bleu ciel" }, { hex: "#009e73", name: "Vert" },
      { hex: "#f0e442", name: "Jaune" }, { hex: "#0072b2", name: "Bleu" }, { hex: "#d55e00", name: "Vermillon" },
      { hex: "#cc79a7", name: "Rose" }, { hex: "#000000", name: "Noir" },
    ],
  },
};

const HEX = /^#[0-9a-f]{6}$/i;

/** Vrai pour une couleur que le serveur accepte (#rrggbb). */
export function isColor(v: unknown): v is string {
  return typeof v === "string" && HEX.test(v);
}

/** Couleur rangée comme le serveur la garde (minuscules), ou null si elle n'est pas valable. */
export function normalizeColor(v: string | null | undefined): string | null {
  const s = (v ?? "").trim().toLowerCase();
  if (HEX.test(s)) return s;
  // #abc → #aabbcc, pratique quand on colle une couleur courte
  if (/^#[0-9a-f]{3}$/.test(s)) return "#" + [...s.slice(1)].map((c) => c + c).join("");
  return null;
}

/** Nom de la teinte de la palette, ou null pour une couleur choisie librement. */
export function paletteName(hex: string | null | undefined): string | null {
  const h = normalizeColor(hex);
  return PALETTE.find((p) => p.hex === h)?.name ?? null;
}

export interface Tint {
  color: string;
  /** La couleur est celle de la tâche elle-même (false : elle vient d'un parent). */
  own: boolean;
  /** Tâche qui porte la couleur (elle-même ou le parent qui la donne). */
  from: string;
}

interface ColorNode { id: string; parent_id: string | null; color?: string | null }

/** Couleur affichée de chaque tâche : la sienne, sinon celle du parent le plus proche qui en a une. */
export function tints(nodes: readonly ColorNode[]): Map<string, Tint | null> {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const out = new Map<string, Tint | null>();
  for (const n of nodes) {
    if (out.has(n.id)) continue;
    // On monte jusqu'à une couleur (ou une tâche déjà résolue), puis on redescend en la donnant.
    // Montée bornée : une boucle dans les données ne doit pas figer la page.
    const chain: ColorNode[] = [];
    let cur: ColorNode | undefined = n;
    let found: Tint | null = null;
    for (let i = 0; cur && i < 200; i++) {
      if (out.has(cur.id)) {
        const done = out.get(cur.id) ?? null;
        found = done && { ...done, own: false };
        break;
      }
      const c = normalizeColor(cur.color);
      if (c) {
        out.set(cur.id, { color: c, own: true, from: cur.id });
        found = { color: c, own: false, from: cur.id };
        break;
      }
      chain.push(cur);
      cur = cur.parent_id ? byId.get(cur.parent_id) : undefined;
    }
    for (const c of chain) out.set(c.id, found);
  }
  return out;
}

/** Couleurs déjà utilisées dans l'intervention (hors palette), les plus fréquentes d'abord. */
export function usedColors(nodes: readonly ColorNode[], max = 6): string[] {
  const count = new Map<string, number>();
  const builtin = new Set(PALETTE.map((p) => p.hex));
  for (const n of nodes) {
    const c = normalizeColor(n.color);
    if (c && !builtin.has(c)) count.set(c, (count.get(c) ?? 0) + 1);
  }
  return [...count.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, max).map(([c]) => c);
}

// --- Saisie libre : hex, RGB, HSL, noms --------------------------------------------------------

export type RGB = [number, number, number];
export type HSL = [number, number, number];

export function hexToRgb(hex: string): RGB {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function rgbToHex([r, g, b]: RGB): string {
  return "#" + [r, g, b].map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("");
}

export function rgbToHsl([r, g, b]: RGB): HSL {
  const R = r / 255, G = g / 255, B = b / 255;
  const max = Math.max(R, G, B), min = Math.min(R, G, B), l = (max + min) / 2;
  if (max === min) return [0, 0, Math.round(l * 100)];
  const d = max - min;
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  const h = max === R ? (G - B) / d + (G < B ? 6 : 0) : max === G ? (B - R) / d + 2 : (R - G) / d + 4;
  return [Math.round(h * 60) % 360, Math.round(s * 100), Math.round(l * 100)];
}

export function hslToRgb([h, s, l]: HSL): RGB {
  const S = Math.max(0, Math.min(100, s)) / 100, L = Math.max(0, Math.min(100, l)) / 100;
  const k = (n: number) => (n + ((h % 360) + 360) % 360 / 30) % 12;
  const a = S * Math.min(L, 1 - L);
  const f = (n: number) => L - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return [f(0) * 255, f(8) * 255, f(4) * 255].map((v) => Math.round(v)) as RGB;
}

/** Quelques noms courants, en français et en anglais. */
const NAMED: Record<string, string> = {
  rouge: "#ff0000", red: "#ff0000", vert: "#008000", green: "#008000", bleu: "#0000ff", blue: "#0000ff",
  jaune: "#ffff00", yellow: "#ffff00", orange: "#ffa500", violet: "#800080", purple: "#800080", rose: "#ffc0cb",
  pink: "#ffc0cb", noir: "#000000", black: "#000000", blanc: "#ffffff", white: "#ffffff", gris: "#808080",
  gray: "#808080", grey: "#808080", marron: "#8b4513", brown: "#8b4513", cyan: "#00ffff", magenta: "#ff00ff",
  turquoise: "#40e0d0", marine: "#000080", navy: "#000080", or: "#ffd700", gold: "#ffd700", argent: "#c0c0c0",
  silver: "#c0c0c0", olive: "#808000", bordeaux: "#800020", indigo: "#4b0082", corail: "#ff7f50", coral: "#ff7f50",
};

const num = (v: string, max: number) => {
  const pct = v.endsWith("%");
  const n = parseFloat(v);
  if (!Number.isFinite(n)) return NaN;
  return pct ? (n / 100) * max : n;
};

/**
 * Lit une couleur saisie à la main et la rend en #rrggbb, ou null si elle n'est pas comprise.
 * Formats : #rgb, #rrggbb (dièse facultatif), rgb(12, 34, 56), « 12, 34, 56 » ou « 12 34 56 »,
 * hsl(210, 80%, 45%), et quelques noms (rouge, navy…). La transparence éventuelle est ignorée.
 */
export function parseColor(input: string | null | undefined): string | null {
  const s = (input ?? "").trim().toLowerCase();
  if (!s) return null;
  if (NAMED[s]) return NAMED[s];
  const hex = s.startsWith("#") ? s : /^[0-9a-f]{3}$|^[0-9a-f]{6}$/.test(s) ? "#" + s : null;
  if (hex) return normalizeColor(hex) ?? (/^#[0-9a-f]{8}$/.test(hex) ? hex.slice(0, 7) : null);
  const fn = /^(rgba?|hsla?)\s*\(([^)]*)\)$/.exec(s);
  const body = fn ? fn[2] : s;
  const parts = body.split(/[\s,/]+/).filter(Boolean);
  if (parts.length < 3 || parts.length > 4) return null;
  if (fn && fn[1].startsWith("hsl")) {
    const h = parseFloat(parts[0]), sat = parseFloat(parts[1]), l = parseFloat(parts[2]);
    if (![h, sat, l].every(Number.isFinite) || sat < 0 || sat > 100 || l < 0 || l > 100) return null;
    return rgbToHex(hslToRgb([h, sat, l]));
  }
  const rgb = parts.slice(0, 3).map((p) => num(p, 255));
  if (!rgb.every((v) => Number.isFinite(v) && v >= 0 && v <= 255)) return null;
  return rgbToHex(rgb as RGB);
}

export type ColorFormat = "hex" | "rgb" | "hsl";

/** La même couleur écrite dans le format demandé. */
export function formatColor(hex: string, format: ColorFormat): string {
  if (format === "hex") return hex;
  if (format === "rgb") return `rgb(${hexToRgb(hex).join(", ")})`;
  const [h, s, l] = rgbToHsl(hexToRgb(hex));
  return `hsl(${h}, ${s}%, ${l}%)`;
}

/** Couleurs proposées dans le choix d'une tâche : jeu prédéfini choisi, puis celles de l'organisation. */
export function offeredColors(settings: { palette: TaskPaletteKey; custom: { name: string; hex: string }[] }) {
  const base = settings.palette === "aucune" ? [] : TASK_PALETTES[settings.palette]?.colors ?? PALETTE;
  return {
    base: base.map((c) => ({ hex: c.hex, name: c.name, builtin: true })),
    custom: settings.custom.map((c) => ({ hex: c.hex, name: c.name || c.hex, builtin: false })),
  };
}

/**
 * Lit une liste collée, une couleur par ligne, avec un nom facultatif avant ou après :
 * « #ffd800 Jaune charte », « Bleu nuit ; rgb(20, 30, 70) », « 255 216 0 ». Lignes illisibles renvoyées à part.
 */
export function parseColorLines(text: string): { colors: { name: string; hex: string }[]; bad: string[] } {
  const colors: { name: string; hex: string }[] = [];
  const bad: string[] = [];
  const clean = (s: string) => s.replace(/^[\s;:=,\t-]+|[\s;:=,\t-]+$/g, "").slice(0, 40);
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const words = line.split(/\s+/);
    let found: { name: string; hex: string } | null = null;
    for (let i = words.length; i >= 1 && !found; i--) {
      const head = parseColor(clean(words.slice(0, i).join(" ")));
      if (head) { found = { hex: head, name: clean(words.slice(i).join(" ")) }; break; }
      const tail = parseColor(clean(words.slice(words.length - i).join(" ")));
      if (tail) found = { hex: tail, name: clean(words.slice(0, words.length - i).join(" ")) };
    }
    if (found) colors.push(found);
    else bad.push(line);
  }
  return { colors, bad };
}
