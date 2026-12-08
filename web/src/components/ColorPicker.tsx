// Choix de la couleur de repérage d'une tâche, d'une phase ou d'une intervention.
//
// Une pastille ouvre une petite fenêtre : la palette, les couleurs libres déjà utilisées dans
// l'intervention, un sélecteur libre (avec saisie #rrggbb) et « Sans couleur ». Les teintes ne sont
// jamais posées en fond plein : la feuille de style les mélange à la surface du thème.
import { type CSSProperties, useEffect, useState } from "react";
import { ORG_COLORS } from "../api";
import { normalizeColor, offeredColors, paletteName, parseColor, TASK_PALETTES } from "../colors";
import { t } from "../i18n";
import { Popover, usePop } from "./Popover";

/** Nom lisible d'une couleur : celui donné par l'organisation, puis celui d'une palette, sinon son code. */
export function colorLabel(hex: string): string {
  const org = ORG_COLORS.custom.find((c) => c.hex === hex)?.name;
  if (org) return org;
  const name = paletteName(hex)
    ?? Object.values(TASK_PALETTES).flatMap((p) => p.colors).find((c) => c.hex === hex)?.name;
  return name ? t(name) : hex;
}

/** Simple pastille de couleur, pour les listes et les tableaux. */
export function Swatch({ color, inherited = false, size = 10, title }: {
  color: string | null | undefined; inherited?: boolean; size?: number; title?: string;
}) {
  const c = normalizeColor(color);
  if (!c) return null;
  return (
    <span className={`swatch${inherited ? " inh" : ""}`} style={{ ["--c" as string]: c, width: size, height: size }}
      title={title ?? (inherited ? t("Couleur héritée : {name}", { name: colorLabel(c) }) : colorLabel(c))} aria-hidden="true" />
  );
}

/** Contenu de la fenêtre de choix, réutilisé dans le panneau et sur les lignes des vues. */
export function ColorChoices({ value, used = [], inheritedFrom, onPick }: {
  value: string | null | undefined; used?: string[]; inheritedFrom?: string | null; onPick: (c: string | null) => void;
}) {
  const cur = normalizeColor(value);
  const [free, setFree] = useState(cur ?? "#2563eb");
  const [text, setText] = useState(cur ?? "");
  useEffect(() => { if (cur) { setFree(cur); setText(cur); } }, [cur]);
  const typed = parseColor(text);
  const offer = offeredColors(ORG_COLORS);
  const shown = new Set([...offer.base, ...offer.custom].map((c) => c.hex));
  const usedOthers = used.filter((c) => !shown.has(c) && (ORG_COLORS.allow_free || shown.has(c)));
  const sw = (hex: string, name: string) => (
    <button key={hex} type="button" className={`sw${cur === hex ? " on" : ""}`} style={{ ["--c" as string]: hex }}
      aria-pressed={cur === hex} title={name} aria-label={name} onClick={() => onPick(hex)} />
  );
  return (
    <div className="mmcolor">
      {offer.base.length > 0 && (
        <div className="swgrid" role="group" aria-label={t("Palette")}>
          {offer.base.map((p) => sw(p.hex, t(p.name)))}
        </div>
      )}
      {offer.custom.length > 0 && (
        <>
          <p className="mh">{t("Couleurs de l'organisation")}</p>
          <div className="swgrid" role="group" aria-label={t("Couleurs de l'organisation")}>
            {offer.custom.map((p) => sw(p.hex, p.name))}
          </div>
        </>
      )}
      {usedOthers.length > 0 && (
        <>
          <p className="mh">{t("Déjà utilisées ici")}</p>
          <div className="swgrid" role="group" aria-label={t("Déjà utilisées ici")}>
            {usedOthers.map((c) => sw(c, c))}
          </div>
        </>
      )}
      {ORG_COLORS.allow_free && <>
      <p className="mh">{t("Autre couleur")}</p>
      <div className="swfree">
        <input type="color" value={free} aria-label={t("Choisir une couleur libre")}
          onChange={(e) => { setFree(e.target.value); setText(e.target.value); }} />
        <input type="text" value={text} placeholder="#1a63c4" maxLength={40} spellCheck={false}
          aria-label={t("Code de la couleur (hex, RGB ou HSL)")} aria-invalid={text !== "" && !typed}
          title={t("Formats acceptés : #1a63c4, rgb(26, 99, 196), 26, 99, 196, hsl(214, 77%, 44%)")}
          onChange={(e) => { setText(e.target.value); const n = parseColor(e.target.value); if (n) setFree(n); }}
          onKeyDown={(e) => { if (e.key === "Enter" && typed) onPick(typed); }} />
        <button type="button" className="btn sm" disabled={!typed || typed === cur} onClick={() => typed && onPick(typed)}>
          {t("Appliquer")}
        </button>
      </div>
      </>}
      <button type="button" className="btn ghost sm swnone" disabled={!cur} onClick={() => onPick(null)}>
        <span className="swatch nocolor" aria-hidden="true" />{t("Sans couleur")}
      </button>
      {!cur && inheritedFrom && (
        <p className="note small">{t("Sans couleur propre, elle prend celle de « {title} ».", { title: inheritedFrom })}</p>
      )}
    </div>
  );
}

