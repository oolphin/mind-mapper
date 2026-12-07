import type { State } from "../progress";
import { t } from "../i18n";

/**
 * Anneau d'avancement. La couleur suit l'état (mêmes couleurs que les tuiles, donc le thème
 * et la personnalisation des états), le pourcentage est écrit au centre.
 */
export function ProgressRing({ pct, state, size = 32, stroke, label }: {
  pct: number; state: State; size?: number; stroke?: number; label?: string;
}) {
  const w = stroke ?? Math.max(3, Math.round(size / 9));
  const r = (size - w) / 2;
  const c = 2 * Math.PI * r;
  const text = t("{pct} %", { pct });
  return (
    <svg className={`ring r-${state}${pct >= 100 ? " full" : ""}`} width={size} height={size} viewBox={`0 0 ${size} ${size}`}
      role="img" aria-label={label ?? t("Avancement : {pct} %", { pct })}>
      <title>{label ?? t("Avancement : {pct} %", { pct })}</title>
      <circle className="track" cx={size / 2} cy={size / 2} r={r} strokeWidth={w} />
      <circle className="arc" cx={size / 2} cy={size / 2} r={r} strokeWidth={w}
        strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      {size >= 28 && (
        <text x="50%" y="50%" dominantBaseline="central" textAnchor="middle" style={{ fontSize: Math.round(size * (pct >= 100 ? 0.27 : 0.3)) }}>
          {pct >= 100 ? "✓" : text.replace(/\s/g, "")}
        </text>
      )}
    </svg>
  );
}
