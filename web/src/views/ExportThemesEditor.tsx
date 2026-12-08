// Personnalisation : thèmes de présentation des fichiers exportés (PowerPoint, PDF, Excel, rapport).
//
// L'administrateur crée, modifie, duplique ou supprime des thèmes et en choisit un par défaut.
// Chacun choisit ensuite le sien dans le bouton Exporter.
import { useEffect, useState } from "react";
import { APP_ACCENT, ORG_COLORS } from "../api";
import { offeredColors } from "../colors";
import { ColorField, ColorFormatSelect } from "../components/ColorField";
import { ExportThemePreview } from "../components/ExportThemePreview";
import {
  blankTheme, duplicateTheme, type ExportBand, type ExportDirection, type ExportFont, type ExportStyle,
  type ExportTheme, type ExportThemes, FONTS, resolveLook, STYLES, themeProblems,
} from "../exportThemes";
import { t } from "../i18n";

/** Pastilles des couleurs proposées (jeu choisi et couleurs de l'organisation), pour remplir un champ d'un clic. */
function Swatches({ onPick, label }: { onPick: (hex: string) => void; label: string }) {
  const { base, custom } = offeredColors(ORG_COLORS);
  const all = [...custom, ...base];
  if (!all.length) return null;
  return (
    <span className="xtsw" role="group" aria-label={label}>
      {all.map((c) => (
        <button key={c.hex} type="button" className="sw" style={{ ["--c" as string]: c.hex }}
          title={`${t(c.name)} ${c.hex}`} aria-label={`${t(c.name)} ${c.hex}`} onClick={() => onPick(c.hex)} />
      ))}
    </span>
  );
}

function ColorRow({ label, value, onChange, hint }: { label: string; value: string; onChange: (hex: string) => void; hint?: string }) {
  return (
    <div className="field xtcolor">
      <span className="lbl">{label}</span>
      <ColorField compact label={label} value={value} onChange={onChange} />
      <Swatches label={t("Couleurs proposées pour « {label} »", { label })} onPick={onChange} />
      {hint && <small className="note">{hint}</small>}
    </div>
  );
}

const COLOR1: Record<ExportStyle, string> = {
  classique: "Fond", uni: "Couleur du fond", degrade: "Couleur de départ", bandeau: "Couleur du fond", diagonale: "Couleur du fond",
};
const COLOR2: Record<ExportStyle, string> = {
  classique: "", uni: "", degrade: "Couleur d'arrivée", bandeau: "Couleur du bandeau", diagonale: "Couleur de la partie en biais",
};

