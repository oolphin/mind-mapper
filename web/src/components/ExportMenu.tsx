// Bouton « Exporter » de la barre d'outils : classeur Excel, dossier PDF, présentation
// PowerPoint ou CSV, pour un comité de validation ou de pilotage.
//
// Chaque vue publie ce qu'elle affiche (tâches filtrées, dans l'ordre de l'écran, et colonnes
// visibles) avec useExportScope ; le bouton l'envoie tel quel au serveur.
import { createContext, type ReactNode, useContext, useEffect, useState } from "react";
import { api, APP_ACCENT, EXPORT_THEMES, type ExportBody, type ExportFormat } from "../api";
import { type ExportChoice, type ExportTheme, pickTheme, readChoice, writeChoice } from "../exportThemes";
import { ExportThemeFields } from "../views/ExportThemesEditor";
import { ExportThemePreview } from "./ExportThemePreview";
import { CompanyTemplatePreview, useCompanyTemplates } from "../views/CompanyTemplates";
import { knownTemplate, templateIdOf, templateKey } from "../companyTemplates";
import type { CompanyTemplate } from "../api";
import { exportBody, type ExportScope } from "../exportScope";
import { t } from "../i18n";
import { Icon, type IconName } from "./Icon";
import { Popover, usePop } from "./Popover";

const ScopeContext = createContext<((s: ExportScope | null) => void) | null>(null);

/** Entoure les vues : elles y déclarent ce qu'elles affichent, la barre d'outils le lit. */
export function ExportScopeProvider({ onScope, children }: { onScope: (s: ExportScope | null) => void; children: ReactNode }) {
  return <ScopeContext.Provider value={onScope}>{children}</ScopeContext.Provider>;
}

/** Une vue déclare ce qu'elle affiche. */
export function useExportScope(scope: ExportScope | null) {
  const set = useContext(ScopeContext);
  const key = scope ? JSON.stringify(scope) : "";
  useEffect(() => { set?.(scope); }, [key, set]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => set?.(null), [set]);
}

/** Valeur de choix « thème ajusté pour mes exports ». */
export const ADJUSTED = "__ajuste";
const store = () => { try { return localStorage; } catch { return null; } };

/** Clé du thème à demander pour un PDF lu par lien (rapport, PV) : le thème choisi, ou celui d'où part l'ajustement. */
export function chosenThemeKey(): string | null {
  const c = readChoice(store());
  return c.key === ADJUSTED ? c.custom?.key ?? null : c.key;
}

/** Choix du thème de présentation, dans le bouton Exporter. */
function ThemeChooser({ choice, setChoice, templates }: {
  choice: ExportChoice; setChoice: (c: ExportChoice) => void; templates: CompanyTemplate[];
}) {
  const themes = EXPORT_THEMES;
  if (!themes.items.length) return null;
  const adjusted = choice.key === ADJUSTED && themes.allow_custom;
  // Modèle retenu : celui choisi, ou celui réglé par défaut quand on n'a rien choisi.
  const ordinary = !!choice.key && !templateIdOf(choice.key);
  const tpl = adjusted || ordinary ? null : knownTemplate(choice.key, templates) ?? knownTemplate(themes.default, templates);
  const base = pickTheme(themes, adjusted ? choice.custom?.key ?? null : choice.key);
  const custom: ExportTheme = choice.custom && themes.allow_custom ? choice.custom : { ...base };
  return (
    <div className="xtchoose">
      <p className="mh">{t("Présentation")}</p>
      {templates.length > 0 && (
        <div className="xtlist mini" role="radiogroup" aria-label={t("Modèles de la société")}>
          {templates.map((x) => (
            <button key={x.id} type="button" role="radio" aria-checked={tpl?.id === x.id} className="xtcard"
              title={t("Modèle de la société : {name}", { name: x.name })} onClick={() => setChoice({ key: templateKey(x.id), custom: choice.custom })}>
              <CompanyTemplatePreview small tpl={x} />
              <span className="nm">{x.name}{templateKey(x.id) === themes.default && <small> · {t("par défaut")}</small>}</span>
            </button>
          ))}
        </div>
      )}
      <div className="xtlist mini" role="radiogroup" aria-label={t("Thème des fichiers")}>
        {themes.items.map((x) => (
          <button key={x.key} type="button" role="radio" aria-checked={!adjusted && !tpl && x.key === base.key} className="xtcard"
            title={x.name} onClick={() => setChoice({ key: x.key, custom: choice.custom })}>
            <ExportThemePreview small theme={x} accent={APP_ACCENT.value} title={x.name} />
            <span className="nm">{x.name}{x.key === themes.default && <small> · {t("par défaut")}</small>}</span>
          </button>
        ))}
        {themes.allow_custom && (
          <button type="button" role="radio" aria-checked={adjusted} className="xtcard" title={t("Mes couleurs")}
            onClick={() => setChoice({ key: ADJUSTED, custom: { ...custom, key: base.key } })}>
            <ExportThemePreview small theme={custom} accent={APP_ACCENT.value} title={t("Mes couleurs")} />
            <span className="nm">{t("Mes couleurs")}</span>
          </button>
        )}
      </div>
      {tpl && <p className="note small">{t("La présentation reprend le modèle « {name} » ; le PDF et l'Excel prennent sa couleur principale.", { name: tpl.name })}</p>}
      {adjusted && (
        <details className="xtadjust">
          <summary className="linkish">{t("Ajuster les couleurs de mes exports")}</summary>
          <ExportThemeFields compact value={custom} onChange={(th) => setChoice({ key: ADJUSTED, custom: th })} />
          <button type="button" className="btn ghost sm" onClick={() => setChoice({ key: ADJUSTED, custom: { ...base } })}>
            {t("Repartir de « {name} »", { name: base.name })}
          </button>
        </details>
      )}
    </div>
  );
}

