// Langue de l'interface : français par défaut, anglais au choix.
//
// Le texte reste écrit en français dans le code : t("Se connecter") rend la phrase telle quelle
// en français, et sa traduction (en.ts) en anglais. Une phrase oubliée dans en.ts s'affiche en
// français plutôt que de casser l'écran. Les valeurs variables s'écrivent {nom} :
// t("Bonjour {name}", { name }).
//
// Ordre de choix : la langue enregistrée sur le compte, sinon celle gardée par ce navigateur,
// sinon celle du navigateur au premier accès (anglais si c'est sa première langue connue),
// sinon le français.
import { useSyncExternalStore } from "react";
import { EN } from "./en";

export type Lang = "fr" | "en";
export const LANGS: { code: Lang; label: string; short: string }[] = [
  { code: "fr", label: "Français", short: "FR" },
  { code: "en", label: "English", short: "EN" },
];
const KEY = "mm-lang";

function fromBrowser(): Lang {
  const list = navigator.languages?.length ? navigator.languages : [navigator.language];
  for (const l of list) {
    const p = (l || "").slice(0, 2).toLowerCase();
    if (p === "fr" || p === "en") return p;
  }
  return "fr";
}

function initial(): Lang {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "fr" || saved === "en") return saved;
  } catch { /* stockage local refusé : on suit le navigateur */ }
  return fromBrowser();
}

let current: Lang = initial();
const listeners = new Set<() => void>();
document.documentElement.lang = current;

export const lang = () => current;
/** Locale des dates et nombres : en anglais, format britannique (jour/mois, 24 h), plus proche des usages européens. */
export const locale = () => (current === "en" ? "en-GB" : "fr-FR");

export function setLang(l: Lang) {
  try { localStorage.setItem(KEY, l); } catch { /* rien */ }
  if (l === current) return;
  current = l;
  document.documentElement.lang = l;
  listeners.forEach((f) => f());
}

export function useLang(): Lang {
  return useSyncExternalStore(
    (f) => { listeners.add(f); return () => listeners.delete(f); },
    () => current,
  );
}

export function t(fr: string, vars?: Record<string, string | number>): string {
  const text = current === "en" ? (EN[fr] ?? fr) : fr;
  return vars ? text.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m)) : text;
}

// Dates et nombres dans la langue choisie
export const fmtDate = (d: string | number | Date, o: Intl.DateTimeFormatOptions = {}) =>
  new Date(d).toLocaleDateString(locale(), o);
export const fmtDateTime = (d: string | number | Date, o: Intl.DateTimeFormatOptions = {}) =>
  new Date(d).toLocaleString(locale(), o);
export const fmtNumber = (n: number, o: Intl.NumberFormatOptions = {}) => n.toLocaleString(locale(), o);
