// Bouton « Exporter » de la barre d'outils : classeur Excel, dossier PDF, présentation
// PowerPoint ou CSV, pour un comité de validation ou de pilotage.
//
// Chaque vue publie ce qu'elle affiche (tâches filtrées, dans l'ordre de l'écran, et colonnes
// visibles) avec useExportScope ; le bouton l'envoie tel quel au serveur.
import { createContext, type ReactNode, useContext, useEffect, useState } from "react";
import { api, type ExportFormat } from "../api";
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
  const filtered = !!scope?.filtered && !!scope.ids;

  async function run(fmt: ExportFormat) {
    setBusy(fmt);
    setDone("");
    try {
      await api.exportView(projectId, fmt, exportBody(scope, filtered && onlyShown));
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
          <p className="note small">{scope?.columns?.length
            ? t("Colonnes et ordre de la vue repris. Les dates sont à votre heure locale.")
            : t("Les dates sont à votre heure locale.")}</p>
        </Popover>
      )}
    </>
  );
}
