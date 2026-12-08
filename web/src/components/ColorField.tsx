// Champ de couleur réutilisable : aperçu + sélecteur du navigateur, et saisie libre en hex, RGB ou HSL.
//
// La saisie est lue par parseColor (#rgb, #rrggbb, rgb(…), « 12, 34, 56 », hsl(…), quelques noms) et la
// valeur rendue est toujours #rrggbb. Le format d'affichage choisi est gardé pour tous les champs.
import { useEffect, useState } from "react";
import { type ColorFormat, formatColor, parseColor } from "../colors";
import { t } from "../i18n";

const KEY = "mm.colorfmt";
const FORMATS: ColorFormat[] = ["hex", "rgb", "hsl"];
let shared: ColorFormat = (() => {
  try {
    const v = localStorage.getItem(KEY) as ColorFormat | null;
    return v && FORMATS.includes(v) ? v : "hex";
  } catch { return "hex"; }
})();
const listeners = new Set<(f: ColorFormat) => void>();
function setShared(f: ColorFormat) {
  shared = f;
  try { localStorage.setItem(KEY, f); } catch { /* navigation privée */ }
  listeners.forEach((l) => l(f));
}

/** Choix du format d'affichage (hex, RGB, HSL), commun à tous les champs de couleur. */
export function ColorFormatSelect() {
  const [fmt, setFmt] = useState(shared);
  useEffect(() => { listeners.add(setFmt); return () => { listeners.delete(setFmt); }; }, []);
  return (
    <label className="cfmt">{t("Afficher les codes en")}
      <select value={fmt} aria-label={t("Format d'affichage des couleurs")} onChange={(e) => setShared(e.target.value as ColorFormat)}>
        {FORMATS.map((f) => <option key={f} value={f}>{f.toUpperCase()}</option>)}
      </select>
    </label>
  );
}

export function ColorField({ value, onChange, label, compact = false }: {
  value: string; onChange: (hex: string) => void; label: string; compact?: boolean;
}) {
  const [fmt, setFmt] = useState(shared);
  useEffect(() => { listeners.add(setFmt); return () => { listeners.delete(setFmt); }; }, []);
  const hex = parseColor(value) ?? "#000000";
  const shown = formatColor(hex, fmt);
  // Pendant la saisie, le texte tapé reste tel quel ; sinon on affiche la valeur dans le format choisi.
  const [editing, setEditing] = useState<string | null>(null);
  const text = editing ?? shown;
  const parsed = parseColor(text);
  const commit = () => {
    if (parsed && parsed !== hex) onChange(parsed);
    return parsed ?? hex;
  };
  return (
    <span className={`colorfield${compact ? " compact" : ""}`}>
      <input type="color" value={hex} aria-label={t("{label} : choisir dans le nuancier", { label })}
        onChange={(e) => onChange(e.target.value)} />
      <input type="text" value={text} spellCheck={false} maxLength={40}
        aria-label={t("{label} : code (hex, RGB ou HSL)", { label })} aria-invalid={!parsed}
        title={t("Formats acceptés : #1a63c4, rgb(26, 99, 196), 26, 99, 196, hsl(214, 77%, 44%)")}
        onFocus={() => setEditing(shown)} onChange={(e) => setEditing(e.target.value)}
        onBlur={() => { commit(); setEditing(null); }}
        onKeyDown={(e) => {
          if (e.key === "Enter") { e.preventDefault(); setEditing(formatColor(commit(), fmt)); }
          if (e.key === "Escape") setEditing(shown);
        }} />
      {!compact && (
        <select value={fmt} aria-label={t("Format d'affichage des couleurs")} onChange={(e) => setShared(e.target.value as ColorFormat)}>
          {FORMATS.map((f) => <option key={f} value={f}>{f.toUpperCase()}</option>)}
        </select>
      )}
    </span>
  );
}
