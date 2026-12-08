// Vue Recette : toutes les recettes de l'intervention au même endroit, la recette de
// l'intervention entière en tête, puis chaque tâche et phase dans l'ordre de la carte.
// C'est le procès-verbal vivant : on y tranche, on y lève les réserves, on en tire le PDF à signer.
import { useState } from "react";
import { api, type PlanNode } from "../../api";
import { type AcceptanceFilter, ACCEPTANCE_LABEL, countAccepted, matchFilter } from "../../acceptance";
import { AcceptanceBadge, AcceptanceCard, useAcceptances } from "../../components/Acceptance";
import { Icon } from "../../components/Icon";
import { TintDot } from "../../components/ColorPicker";
import { tints } from "../../colors";
import { lang, t } from "../../i18n";
import { chosenThemeKey } from "../../components/ExportMenu";

const FILTERS: { id: AcceptanceFilter; label: string }[] = [
  { id: "tout", label: "Toutes" },
  { id: "attente", label: "À traiter" },
  { id: "a_recetter", label: ACCEPTANCE_LABEL.a_recetter },
  { id: "reserves", label: ACCEPTANCE_LABEL.reserves },
  { id: "valide", label: ACCEPTANCE_LABEL.valide },
  { id: "refuse", label: ACCEPTANCE_LABEL.refuse },
];

export function AcceptanceView({ projectId, data, selected, onSelect }: {
  projectId: string; data: PlanNode[]; selected: string | null; onSelect: (id: string | null) => void;
}) {
  const list = useAcceptances(projectId);
  const [filter, setFilter] = useState<AcceptanceFilter>("tout");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  if (list.isPending) return <p>{t("Chargement…")}</p>;
  if (list.error) return <p className="err">{list.error.message}</p>;
  const items = list.data.items;
  const byNode = new Map(data.map((n) => [n.id, n]));
  const tinted = tints(data);
  const c = countAccepted(items);
  const shown = items.filter((a) => a.node_id !== null && matchFilter(a, filter));
  // Tâches terminées et phases encore sans recette : on peut la demander d'ici.
  const asked = new Set(items.map((a) => a.node_id));
  const ready = data.filter((n) => !asked.has(n.id) && (n.kind === "phase" || n.status === "termine"));

  async function pdf() {
    setBusy(true);
    try { await api.acceptancePdf(projectId, lang(), chosenThemeKey()); } finally { setBusy(false); }
  }

  return (
    <div className="accview card">
      <header className="accview-head">
        <div>
          <h2><Icon name="seal" size={18} /> {t("Recette")}</h2>
          <p className="note">
            {c.total === 0 ? t("Aucune recette demandée pour l'instant.")
              : t("{accepted}/{total} validée(s) · {pending} en attente · {refused} refusée(s) · {open} réserve(s) à lever", c)}
          </p>
        </div>
        <button className="btn ghost sm accpdf" onClick={pdf} disabled={busy || c.total === 0}
          title={t("Le procès-verbal de recette en PDF, à faire signer")}>
          <Icon name="pdf" /> {t("Procès-verbal PDF")}
        </button>
      </header>

      <AcceptanceCard projectId={projectId} nodeId={null} kind="projet" title={t("Recette de toute l'intervention")} />

      <div className="seg accfilters" role="group" aria-label={t("Filtrer les recettes")}>
        {FILTERS.map((f) => (
          <button key={f.id} type="button" className={filter === f.id ? "on" : undefined} aria-pressed={filter === f.id}
            onClick={() => setFilter(f.id)}>{t(f.label)}</button>
        ))}
      </div>

      {shown.length === 0 && <p className="note">{filter === "tout" ? t("Aucune tâche ni phase en recette.") : t("Rien dans ce filtre.")}</p>}
      <ul className="acclist">
        {shown.map((a) => {
          const n = a.node_id ? byNode.get(a.node_id) : undefined;
          const isOpen = open === a.id;
          return (
            <li key={a.id} className={a.node_id === selected ? "sel" : undefined}>
              <div className="accrow">
                <button type="button" className="fold" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : a.id)}
                  aria-label={isOpen ? t("Replier") : t("Déplier")}>
                  <span className={`chev${isOpen ? " down" : ""}`}><Icon name="caret" size={12} /></span>
                </button>
                <TintDot tint={a.node_id ? tinted.get(a.node_id) : null} />
                <button type="button" className="linkish accname" onClick={() => onSelect(a.node_id)}>
                  {a.kind === "phase" ? t("Phase") + " · " : ""}{a.scope ?? n?.title ?? "?"}
                </button>
                <AcceptanceBadge acc={{ ...a, reserves_total: a.reserves.length }} />
                {a.can_decide && a.state === "a_recetter" && <span className="acctodo">{t("à vous de trancher")}</span>}
                <span className="note">{a.requested_by?.name}</span>
              </div>
              {isOpen && (
                <AcceptanceCard projectId={projectId} nodeId={a.node_id} kind={a.kind} status={a.node_status} title={a.scope ?? undefined} />
              )}
            </li>
          );
        })}
      </ul>

      {list.data.can_request && ready.length > 0 && (
        <details className="accready">
          <summary>{t("Prêtes pour la recette ({n})", { n: ready.length })}</summary>
          <p className="note">{t("Tâches terminées et phases sans recette demandée. Ouvrez-en une pour demander sa recette.")}</p>
          <ul className="flatlist">
            {ready.slice(0, 200).map((n) => (
              <li key={n.id}>
                <TintDot tint={tinted.get(n.id)} />
                <button type="button" className="linkish" onClick={() => onSelect(n.id)}>
                  {n.kind === "phase" ? t("Phase") + " · " : ""}{n.title}
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
