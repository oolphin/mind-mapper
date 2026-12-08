// Onglet Portefeuille (module facultatif) : tous les projets et interventions d'un coup d'œil,
// avec leur santé, leur avancement, leur fenêtre et, si le module Coûts est actif, leur budget.
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { api, ApiError, KIND_LABEL } from "../api";
import { Swatch } from "../components/ColorPicker";
import {
  COST_STATE_LABEL, EMPTY_FILTER, filterPortfolio, isPortfolioFilter, isPortfolioSort, formatMoney, HEALTH_LABEL, type Health, meterPct, type PortfolioFilter,
  type PortfolioSort, portfolioTotals, REASON_LABEL, sortPortfolio,
} from "../costs";
import { fmtDate, lang, t } from "../i18n";
import { useStored } from "./work/shared";

const HEALTHS: Health[] = ["rouge", "orange", "vert", "termine"];
const SORTS: [PortfolioSort, string][] = [
  ["health", "Santé"], ["end", "Fin prévue"], ["pct", "Avancement"], ["code", "Code"], ["budget", "Budget"],
];

export function Portfolio({ onOpen }: { onOpen: (id: string) => void }) {
  const q = useQuery({ queryKey: ["portfolio"], queryFn: api.portfolio, refetchInterval: 60_000 });
  const [filter, setFilter] = useStored<PortfolioFilter>("mm.portefeuille.filtre", EMPTY_FILTER, isPortfolioFilter);
  const [sort, setSort] = useStored<PortfolioSort>("mm.portefeuille.tri", "health", isPortfolioSort);
  const items = q.data?.items;
  const rows = useMemo(() => sortPortfolio(filterPortfolio(items ?? [], { ...EMPTY_FILTER, ...filter }), sort), [items, filter, sort]);

  if (q.isPending) return <p>{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{q.error instanceof ApiError ? (q.error.problems[0] ?? q.error.message) : q.error.message}</p>;
  const d = q.data;
  const cur = d.currency;
  const sum = portfolioTotals(rows);
  const kinds = [...new Set(d.items.map((i) => i.kind))];
  const set = (patch: Partial<PortfolioFilter>) => setFilter({ ...EMPTY_FILTER, ...filter, ...patch });
  const m = (v: number | null) => (cur ? formatMoney(v, cur, lang()) : "");

  return (
    <section className="stackv wide portfolio">
      <div className="card stackv">
        <div className="row between wrap">
          <div>
            <h2>{t("Portefeuille")}</h2>
            <p className="note">{t("Tous les projets et interventions auxquels vous avez accès. La santé se calcule seule : bloqué, fin dépassée ou budget dépassé en rouge ; retards, fin proche ou budget au seuil d'alerte en orange.")}</p>
          </div>
        </div>
        <div className="row wrap portfoliofilters">
          <input type="search" placeholder={t("Chercher un code, un titre, un chef de projet")} value={filter.text}
            onChange={(e) => set({ text: e.target.value })} aria-label={t("Chercher")} />
          <select value={filter.team} onChange={(e) => set({ team: e.target.value })} aria-label={t("Équipe")}>
            <option value="">{t("Toutes les équipes")}</option>
            {d.teams.map((tm) => <option key={tm.id} value={tm.id}>{tm.name}</option>)}
            <option value="-">{t("Sans équipe")}</option>
          </select>
          <select value={filter.health} onChange={(e) => set({ health: e.target.value as Health | "" })} aria-label={t("Santé")}>
            <option value="">{t("Toutes les santés")}</option>
            {HEALTHS.map((h) => <option key={h} value={h}>{t(HEALTH_LABEL[h])}</option>)}
          </select>
          {kinds.length > 1 && (
            <select value={filter.kind} onChange={(e) => set({ kind: e.target.value })} aria-label={t("Type")}>
              <option value="">{t("Tous les types")}</option>
              {kinds.map((k) => <option key={k} value={k}>{KIND_LABEL[k] ?? k}</option>)}
            </select>
          )}
          <label className="inline">
            <input type="checkbox" checked={filter.hideDone} onChange={(e) => set({ hideDone: e.target.checked })} />
            {t("Masquer les projets terminés")}
          </label>
          <label className="inline">{t("Trier par")}
            <select value={sort} onChange={(e) => setSort(e.target.value as PortfolioSort)}>
              {SORTS.filter(([k]) => k !== "budget" || cur).map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}
            </select>
          </label>
        </div>
      </div>

      <div className="kpis">
        <div className="card kpi">
          <span className="big">{sum.count}</span>
          <span className="note">{t("projet(s) affiché(s), {pct} % d'avancement moyen", { pct: sum.pct })}</span>
        </div>
        {HEALTHS.filter((h) => h !== "termine").map((h) => (
          <button key={h} className={`card kpi health-kpi ${h}${filter.health === h ? " on" : ""}`} aria-pressed={filter.health === h}
            onClick={() => set({ health: filter.health === h ? "" : h })}>
            <span className="big">{sum.by[h]}</span>
            <span className="note"><span className={`healthdot ${h}`} aria-hidden="true" /> {t(HEALTH_LABEL[h])}</span>
          </button>
        ))}
        {cur && sum.withCosts > 0 && (
          <div className="card kpi">
            <span className="big">{m(sum.actual)}</span>
            <span className="note">{t("dépensés sur {budget} de budgets, prévision {forecast}", { budget: m(sum.budget), forecast: m(sum.forecast) })}</span>
          </div>
        )}
      </div>

      <div className="card scroll">
        {rows.length === 0 ? (
          <p className="note">{d.items.length ? t("Aucun projet ne correspond à ces filtres.") : t("Aucun projet pour l'instant. Créez-en un depuis l'onglet Projet / Intervention.")}</p>
        ) : (
          <table className="portfoliotable">
            <thead>
              <tr>
                <th>{t("Santé")}</th><th>{t("Projet")}</th><th>{t("Équipes")}</th><th>{t("Chef de projet")}</th>
                <th>{t("Fenêtre")}</th><th className="w20">{t("Avancement")}</th><th className="num">{t("Retards")}</th>
                {cur && <><th className="num">{t("Budget")}</th><th className="num">{t("Réel")}</th><th className="num">{t("Prévision")}</th></>}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const why = r.reasons.map((x) => t(REASON_LABEL[x] ?? x)).join(", ");
                return (
                  <tr key={r.id} className="clickrow" tabIndex={0} onClick={() => onOpen(r.id)}
                    onKeyDown={(e) => { if (e.key === "Enter") onOpen(r.id); }} title={t("Ouvrir {code}", { code: r.code })}>
                    <td><span className={`healthpill ${r.health}`} title={why || undefined}>{t(HEALTH_LABEL[r.health])}</span>
                      {why && <div className="note small">{why}</div>}</td>
                    <td><div className="row nowrap">{r.color && <Swatch color={r.color} />}<strong>{r.code}</strong></div>
                      <div>{r.title}</div><div className="note small">{KIND_LABEL[r.kind] ?? r.kind}</div></td>
                    <td>{r.teams.length ? r.teams.map((tm) => tm.name).join(", ") : <span className="note">—</span>}</td>
                    <td>{r.leads.join(", ")}</td>
                    <td className="nowrap">{r.window_start ? fmtDate(r.window_start) : "—"}{r.window_end ? ` → ${fmtDate(r.window_end)}` : ""}</td>
                    <td>
                      <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={r.pct} aria-label={t("Avancement de {code}", { code: r.code })}>
                        <i style={{ width: `${r.pct}%` }} />
                      </div>
                      <span className="note small">{r.pct} % · {t("{done}/{total} tâches", { done: r.done, total: r.tasks })}</span>
                    </td>
                    <td className="num">{r.late || ""}{r.blocked ? <span className="warn"> {t("{n} bloquée(s)", { n: r.blocked })}</span> : ""}</td>
                    {cur && (r.costs ? (
                      <>
                        <td className="num">{m(r.costs.budget)}</td>
                        <td className="num">{m(r.costs.actual)}
                          {r.costs.budget !== null && (
                            <div className={`meter thin${r.costs.state === "depasse" ? " over" : r.costs.state === "attention" ? " hot" : ""}`}
                              title={t(COST_STATE_LABEL[r.costs.state])}><i style={{ width: `${meterPct(r.costs.consumed_pct)}%` }} /></div>
                          )}
                        </td>
                        <td className={`num${r.costs.state === "depasse" ? " over" : ""}`}>{m(r.costs.forecast)}</td>
                      </>
                    ) : <td colSpan={3} className="note small">{t("montants réservés aux chefs de projet")}</td>)}
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
