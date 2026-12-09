// « Apprendre mon écriture » : l'utilisateur trace quelques caractères entre deux lignes
// repères. Ces modèles passent avant ceux livrés avec l'application et rendent la lecture de
// SON écriture bien plus sûre. Ils suivent le compte d'un poste à l'autre.
import { type PointerEvent as RPointerEvent, useMemo, useRef, useState } from "react";
import type { InkSampleData } from "../../api";
import { t } from "../../i18n";
import { mergeSamples } from "../../ink/proposal";

const SETS: { key: string; label: () => string; chars: string }[] = [
  { key: "min", label: () => t("Minuscules"), chars: "abcdefghijklmnopqrstuvwxyz" },
  { key: "maj", label: () => t("Majuscules"), chars: "ABCDEFGHIJKLMNOPQRSTUVWXYZ" },
  { key: "chi", label: () => t("Chiffres et signes"), chars: "0123456789.:-/()+" },
  { key: "acc", label: () => t("Accents"), chars: "éèêàçùôî" },
];
// Repères de la case de saisie (en pixels) : haut des majuscules et ligne de base.
const W = 220, H = 260, TOP = 50, BASE = 190, UNIT = BASE - TOP;

type P = { x: number; y: number };

export function InkTraining({ samples, onClose, onSave }: {
  samples: InkSampleData[];
  onClose: () => void;
  onSave: (next: InkSampleData[]) => Promise<void>;
}) {
  const [set, setSet] = useState(SETS[0].key);
  const chars = useMemo(() => [...(SETS.find((s) => s.key === set)?.chars ?? "")], [set]);
  const [index, setIndex] = useState(0);
  const [strokes, setStrokes] = useState<P[][]>([]);
  const [added, setAdded] = useState<InkSampleData[]>([]);
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);
  const drawing = useRef<P[] | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  const ch = chars[index] ?? chars[0];
  const count = (c: string) => [...samples, ...added].filter((s) => s.ch === c).length;

  const at = (e: RPointerEvent<SVGSVGElement>): P => {
    const r = svg.current!.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * W, y: ((e.clientY - r.top) / r.height) * H };
  };
  function down(e: RPointerEvent<SVGSVGElement>) {
    e.currentTarget.setPointerCapture(e.pointerId);
    drawing.current = [at(e)];
    setStrokes((s) => [...s, drawing.current!]);
  }
  function move(e: RPointerEvent<SVGSVGElement>) {
    if (!drawing.current) return;
    drawing.current = [...drawing.current, at(e)];
    const cur = drawing.current;
    setStrokes((s) => [...s.slice(0, -1), cur]);
  }
  function up() { drawing.current = null; }

  function keep() {
    if (!strokes.length) return;
    // Repère de ligne : y = 0 en haut des majuscules, 1 sur la ligne de base ; x depuis le bord gauche du tracé.
    const left = Math.min(...strokes.flat().map((p) => p.x));
    const sample: InkSampleData = {
      ch,
      strokes: strokes.map((s) => s.slice(0, 200).flatMap((p) => [
        Math.round(((p.x - left) / UNIT) * 1000) / 1000, Math.round(((p.y - TOP) / UNIT) * 1000) / 1000,
      ])),
    };
    setAdded((a) => [...a, sample]);
    setStrokes([]);
    setIndex((i) => (i + 1) % chars.length);
  }
  async function save() {
    setSaving(true);
    try {
      await onSave(mergeSamples(samples, added));
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }
  async function forget() {
    if (!confirm(t("Oublier toute l'écriture apprise sur ce compte ?"))) return;
    setSaving(true);
    try { await onSave([]); onClose(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setSaving(false); }
  }

  return (
    <div className="palette-back" role="presentation">
      <div className="card stackv inktrain" role="dialog" aria-modal="true" aria-label={t("Apprendre mon écriture")}>
        <div className="row between">
          <h2>{t("Apprendre mon écriture")}</h2>
          <button className="link" onClick={onClose}>{t("Fermer")}</button>
        </div>
        <p className="note">{t("Tracez le caractère demandé entre les deux lignes, comme vous l'écrivez d'habitude. Deux ou trois exemplaires par caractère suffisent ; ils servent seulement à lire votre écriture, sur ce compte.")}</p>
        <div className="row wrap">
          {SETS.map((s) => (
            <button key={s.key} className={`btn ghost small${set === s.key ? " on" : ""}`} aria-pressed={set === s.key}
              onClick={() => { setSet(s.key); setIndex(0); setStrokes([]); }}>{s.label()}</button>
          ))}
        </div>
        <div className="row inktrain-main">
          <div className="stackv">
            <div className="inkchar" aria-live="polite">{ch}</div>
            <span className="note small">{t("{n} exemplaire(s) appris", { n: count(ch) })}</span>
          </div>
          <svg ref={svg} className="inkpad" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={t("Case de tracé du caractère {c}", { c: ch })}
            onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
            <line x1={0} x2={W} y1={TOP} y2={TOP} className="guide" />
            <line x1={0} x2={W} y1={TOP + UNIT * 0.45} y2={TOP + UNIT * 0.45} className="guide light" />
            <line x1={0} x2={W} y1={BASE} y2={BASE} className="guide" />
            {strokes.map((s, i) => (
              <polyline key={i} points={s.map((p) => `${p.x},${p.y}`).join(" ")} fill="none" strokeWidth={5} strokeLinecap="round" strokeLinejoin="round" className="ink" />
            ))}
          </svg>
        </div>
        <div className="row wrap">
          <button className="btn" disabled={!strokes.length} onClick={keep}>{t("Valider ce caractère")}</button>
          <button className="btn ghost" disabled={!strokes.length} onClick={() => setStrokes([])}>{t("Recommencer")}</button>
          <button className="btn ghost" onClick={() => { setStrokes([]); setIndex((i) => (i + 1) % chars.length); }}>{t("Passer")}</button>
        </div>
        <div className="charstrip" aria-label={t("Caractères de la série")}>
          {chars.map((c, i) => (
            <button key={c} className={`inkchip${i === index ? " on" : ""}${count(c) ? " done" : ""}`} onClick={() => { setIndex(i); setStrokes([]); }}
              title={t("{n} exemplaire(s) appris", { n: count(c) })}>{c}</button>
          ))}
        </div>
        {err && <p className="err" role="alert">{err}</p>}
        <div className="row between">
          <button className="link inkdanger" disabled={saving || !samples.length} onClick={() => void forget()}>{t("Oublier mon écriture")}</button>
          <button className="btn" disabled={saving || !added.length} onClick={() => void save()}>
            {t("Enregistrer {n} caractère(s)", { n: added.length })}
          </button>
        </div>
      </div>
    </div>
  );
}
