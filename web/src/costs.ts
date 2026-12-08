// Modules Coûts et Portefeuille : logique pure (formats, saisie, tri et filtres), testée sans navigateur.
// Les montants sont calculés par le serveur ; ici on les affiche et on prépare la saisie.

export type CostState = "ok" | "attention" | "depasse" | "sans_budget";
export type Health = "vert" | "orange" | "rouge" | "termine";

export const COST_STATE_LABEL: Record<CostState, string> = {
  ok: "Dans le budget", attention: "À surveiller", depasse: "Budget dépassé", sans_budget: "Sans budget",
};
export const HEALTH_LABEL: Record<Health, string> = {
  vert: "En bonne voie", orange: "À surveiller", rouge: "En difficulté", termine: "Terminé",
};
/** Raisons de la santé d'un projet, codes envoyés par le serveur. */
export const REASON_LABEL: Record<string, string> = {
  bloque: "une tâche est bloquée",
  fin_depassee: "la fin prévue est dépassée",
  budget_depasse: "le budget est dépassé",
  retard: "des tâches sont en retard",
  fin_proche: "la fin approche avec moins de la moitié du travail fait",
  budget_alerte: "le budget atteint le seuil d'alerte",
};
export const CURRENCIES = ["EUR", "USD", "GBP", "CHF", "CAD", "XOF", "XAF", "MAD", "TND", "DZD", "JPY", "AUD"] as const;
const NO_DECIMALS = new Set(["XOF", "XAF", "JPY"]);

/** 12 345,50 € en français, €12,345.50 en anglais. */
export function formatMoney(value: number | null | undefined, currency: string, lang: "fr" | "en" = "fr"): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const digits = NO_DECIMALS.has(currency) ? 0 : 2;
  try {
    return new Intl.NumberFormat(lang === "en" ? "en-GB" : "fr-FR", {
      style: "currency", currency, minimumFractionDigits: digits, maximumFractionDigits: digits,
    }).format(value);
  } catch {
    return `${value.toFixed(digits)} ${currency}`;
  }
}

/** Saisie d'un montant : « 1 234,50 », « 1234.5 », « 1,234.50 », « 2 000 € ». Vide = null, illisible ou négatif = undefined. */
export function parseAmount(text: string): number | null | undefined {
  let s = text.replace(/[\s  €$£¥]|CHF|EUR|USD|XOF|XAF/gi, "");
  if (!s) return null;
  const comma = s.lastIndexOf(","), dot = s.lastIndexOf(".");
  if (comma >= 0 && dot >= 0) {
    // Le dernier séparateur est la virgule décimale, l'autre sépare les milliers
    s = comma > dot ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  } else if (comma >= 0) {
    s = /,\d{3}$/.test(s) && s.indexOf(",") !== comma ? s.replace(/,/g, "") : s.replace(",", ".");
  }
  if (!/^\d+(\.\d+)?$/.test(s)) return undefined;
  const v = Number(s);
  return Number.isFinite(v) && v <= 1e9 ? Math.round(v * 100) / 100 : undefined;
}

/** Heures saisies (« 1,5 », « 2h30 », « 90 min ») en minutes ; vide = null, illisible = undefined. */
export function parseHours(text: string): number | null | undefined {
  const s = text.trim().toLowerCase().replace(",", ".");
  if (!s) return null;
  let m = s.match(/^(\d+)\s*h\s*(\d{1,2})?$/);
  if (m) return Number(m[1]) * 60 + Number(m[2] ?? 0);
  m = s.match(/^(\d+)\s*min$/);
  if (m) return Number(m[1]);
  if (/^\d+(\.\d+)?$/.test(s)) return Math.round(Number(s) * 60);
  return undefined;
}

export function minutesToHours(min: number | null | undefined): string {
  if (min === null || min === undefined) return "";
  const h = min / 60;
  return Number.isInteger(h) ? String(h) : h.toFixed(2).replace(/0$/, "");
}