/** Pastille cliquable qui ouvre le choix de couleur (simple pastille si on ne peut pas modifier). */
export function ColorButton({ value, inherited, inheritedFrom, used, title, canEdit, onPick, withLabel = false }: {
  value: string | null | undefined;
  /** Couleur affichée faute de couleur propre (celle d'un parent). */
  inherited?: string | null;
  inheritedFrom?: string | null;
  used?: string[];
  /** Nom de l'élément, pour les libellés d'accessibilité. */
  title: string;
  canEdit: boolean;
  onPick: (c: string | null) => void;
  withLabel?: boolean;
}) {
  const [at, toggle, close] = usePop();
  const own = normalizeColor(value);
  const shown = own ?? normalizeColor(inherited);
  const label = own
    ? t("Couleur de « {title} » : {name}", { title, name: colorLabel(own) })
    : t("Choisir une couleur pour « {title} »", { title });
  const dot = shown
    ? <span className={`swatch${own ? "" : " inh"}`} style={{ ["--c" as string]: shown }} aria-hidden="true" />
    : <span className="swatch nocolor" aria-hidden="true" />;
  const text = withLabel ? <span>{own ? colorLabel(own) : shown ? t("Héritée") : t("Aucune")}</span> : null;
  if (!canEdit) {
    return shown ? <span className="colorbtn ro" title={label}>{dot}{text}</span> : null;
  }
  return (
    <>
      <button type="button" className={`colorbtn${withLabel ? " wl" : ""}`} onClick={toggle} aria-haspopup="dialog"
        aria-expanded={!!at} aria-label={label} title={label}>
        {dot}{text}
      </button>
      {at && (
        <Popover anchor={at} onClose={close} label={t("Couleur de « {title} »", { title })}>
          <ColorChoices value={own} used={used} inheritedFrom={inheritedFrom}
            onPick={(c) => { close(); at.focus(); if (c !== own) onPick(c); }} />
        </Popover>
      )}
    </>
  );
}

/** Classe et style d'une ligne (ou d'une carte) d'une vue, selon sa couleur affichée. */
export function tintProps(tint: { color: string; own: boolean } | null | undefined, base: "tinted-row" | "tinted-card" | "tinted-chip"): {
  className: string; style: CSSProperties | undefined;
} {
  if (!tint) return { className: "", style: undefined };
  return { className: tint.own ? base : `${base} inh`, style: { ["--c" as string]: tint.color } };
}

/** Pastille devant le nom d'une tâche dans les vues (rien si elle n'a pas de couleur). */
export function TintDot({ tint }: { tint: { color: string; own: boolean } | null | undefined }) {
  return tint ? <Swatch color={tint.color} inherited={!tint.own} /> : null;
}
