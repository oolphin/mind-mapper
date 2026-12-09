// Onglet Coûts (module facultatif) : budget, prévu, réel, prévision, écarts, par tâche et par personne.
// Les montants sont calculés par le serveur ; la saisie se fait ici ou dans le panneau d'une tâche.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import { api, ApiError, type CostNode, type PlanNode } from "../api";
import { AmountInput, hoursText, useProjectCosts, useSaveNodeCosts } from "../components/CostFields";
import { COST_STATE_LABEL, formatMoney, meterPct } from "../costs";
import { lang, t } from "../i18n";

const why = (e: Error) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message);

/** Tâches dans l'ordre de la carte, avec leur profondeur. */
function ordered(nodes: PlanNode[]): { node: PlanNode; depth: number; leaf: boolean }[] {
  const ids = new Set(nodes.map((n) => n.id));
  const kids = new Map<string | null, PlanNode[]>();
  for (const n of nodes) {
    const p = n.parent_id && ids.has(n.parent_id) ? n.parent_id : null;
    kids.set(p, [...(kids.get(p) ?? []), n]);
  }
  for (const list of kids.values()) list.sort((a, b) => a.position - b.position || a.title.localeCompare(b.title));
  const out: { node: PlanNode; depth: number; leaf: boolean }[] = [];
  const seen = new Set<string>();
  const walk = (parent: string | null, depth: number) => {
    for (const n of kids.get(parent) ?? []) {
      if (seen.has(n.id)) continue;
      seen.add(n.id);
      out.push({ node: n, depth, leaf: !(kids.get(n.id)?.length) });
      walk(n.id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}

export function Costs({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const q = useProjectCosts(projectId);
  const nodes = useQuery({ queryKey: ["nodes", projectId], queryFn: () => api.nodes(projectId) });
  const save = useSaveNodeCosts(projectId, (e) => alert(why(e)));
  const budget = useMutation({
    mutationFn: (v: number | null) => api.setBudget(projectId, v),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["costs", projectId] }),
    onError: (e: Error) => alert(why(e)),
  });
  const rows = useMemo(() => ordered(nodes.data ?? []), [nodes.data]);

  if (q.isPending || nodes.isPending) return <p>{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{why(q.error)}</p>;
  const d = q.data;
  const tot = d.totals;
  const cur = d.currency;
  const m = (v: number | null) => formatMoney(v, cur, lang());
  const byId = new Map<string, CostNode>(d.nodes.map((n) => [n.id, n]));
  const ro = !d.can_edit;
  const stateClass = `coststate ${tot.state}`;

  return (
    <section className="stackv wide">
      <div className="card stackv">
        <div className="row between wrap">
          <div>
            <h2>{t("Coûts")}</h2>
            <p className="note">{t("Dépenses saisies (matériel, licences, sous-traitance) et main-d'œuvre calculée : durée prévue ou temps passé × taux horaire de chaque personne affectée. Devise : {cur}.", { cur })}</p>
          </div>
          <div className="row">
            <AmountInput label={t("Budget")} value={tot.budget} disabled={ro || budget.isPending} onSave={(v) => budget.mutate(v)} />
            <span className={stateClass}>{t(COST_STATE_LABEL[tot.state])}</span>
          </div>
        </div>
        {d.missing_rates.length > 0 && (
          <p className="warn" role="status">
            {t("Sans taux horaire, le temps de ces personnes ne coûte rien : {names}. L'administrateur règle les taux dans Personnalisation.", { names: d.missing_rates.join(", ") })}
          </p>
        )}
      </div>

      <div className="kpis">
        <div className="card kpi">
          <span className="big">{m(tot.actual)}</span>
          <span className="note">
            {tot.budget !== null
              ? t("dépensés, soit {pct} % du budget de {budget}", { pct: tot.consumed_pct ?? 0, budget: m(tot.budget) })
              : t("dépensés, sans budget saisi")}
          </span>
          {tot.budget !== null && (
            <div className={`meter${(tot.consumed_pct ?? 0) >= d.warn_pct ? " hot" : ""}`} role="meter" aria-valuemin={0} aria-valuemax={100}
              aria-valuenow={meterPct(tot.consumed_pct)} aria-label={t("Budget dépensé")}>
              <i style={{ width: `${meterPct(tot.consumed_pct)}%` }} />
            </div>
          )}
        </div>
        <div className="card kpi">
          <span className="big">{m(tot.planned)}</span>
          <span className="note">{t("prévus ({fixed} de dépenses, {labour} de main-d'œuvre)", { fixed: m(tot.fixed_planned), labour: m(tot.labour_planned) })}</span>
        </div>
        <div className="card kpi">
          <span className="big">{m(tot.forecast)}</span>
          <span className="note">{t("prévision à terminaison : le réel de ce qui est fini, le plus grand du prévu et du réel pour le reste")}</span>
        </div>
        <div className="card kpi">
          <span className={`big${tot.variance > 0.005 ? " over" : tot.variance < -0.005 ? " under" : ""}`}>{tot.variance > 0 ? "+" : ""}{m(tot.variance)}</span>
          <span className="note">{t("écart réel - prévu")}{tot.remaining !== null ? ` · ${t("reste {v} sur le budget", { v: m(tot.remaining) })}` : ""}</span>
        </div>
      </div>

      <div className="card scroll">
        <table className="coststable">
          <thead>
            <tr>
              <th>{t("Tâche")}</th>
              <th className="num">{t("Dépense prévue")}</th>
              <th className="num">{t("Dépense réelle")}</th>
              <th className="num">{t("Heures prévues")}</th>
              <th className="num">{t("Temps passé (h)")}</th>
              <th className="num">{t("Main-d'œuvre prévue")}</th>
              <th className="num">{t("Main-d'œuvre réelle")}</th>
              <th className="num">{t("Total prévu")}</th>
              <th className="num">{t("Total réel")}</th>
              <th className="num">{t("Écart")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ node, depth, leaf }) => {
              const c = byId.get(node.id);
              if (!c) return null;
              const gap = c.actual_total - c.planned_total;
              return (
                <tr key={node.id} className={leaf ? undefined : "group"}>
                  <td style={{ paddingLeft: `${0.5 + depth * 1.1}em` }}>{node.title}</td>
                  <td className="num"><AmountInput hideLabel label={t("Dépense prévue de {title}", { title: node.title })} value={c.cost_planned} disabled={ro}
                    onSave={(v) => save.mutate({ id: node.id, body: { cost_planned: v } })} /></td>
                  <td className="num"><AmountInput hideLabel label={t("Dépense réelle de {title}", { title: node.title })} value={c.cost_actual} disabled={ro}
                    onSave={(v) => save.mutate({ id: node.id, body: { cost_actual: v } })} /></td>
                  <td className="num">{leaf ? c.hours_planned.toLocaleString(lang() === "en" ? "en-GB" : "fr-FR") : ""}</td>
                  <td className="num">
                    {leaf && (c.hours_assumed
                      ? <span className="note" title={t("Rien de saisi : le temps prévu compte comme passé.")}>{hoursText(c.hours_actual)} *</span>
                      : c.hours_actual ? hoursText(c.hours_actual) : "")}
                  </td>
                  <td className="num">{leaf ? m(c.labour_planned) : ""}{c.missing_rate && <span className="warn" title={t("Une personne affectée n'a pas de taux horaire.")}> !</span>}</td>
                  <td className="num">{leaf ? m(c.labour_actual) : ""}</td>
                  <td className="num"><strong>{m(c.planned_total)}</strong></td>
                  <td className="num"><strong>{m(c.actual_total)}</strong></td>
                  <td className={`num${gap > 0.005 ? " over" : ""}`}>{Math.abs(gap) < 0.005 ? "" : `${gap > 0 ? "+" : ""}${m(gap)}`}</td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr>
              <th>{t("Total")}</th>
              <th className="num">{m(tot.fixed_planned)}</th>
              <th className="num">{m(tot.fixed_actual)}</th>
              <th></th><th></th>
              <th className="num">{m(tot.labour_planned)}</th>
              <th className="num">{m(tot.labour_actual)}</th>
              <th className="num">{m(tot.planned)}</th>
              <th className="num">{m(tot.actual)}</th>
              <th className={`num${tot.variance > 0.005 ? " over" : ""}`}>{m(tot.variance)}</th>
            </tr>
          </tfoot>
        </table>
        {!ro && <p className="note">{t("Les montants s'enregistrent en quittant le champ. Une ligne en gras regroupe ses sous-tâches : son total les comprend.")}</p>}
        <p className="note">{t("Le temps passé vient de la feuille de temps (onglet Temps, ou bloc « Temps passé » d'une tâche) : chaque saisie compte au taux de la personne qui l'a faite. * : tâche terminée sans saisie, son temps prévu compte comme passé.")}</p>
      </div>

      {d.people.length > 0 && (
        <div className="card scroll">
          <strong>{t("Main-d'œuvre par personne")}</strong>
          <table>
            <thead>
              <tr>
                <th>{t("Personne")}</th><th className="num">{t("Taux horaire")}</th><th className="num">{t("Heures prévues")}</th>
                <th className="num">{t("Heures passées")}</th><th className="num">{t("Prévu")}</th><th className="num">{t("Réel")}</th>
              </tr>
            </thead>
            <tbody>
              {d.people.map((p) => (
                <tr key={p.id}>
                  <td>{p.name}</td>
                  <td className="num">{p.rate === null ? <span className="warn">{t("aucun")}</span> : m(p.rate)}{p.default_rate && p.rate !== null && <span className="note small"> {t("(par défaut)")}</span>}</td>
                  <td className="num">{p.hours_planned}</td>
                  <td className="num">{p.hours_actual}</td>
                  <td className="num">{m(p.planned)}</td>
                  <td className="num">{m(p.actual)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="note">{t("Les coûts figurent aussi dans le rapport PDF et dans les exports Excel, PDF et PowerPoint de chaque vue, pour qui a le droit de les voir.")}</p>
    </section>
  );
}