/** Réglages d'un thème. Sert aussi dans le bouton Exporter pour ajuster un export. */
export function ExportThemeFields({ value, onChange, compact = false }: {
  value: ExportTheme; onChange: (th: ExportTheme) => void; compact?: boolean;
}) {
  const set = (patch: Partial<ExportTheme>) => onChange({ ...value, ...patch });
  const look = resolveLook(value, APP_ACCENT.value);
  const style = STYLES.find((s) => s.id === value.style) ?? STYLES[0];
  return (
    <div className="stackv xtfields">
      <div className="field">
        <span className="lbl">{t("Style du fond")}</span>
        <div className="xtstyles" role="radiogroup" aria-label={t("Style du fond")}>
          {STYLES.map((s) => (
            <button key={s.id} type="button" role="radio" aria-checked={value.style === s.id} className="palset"
              title={t(s.hint)} onClick={() => set({ style: s.id })}>
              <ExportThemePreview small theme={{ ...value, style: s.id }} accent={APP_ACCENT.value} title={t(s.label)} />
              {t(s.label)}
            </button>
          ))}
        </div>
        <small className="note">{t(style.hint)}</small>
      </div>
      {value.style !== "classique" && (
        <div className="xtgrid">
          <ColorRow label={t(COLOR1[value.style])} value={value.background} onChange={(background) => set({ background })} />
          {style.colors === 2 && (
            <ColorRow label={t(COLOR2[value.style])} value={value.background2} onChange={(background2) => set({ background2 })} />
          )}
          {value.style === "degrade" && (
            <label className="field">
              <span className="lbl">{t("Sens du dégradé")}</span>
              <select value={value.direction} onChange={(e) => set({ direction: e.target.value as ExportDirection })}>
                <option value="horizontal">{t("De gauche à droite")}</option>
                <option value="vertical">{t("De haut en bas")}</option>
                <option value="diagonal">{t("En diagonale")}</option>
              </select>
            </label>
          )}
          {value.style === "bandeau" && (
            <label className="field">
              <span className="lbl">{t("Place du bandeau")}</span>
              <select value={value.band} onChange={(e) => set({ band: e.target.value as ExportBand })}>
                <option value="gauche">{t("À gauche")}</option>
                <option value="haut">{t("En haut")}</option>
                <option value="bas">{t("En bas")}</option>
              </select>
            </label>
          )}
        </div>
      )}
      <div className="xtgrid">
        <div className="field xtcolor">
          <label className="inline">
            <input type="checkbox" checked={value.accent === null}
              onChange={(e) => set({ accent: e.target.checked ? null : APP_ACCENT.value })} />
            {t("Accent : couleur principale de l'application")}
          </label>
          {value.accent !== null && (
            <>
              <ColorField compact label={t("Couleur d'accent")} value={value.accent} onChange={(accent) => set({ accent })} />
              <Swatches label={t("Couleurs proposées pour « {label} »", { label: t("Couleur d'accent") })} onPick={(accent) => set({ accent })} />
            </>
          )}
          <small className="note">{t("Titres, filets, en-têtes de tableaux et barres des graphiques.")}</small>
        </div>
        {!compact && (
          <div className="field xtcolor">
            <label className="inline">
              <input type="checkbox" checked={value.text === null}
                onChange={(e) => set({ text: e.target.checked ? null : look.text })} />
              {t("Texte sur le fond : automatique")}
            </label>
            {value.text !== null && <ColorField compact label={t("Couleur du texte sur le fond")} value={value.text} onChange={(text) => set({ text })} />}
            <small className={look.textForced ? "err" : "note"} role="status">
              {look.textForced
                ? t("Cette couleur de texte serait illisible sur ce fond : la couleur automatique sera utilisée à la place.")
                : t("Contraste du texte : {n}:1 (4,5:1 au minimum).", { n: look.textContrast.toFixed(1).replace(".", ",") })}
            </small>
          </div>
        )}
        {!compact && (
          <ColorRow label={t("Fond du contenu")} value={value.surface} onChange={(surface) => set({ surface })}
            hint={t("Sous les tableaux et graphiques. Il reste clair pour la lecture et l'impression.")} />
        )}
      </div>
      <div className="xtgrid">
        {value.style !== "classique" && (
          <div className="field">
            <span className="lbl">{t("Fond appliqué")}</span>
            <div className="menu row" role="radiogroup" aria-label={t("Fond appliqué")}>
              <label className="inline"><input type="radio" checked={value.scope === "tout"} onChange={() => set({ scope: "tout" })} />{t("Sur toutes les pages")}</label>
              <label className="inline"><input type="radio" checked={value.scope === "couverture"} onChange={() => set({ scope: "couverture" })} />{t("Sur la couverture seulement")}</label>
            </div>
          </div>
        )}
        <label className="field">
          <span className="lbl">{t("Police")}</span>
          <select value={value.font} onChange={(e) => set({ font: e.target.value as ExportFont })}>
            {FONTS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
          </select>
        </label>
      </div>
    </div>
  );
}

export function ExportThemesEditor({ value, busy, save }: { value: ExportThemes; busy: boolean; save: (v: ExportThemes) => void }) {
  const [v, setV] = useState(value);
  const [sel, setSel] = useState(value.default);
  useEffect(() => { setV(value); setSel((s) => (value.items.some((x) => x.key === s) ? s : value.default)); }, [value]);
  const dirty = JSON.stringify(v) !== JSON.stringify(value);
  const cur = v.items.find((x) => x.key === sel) ?? v.items[0];
  const keys = v.items.map((x) => x.key);
  const problems = v.items.flatMap((x) => themeProblems(x).map((p) => `${x.name || x.key} : ${t(p)}`));
  const setCur = (th: ExportTheme) => setV({ ...v, items: v.items.map((x) => (x.key === cur.key ? th : x)) });
  const add = (th: ExportTheme) => { setV({ ...v, items: [...v.items, th] }); setSel(th.key); };
  function remove() {
    if (v.items.length <= 1 || !confirm(t("Supprimer le thème « {name} » ?", { name: cur.name }))) return;
    const items = v.items.filter((x) => x.key !== cur.key);
    setV({ ...v, items, default: v.default === cur.key ? items[0].key : v.default });
    setSel(items[0].key);
  }
  return (
    <>
      <p className="note">{t("Couleurs et style de la présentation PowerPoint, du dossier PDF, du classeur Excel et du rapport. Chacun choisit son thème au moment d'exporter ; celui marqué « par défaut » sert quand on n'a rien choisi.")}</p>
      <div className="xtlist" role="listbox" aria-label={t("Thèmes d'export")}>
        {v.items.map((x) => (
          <button key={x.key} type="button" role="option" aria-selected={x.key === cur.key} className="xtcard" onClick={() => setSel(x.key)}>
            <ExportThemePreview small theme={x} accent={APP_ACCENT.value} title={x.name} />
            <span className="nm">{x.name}</span>
            {x.key === v.default && <span className="badge">{t("Par défaut")}</span>}
          </button>
        ))}
      </div>
      <div className="row wrap">
        <button type="button" className="btn ghost sm" disabled={v.items.length >= 30} onClick={() => add(blankTheme(keys, t("Nouveau thème")))}>{t("Nouveau thème")}</button>
        <button type="button" className="btn ghost sm" disabled={v.items.length >= 30} onClick={() => add(duplicateTheme(cur, keys, t("copie")))}>{t("Dupliquer")}</button>
        <button type="button" className="btn ghost sm" disabled={cur.key === v.default} onClick={() => setV({ ...v, default: cur.key })}>{t("Utiliser par défaut")}</button>
        <button type="button" className="btn ghost sm" disabled={v.items.length <= 1} onClick={remove}>{t("Supprimer")}</button>
        <ColorFormatSelect />
      </div>
      <div className="xtedit">
        <div className="stackv">
          <label className="field">
            <span className="lbl">{t("Nom du thème")}</span>
            <input value={cur.name} maxLength={60} onChange={(e) => setCur({ ...cur, name: e.target.value })} />
          </label>
          <ExportThemeFields value={cur} onChange={setCur} />
        </div>
        <div className="xtbig">
          <span className="lbl">{t("Aperçu")}</span>
          <ExportThemePreview theme={cur} accent={APP_ACCENT.value} />
        </div>
      </div>
      <label className="inline">
        <input type="checkbox" checked={v.allow_custom} onChange={(e) => setV({ ...v, allow_custom: e.target.checked })} />
        {t("Permettre à chacun d'ajuster les couleurs le temps d'un export (rien n'est enregistré)")}
      </label>
      {problems.map((p) => <p key={p} className="err">{p}</p>)}
      <div className="row">
        <button className="btn" disabled={!dirty || busy || problems.length > 0} onClick={() => save(v)}>{t("Enregistrer")}</button>
        <button className="btn ghost" disabled={!dirty} onClick={() => setV(value)}>{t("Annuler les modifications")}</button>
      </div>
    </>
  );
}