const FORMATS: { id: ExportFormat; icon: IconName; label: string; tip: string }[] = [
  { id: "xlsx", icon: "sheet", label: "Classeur Excel (.xlsx)", tip: "Tâches en tableau filtrable, synthèses croisées par phase, intervenant, équipe, statut et priorité, tableau croisé dynamique et graphiques" },
  { id: "pdf", icon: "pdf", label: "Dossier de pilotage (.pdf)", tip: "Synthèse, avancement, points d'attention, Gantt, risques, carte et tâches, prêt à imprimer" },
  { id: "pptx", icon: "slides", label: "Présentation (.pptx)", tip: "Diapositives modifiables : indicateurs, graphiques, Gantt, risques, carte, tâches et décisions attendues" },
  { id: "csv", icon: "list", label: "Tâches en CSV", tip: "Les lignes et colonnes affichées, pour un autre outil" },
];

export function ExportMenu({ projectId, scope, onError }: {
  projectId: string; scope: ExportScope | null; onError?: (message: string) => void;
}) {
  const [at, toggle, close] = usePop();
  const [onlyShown, setOnlyShown] = useState(true);
  const [busy, setBusy] = useState<ExportFormat | null>(null);
  const [done, setDone] = useState("");
  const [choice, setChoiceState] = useState<ExportChoice>(() => readChoice(store()));
  const setChoice = (c: ExportChoice) => { setChoiceState(c); writeChoice(store(), c); };
  const filtered = !!scope?.filtered && !!scope.ids;
  const templates = useCompanyTemplates(!!at).data ?? [];

  async function run(fmt: ExportFormat) {
    setBusy(fmt);
    setDone("");
    try {
      const body: ExportBody = exportBody(scope, filtered && onlyShown);
      if (choice.key === ADJUSTED && choice.custom && EXPORT_THEMES.allow_custom) body.theme_custom = { ...choice.custom, key: "ajuste" };
      else if (choice.key && choice.key !== ADJUSTED && (!templateIdOf(choice.key) || knownTemplate(choice.key, templates))) body.theme = choice.key;
      await api.exportView(projectId, fmt, body);
      setDone(t("Fichier téléchargé."));
      close();
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      if (onError) onError(message); else setDone(message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <button type="button" className={`btn ghost small tb exportbtn${at ? " on" : ""}`} onClick={toggle} aria-haspopup="dialog"
        aria-expanded={!!at} aria-label={t("Exporter")} aria-busy={!!busy}
        title={t("Exporter pour un comité : Excel avec tableaux croisés, dossier PDF, présentation PowerPoint ou CSV")}>
        <Icon name="download" /><span className="lbl">{busy ? t("Export…") : t("Exporter")}</span>
      </button>
      <span className="sr-only" role="status">{done}</span>
      {at && (
        <Popover anchor={at} onClose={close} label={t("Exporter")} align="end" className="exportpop">
          <p className="mh">{t("Exporter")}</p>
          {filtered && (
            <div className="menu" role="radiogroup" aria-label={t("Tâches à exporter")}>
              <button type="button" role="radio" aria-checked={onlyShown} aria-pressed={onlyShown} onClick={() => setOnlyShown(true)}>
                <span className="tick">{onlyShown && <Icon name="check" size={14} />}</span>
                {t("Ce qui est affiché ({n} tâches)", { n: scope?.ids?.length ?? 0 })}
              </button>
              <button type="button" role="radio" aria-checked={!onlyShown} aria-pressed={!onlyShown} onClick={() => setOnlyShown(false)}>
                <span className="tick">{!onlyShown && <Icon name="check" size={14} />}</span>
                {t("Toute l'intervention")}
              </button>
            </div>
          )}
          {filtered && <hr />}
          <div className="menu">
            {FORMATS.map((f) => (
              <button key={f.id} type="button" disabled={!!busy} title={t(f.tip)} onClick={() => run(f.id)}>
                <Icon name={f.icon} />
                <span className="exlbl"><b>{t(f.label)}</b><small>{t(f.tip)}</small></span>
                {busy === f.id && <span className="spin" aria-hidden="true" />}
              </button>
            ))}
          </div>
          {EXPORT_THEMES.items.length > 0 && <hr />}
          <ThemeChooser choice={choice} setChoice={setChoice} templates={templates} />
          <p className="note small">{scope?.columns?.length
            ? t("Colonnes et ordre de la vue repris. Les dates sont à votre heure locale.")
            : t("Les dates sont à votre heure locale.")}</p>
        </Popover>
      )}
    </>
  );
}
