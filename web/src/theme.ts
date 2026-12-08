/**
 * Moteur de thème.
 *
 * L'administrateur choisit une palette, une couleur principale, des arrondis, une densité et des polices
 * (rubrique « theme » de la personnalisation). Chaque utilisateur choisit son mode : clair, sombre ou
 * système. On en déduit toutes les variables CSS de l'interface, posées par setProperty (CSSOM) : aucune
 * balise style n'est injectée, ce qui reste compatible avec une CSP stricte.
 *
 * Les couleurs dérivées sont recalculées pour garder un contraste AA (4,5:1 pour le texte, 3:1 pour
 * les éléments graphiques), même si l'administrateur choisit une couleur principale très claire.
 */
import { useSyncExternalStore } from "react";

export type Mode = "light" | "dark";
export type ModePref = Mode | "system";
export interface Palette { bg: string; surface: string; ink: string; muted: string; line: string }
export interface Theme {
  default_mode: ModePref;
  allow_user_mode: boolean;
  preset: string;
  accent: string;
  light: Palette | null;
  dark: Palette | null;
  radius: number;
  density: "compacte" | "confortable" | "aeree";
  font: "inter" | "manrope" | "atkinson" | "systeme";
  heading_font: "space-grotesk" | "inter" | "manrope" | "atkinson" | "systeme";
  motion: boolean;
  /** Palettes créées par l'administrateur, choisies comme les palettes prêtes à l'emploi (clé perso-…). */
  palettes?: CustomPalette[];
}
export interface CustomPalette { key: string; label: string; light: Palette; dark: Palette }
export type StatusColors = Record<string, { color: string }>;

export const DEFAULT_THEME: Theme = {
  default_mode: "system", allow_user_mode: true, preset: "glacier", accent: "#ff2e7e",
  light: null, dark: null, radius: 12, density: "confortable", font: "inter", heading_font: "space-grotesk", motion: true,
  palettes: [],
};

/** Palettes prêtes à l'emploi. « glacier » reprend la charte d'origine de l'application. */
export const PRESETS: Record<string, { label: string; light: Palette; dark: Palette }> = {
  glacier: {
    label: "Glacier",
    light: { bg: "#e9f3f6", surface: "#ffffff", ink: "#0a2530", muted: "#46636f", line: "#c9dde4" },
    dark: { bg: "#06171e", surface: "#0c2430", ink: "#e2f0f4", muted: "#93b2bd", line: "#1f4352" },
  },
  ardoise: {
    label: "Ardoise",
    light: { bg: "#f1f2f5", surface: "#ffffff", ink: "#161a22", muted: "#535b6b", line: "#d6d9e0" },
    dark: { bg: "#101217", surface: "#181b22", ink: "#e8eaef", muted: "#9aa1ae", line: "#2b303b" },
  },
  foret: {
    label: "Forêt",
    light: { bg: "#eef3ee", surface: "#fbfdfb", ink: "#132219", muted: "#4c6153", line: "#cfdcd2" },
    dark: { bg: "#0b1510", surface: "#122019", ink: "#e3efe6", muted: "#97b0a0", line: "#243a2d" },
  },
  sable: {
    label: "Sable",
    light: { bg: "#f5f1ea", surface: "#fffdf9", ink: "#2a2118", muted: "#6a5c4c", line: "#e2d8c9" },
    dark: { bg: "#17130e", surface: "#211b14", ink: "#f1e9dd", muted: "#b3a38e", line: "#3a3025" },
  },
  minuit: {
    label: "Minuit",
    light: { bg: "#eef0fb", surface: "#ffffff", ink: "#16183a", muted: "#545a85", line: "#d4d8f0" },
    dark: { bg: "#0b0c1f", surface: "#13152e", ink: "#e6e8fb", muted: "#a0a5d0", line: "#2a2d52" },
  },
  contraste: {
    label: "Contraste élevé",
    light: { bg: "#ffffff", surface: "#ffffff", ink: "#000000", muted: "#2b2b2b", line: "#5c5c5c" },
    dark: { bg: "#000000", surface: "#0a0a0a", ink: "#ffffff", muted: "#d6d6d6", line: "#8a8a8a" },
  },
};

export const FONTS: Record<Theme["heading_font"], { label: string; stack: string }> = {
  "space-grotesk": { label: "Space Grotesk", stack: '"Space Grotesk Variable", "Inter Variable", system-ui, sans-serif' },
  inter: { label: "Inter", stack: '"Inter Variable", system-ui, -apple-system, "Segoe UI", sans-serif' },
  manrope: { label: "Manrope", stack: '"Manrope Variable", system-ui, sans-serif' },
  atkinson: { label: "Atkinson Hyperlegible (lisibilité)", stack: '"Atkinson Hyperlegible", system-ui, sans-serif' },
  systeme: { label: "Police du système", stack: 'system-ui, -apple-system, "Segoe UI", Roboto, Ubuntu, Cantarell, sans-serif' },
};

