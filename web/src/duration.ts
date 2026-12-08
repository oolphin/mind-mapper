// Durées saisies et affichées en heures et minutes : « 90 », « 1h30 », « 1:30 », « 2 h », « 45 min ».
import { t } from "./i18n";

/** Minutes lues dans un texte. null : champ vide. NaN : saisie illisible. */
export function parseDuration(text: string): number | null {
  const s = text.trim().toLowerCase().replace(",", ".");
  if (!s) return null;
  if (/^\d+$/.test(s)) return Number(s);
  let m = s.match(/^(\d+):(\d{1,2})$/);
  if (m) return Number(m[1]) * 60 + Number(m[2]);
  m = s.match(/^(?:(\d+(?:\.\d+)?)\s*(?:j|d|jours?|days?))?\s*(?:(\d+(?:\.\d+)?)\s*h(?:eures?|ours?)?)?\s*(?:(\d+)\s*(?:m|mn|min|minutes?)?)?$/);
  if (m && (m[1] || m[2] || m[3])) {
    return Math.round(Number(m[1] ?? 0) * 1440 + Number(m[2] ?? 0) * 60 + Number(m[3] ?? 0));
  }
  return NaN;
}

/** 0 → « 0 min », 90 → « 1 h 30 », 1500 → « 1 j 1 h ». */
export function fmtDuration(min: number): string {
  if (min < 60) return t("{n} min", { n: min });
  const d = Math.floor(min / 1440), h = Math.floor((min % 1440) / 60), m = min % 60;
  const parts: string[] = [];
  if (d) parts.push(t("{n} j", { n: d }));
  if (h) parts.push(t("{n} h", { n: h }));
  if (m) parts.push(d ? t("{n} min", { n: m }) : String(m).padStart(2, "0"));
  return parts.join(" ");
}

/** Valeur d'un champ datetime-local (heure locale) à partir d'une date ISO, et retour. */
export function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
export const fromLocalInput = (v: string): string | null => (v ? new Date(v).toISOString() : null);

/** Temps de travail en heures, sans passer aux jours : 90 → « 1 h 30 », 1500 → « 25 h ». */
export function fmtHours(min: number): string {
  const sign = min < 0 ? "−" : "";
  const a = Math.abs(Math.round(min));
  if (a < 60) return sign + t("{n} min", { n: a });
  const h = Math.floor(a / 60), m = a % 60;
  return sign + (m ? `${t("{n} h", { n: h })} ${String(m).padStart(2, "0")}` : t("{n} h", { n: h }));
}

/** Date du jour au format a-m-j (heure locale), pour les champs date et la feuille de temps. */
export function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