/** Part dépensée, bornée à 0-100 pour la jauge (le texte garde la vraie valeur). */
export function meterPct(pct: number | null | undefined): number {
  if (pct === null || pct === undefined) return 0;
  return Math.max(0, Math.min(100, pct));
}

// --- Portefeuille ---------------------------------------------------------------------------

export interface PortfolioRow {
  id: string; code: string; title: string; kind: string; color: string | null; state: string; pct: number;
  window_start: string | null; window_end: string | null; tasks: number; done: number; late: number; blocked: number;
  next_due: string | null; teams: { id: string; name: string; color: string | null }[]; leads: string[];
  health: Health; reasons: string[];
  costs: { budget: number | null; planned: number; actual: number; forecast: number; consumed_pct: number | null; state: CostState } | null;
}

export interface PortfolioFilter {
  text: string; team: string; health: Health | ""; kind: string; hideDone: boolean;
}
export const EMPTY_FILTER: PortfolioFilter = { text: "", team: "", health: "", kind: "", hideDone: false };

export type PortfolioSort = "health" | "end" | "pct" | "code" | "budget";
const HEALTH_RANK: Record<Health, number> = { rouge: 0, orange: 1, vert: 2, termine: 3 };

export function filterPortfolio(rows: PortfolioRow[], f: PortfolioFilter): PortfolioRow[] {
  const q = f.text.trim().toLowerCase();
  return rows.filter((r) =>
    (!q || `${r.code} ${r.title} ${r.leads.join(" ")}`.toLowerCase().includes(q))
    && (!f.team || (f.team === "-" ? r.teams.length === 0 : r.teams.some((t) => t.id === f.team)))
    && (!f.health || r.health === f.health)
    && (!f.kind || r.kind === f.kind)
    && (!f.hideDone || r.health !== "termine"));
}

export function sortPortfolio(rows: PortfolioRow[], by: PortfolioSort): PortfolioRow[] {
  const end = (r: PortfolioRow) => (r.window_end ? Date.parse(r.window_end) : Number.POSITIVE_INFINITY);
  const cmp: Record<PortfolioSort, (a: PortfolioRow, b: PortfolioRow) => number> = {
    health: (a, b) => HEALTH_RANK[a.health] - HEALTH_RANK[b.health] || end(a) - end(b),
    end: (a, b) => end(a) - end(b),
    pct: (a, b) => a.pct - b.pct,
    code: (a, b) => a.code.localeCompare(b.code),
    budget: (a, b) => (b.costs?.budget ?? -1) - (a.costs?.budget ?? -1),
  };
  return [...rows].sort((a, b) => cmp[by](a, b) || a.code.localeCompare(b.code));
}

/** Chiffres du bandeau : nombre de projets par santé, avancement moyen, sommes des budgets visibles. */
export function portfolioTotals(rows: PortfolioRow[]) {
  const by: Record<Health, number> = { vert: 0, orange: 0, rouge: 0, termine: 0 };
  let budget = 0, actual = 0, forecast = 0, withCosts = 0;
  for (const r of rows) {
    by[r.health] += 1;
    if (r.costs) {
      withCosts += 1;
      budget += r.costs.budget ?? 0;
      actual += r.costs.actual;
      forecast += r.costs.forecast;
    }
  }
  const pct = rows.length ? Math.round(rows.reduce((s, r) => s + r.pct, 0) / rows.length) : 0;
  return { count: rows.length, by, pct, budget, actual, forecast, withCosts };
}

export function isPortfolioFilter(v: unknown): v is PortfolioFilter {
  if (!v || typeof v !== "object") return false;
  const f = v as Record<string, unknown>;
  return typeof f.text === "string" && typeof f.team === "string" && typeof f.kind === "string"
    && typeof f.hideDone === "boolean" && (f.health === "" || (typeof f.health === "string" && f.health in HEALTH_RANK));
}

export function isPortfolioSort(v: unknown): v is PortfolioSort {
  return v === "health" || v === "end" || v === "pct" || v === "code" || v === "budget";
}