const DENSITY = { compacte: 0.8, confortable: 1, aeree: 1.2 } as const;
export const DENSITY_LABEL: Record<Theme["density"], string> = { compacte: "Compacte", confortable: "Confortable", aeree: "Aérée" };
export const MODE_LABEL: Record<ModePref, string> = { light: "Clair", dark: "Sombre", system: "Système" };

/* ---------- Couleurs ---------- */

type RGB = [number, number, number];
const hex2rgb = (h: string): RGB => {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};
const rgb2hex = (c: RGB) => "#" + c.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("");
/** Mélange a vers b ; t = 0 donne a, t = 1 donne b. */
export const mix = (a: string, b: string, t: number) => {
  const x = hex2rgb(a), y = hex2rgb(b);
  return rgb2hex([0, 1, 2].map((i) => x[i] + (y[i] - x[i]) * t) as RGB);
};
const lum = (h: string) => {
  const [r, g, b] = hex2rgb(h).map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
/** Rapport de contraste WCAG entre deux couleurs (1 à 21). */
export const contrast = (a: string, b: string) => {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};
/** Rapproche color de toward jusqu'à atteindre le contraste demandé contre bg. */
export function ensure(color: string, bg: string, ratio: number, toward: string): string {
  if (contrast(color, bg) >= ratio) return color;
  for (let t = 0.05; t <= 1; t += 0.05) {
    const c = mix(color, toward, t);
    if (contrast(c, bg) >= ratio) return c;
  }
  return toward;
}
const isHex = (v: unknown): v is string => typeof v === "string" && /^#[0-9a-fA-F]{6}$/.test(v);

export function paletteOf(t: Theme, mode: Mode): Palette {
  const own = mode === "light" ? t.light : t.dark;
  if (own) return own;
  const custom = t.palettes?.find((c) => c.key === t.preset);
  return (custom ?? PRESETS[t.preset] ?? PRESETS.glacier)[mode];
}

/** Toutes les variables CSS d'un thème pour un mode donné. */
export function tokens(t: Theme, mode: Mode, statuses?: StatusColors): Record<string, string> {
  const p = paletteOf(t, mode);
  const dark = mode === "dark";
  const accent = isHex(t.accent) ? t.accent : DEFAULT_THEME.accent;
  const white = "#ffffff", black = "#000000";
  // Texte posé sur la couleur principale : blanc ou encre, le plus lisible des deux.
  const onAccent = contrast(white, accent) >= contrast("#0a0a0a", accent) ? white : "#0a0a0a";
  // Couleur principale utilisable comme texte ou bordure sur les surfaces.
  const accentInk = ensure(accent, p.surface, 4.5, dark ? white : black);
  const sunken = mix(p.bg, dark ? black : p.ink, dark ? 0.25 : 0.035);
  const raised = mix(p.surface, p.ink, dark ? 0.06 : 0.035);
  // Bandeau du haut : sombre dans les deux modes, c'est la signature de l'application.
  const chrome = dark ? mix(p.bg, black, 0.35) : ensure(p.ink, white, 12, black);
  const onChrome = "#f2f7f9";
  const chromeMuted = ensure(mix(onChrome, chrome, 0.35), chrome, 4.5, onChrome);
  const d = DENSITY[t.density] ?? 1;
  const r = Math.max(0, Math.min(24, t.radius));
  const out: Record<string, string> = {
    "--bg": p.bg, "--surface": p.surface, "--raised": raised, "--sunken": sunken,
    "--ink": p.ink, "--muted": ensure(p.muted, p.surface, 4.5, p.ink),
    "--line": p.line, "--line-strong": ensure(mix(p.line, p.ink, 0.25), p.surface, 3, p.ink),
    "--accent": accent, "--accent-ink": accentInk, "--on-accent": onAccent,
    "--accent-soft": mix(p.surface, accent, dark ? 0.18 : 0.1),
    "--accent-line": ensure(mix(p.surface, accent, 0.55), p.surface, 3, accentInk),
    "--chrome": chrome, "--on-chrome": onChrome, "--chrome-muted": chromeMuted,
    "--chrome-line": mix(chrome, onChrome, 0.16), "--chrome-grid": mix(chrome, onChrome, 0.07), "--chrome-raised": mix(chrome, onChrome, 0.08),
    "--danger": ensure(dark ? "#ff6b81" : "#c3102b", p.surface, 4.5, dark ? white : black),
    "--success": ensure(dark ? "#45d6a0" : "#0b7a55", p.surface, 4.5, dark ? white : black),
    "--shadow-rgb": dark ? "0 0 0" : hex2rgb(ensure(p.ink, white, 10, black)).join(" "),
    "--shadow-k": dark ? "0.5" : "0.08",
    "--radius": `${r}px`, "--radius-sm": `${Math.round(r * 0.6)}px`, "--radius-lg": `${Math.round(r * 1.4)}px`,
    "--d": String(d), "--control": `${Math.round(44 * (d === 1 ? 1 : d < 1 ? 0.86 : 1.08))}px`,
    "--font-body": (FONTS[t.font] ?? FONTS.inter).stack,
    "--font-head": (FONTS[t.heading_font] ?? FONTS["space-grotesk"]).stack,
    "--motion": t.motion ? "1" : "0",
  };
  // Compatibilité avec les anciennes variables, encore lues par quelques règles.
  Object.assign(out, { "--panel": p.surface, "--soft": raised, "--pink": accent, "--pinkink": accentInk });
  // États des tâches : une pastille doit rester visible (3:1) sur la surface du mode courant.
  for (const [k, v] of Object.entries(statuses ?? {})) {
    if (isHex(v.color)) out[`--st-${k}`] = ensure(v.color, p.surface, 3, dark ? white : black);
  }
  return out;
}

export function applyTokens(el: HTMLElement, vars: Record<string, string>) {
  for (const [k, v] of Object.entries(vars)) el.style.setProperty(k, v);
}

/* ---------- État partagé : thème du site, préférence de l'utilisateur, mode effectif ---------- */

const KEY_PREF = "mm.theme.mode";
const KEY_SITE = "mm.theme.site";
const media = typeof matchMedia === "function" ? matchMedia("(prefers-color-scheme: dark)") : null;

function readJSON<T>(key: string): T | null {
  try { const v = localStorage.getItem(key); return v ? (JSON.parse(v) as T) : null; } catch { return null; }
}
const isPref = (v: unknown): v is ModePref => v === "light" || v === "dark" || v === "system";

const state = {
  site: { ...DEFAULT_THEME, ...(readJSON<Partial<Theme>>(KEY_SITE) ?? {}) } as Theme,
  statuses: (readJSON<{ statuses?: StatusColors }>(KEY_SITE + ".st")?.statuses ?? {}) as StatusColors,
  pref: ((): ModePref | null => { const v = readJSON<unknown>(KEY_PREF); return isPref(v) ? v : null; })(),
  draft: null as Theme | null,
  mode: "light" as Mode,
};
const listeners = new Set<() => void>();
let snapshot = { mode: state.mode, pref: "system" as ModePref, allowUser: true };

function effectivePref(): ModePref {
  const t = state.draft ?? state.site;
  return t.allow_user_mode && state.pref ? state.pref : t.default_mode;
}

function render() {
  const t = state.draft ?? state.site;
  const pref = effectivePref();
  const mode: Mode = pref === "system" ? (media?.matches ? "dark" : "light") : pref;
  state.mode = mode;
  const root = document.documentElement;
  root.dataset.mode = mode;
  root.dataset.motion = t.motion ? "on" : "off";
  root.style.setProperty("color-scheme", mode);
  applyTokens(root, tokens(t, mode, state.statuses));
  snapshot = { mode, pref, allowUser: t.allow_user_mode };
  listeners.forEach((l) => l());
}

media?.addEventListener("change", render);

/** Thème de l'installation, reçu avec la personnalisation publique. */
export function setSiteTheme(t: Theme | undefined, statuses: StatusColors) {
  state.site = { ...DEFAULT_THEME, ...(t ?? {}) };
  state.statuses = statuses;
  try {
    localStorage.setItem(KEY_SITE, JSON.stringify(state.site));
    localStorage.setItem(KEY_SITE + ".st", JSON.stringify({ statuses }));
  } catch { /* stockage indisponible : le thème s'appliquera après le chargement */ }
  render();
}

/** Préférence de l'utilisateur (null : suivre le choix de l'administrateur). */
export function setModePref(p: ModePref | null) {
  state.pref = p;
  try { if (p) localStorage.setItem(KEY_PREF, JSON.stringify(p)); else localStorage.removeItem(KEY_PREF); } catch { /* ignoré */ }
  render();
}

/** Aperçu en direct pendant l'édition du thème ; null rend le thème enregistré. */
export function previewTheme(t: Theme | null) {
  state.draft = t;
  render();
}

export function currentStatuses() { return state.statuses; }

/** Premier rendu, avant même la réponse du serveur, avec le dernier thème connu. */
export function bootTheme() { render(); }

export function useTheme() {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => snapshot);
}
