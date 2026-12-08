// Aperçu d'un thème d'export : la couverture et une page intérieure, en miniature.
//
// Les couleurs viennent du même calcul que le serveur (exportThemes.ts) : ce qu'on voit ici est ce
// que donneront la présentation, le dossier PDF et le rapport.
import type { CSSProperties } from "react";
import { coverBackground, type ExportTheme, pageBackground, resolveLook } from "../exportThemes";
import { t } from "../i18n";

export function ExportThemePreview({ theme, accent, title, small = false }: {
  theme: ExportTheme; accent: string; title?: string; small?: boolean;
}) {
  const look = resolveLook(theme, accent);
  const band = theme.style === "bandeau" ? theme.band : null;
  const cover: CSSProperties = { background: coverBackground(theme, look.accent), color: look.text, fontFamily: look.font };
  const page: CSSProperties = { background: pageBackground(theme, look.accent), fontFamily: look.font };
  const head: CSSProperties = { color: look.plain ? look.accentInk : look.text };
  return (
    <div className={`xtprev${small ? " small" : ""}`} aria-hidden="true">
      <div className={`xtslide cover${band ? ` band-${band}` : ""}${theme.style === "diagonale" ? " diag" : ""}`} style={cover}>
        <span className="kick" style={{ color: look.textMuted }}>{t("Point de pilotage")}</span>
        <b>{title || t("Bascule du site de Lyon")}</b>
        <span className="sub" style={{ color: look.textMuted }}>LYO-REIP</span>
      </div>
      {!small && (
        <div className="xtslide inner" style={page}>
          {look.plain && <i className="rule" style={{ background: look.accent }} />}
          <span className="ttl" style={head}>{t("Synthèse")}</span>
          <div className={`panel${look.plain ? " flat" : ""}`} style={{ background: look.surface, color: look.ink }}>
            <div className="tiles">
              {["29 %", "14", "3"].map((v) => <span key={v} style={{ background: look.soft, color: look.accentInk }}>{v}</span>)}
            </div>
            <div className="table">
              <span className="th" style={{ background: look.head, color: look.onHead }} />
              <span /><span /><span />
            </div>
            <div className="bars">
              {[70, 45, 85, 30].map((w) => <i key={w} style={{ width: `${w}%`, background: look.accent }} />)}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
