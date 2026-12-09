// Personnalisation : modules facultatifs de gestion de projet (Coûts, Portefeuille) et taux horaires.
// Tant qu'un module est coupé, il n'apparaît nulle part dans l'application.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, ApiError, type ModulesSettings, type PersonRate } from "../api";
import { CURRENCIES, formatMoney, parseAmount } from "../costs";
import { lang, t } from "../i18n";

const why = (e: Error) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message);

export function ModulesForm({ value, busy, save }: { value: ModulesSettings; busy: boolean; save: (m: ModulesSettings) => void }) {
  const [m, setM] = useState(value);
  const [rate, setRate] = useState(value.costs.default_rate === null ? "" : String(value.costs.default_rate));
  useEffect(() => {
    setM(value);
    setRate(value.costs.default_rate === null ? "" : String(value.costs.default_rate));
  }, [value]);
  const parsed = parseAmount(rate);
  const valid = parsed !== undefined;
  const c = m.costs;
  const setC = (patch: Partial<ModulesSettings["costs"]>) => setM({ ...m, costs: { ...c, ...patch } });
  return (
    <form className="stackv" onSubmit={(e) => {
      e.preventDefault();
      if (valid) save({ ...m, costs: { ...c, default_rate: parsed ?? null } });
    }}>
      <p className="note">{t("Pour piloter aussi des projets, et pas seulement des interventions. Rien n'est obligatoire : un module coupé disparaît de tous les écrans, des exports et du rapport.")}</p>

      <fieldset className="stackv plain">
        <legend>{t("Coûts")}</legend>
        <label className="inline">
          <input type="checkbox" checked={c.enabled} onChange={(e) => setC({ enabled: e.target.checked })} />
          {t("Suivre les coûts : budget, dépenses prévues et réelles, main-d'œuvre au taux horaire")}
        </label>
        {c.enabled && (
          <>
            <div className="row wrap">
              <label>{t("Devise")}
                <select value={c.currency} onChange={(e) => setC({ currency: e.target.value })}>
                  {CURRENCIES.map((code) => <option key={code} value={code}>{code}</option>)}
                </select>
              </label>
              <label>{t("Taux horaire par défaut")}
                <input inputMode="decimal" value={rate} placeholder={t("aucun")} onChange={(e) => setRate(e.target.value)}
                  aria-invalid={!valid} />
              </label>
              <label>{t("Seuil d'alerte du budget (%)")}
                <input className="short" type="number" min={50} max={100} value={c.warn_pct} onChange={(e) => setC({ warn_pct: Number(e.target.value) })} />
              </label>
            </div>
            {!valid && <p className="err">{t("Montant illisible : chiffres seulement, avec une virgule ou un point pour les décimales.")}</p>}
            <fieldset className="stackv plain">
              <legend>{t("Qui voit les montants")}</legend>
              <label className="inline"><input type="radio" name="costs-visible" checked={c.visible_to === "chefs"} onChange={() => setC({ visible_to: "chefs" })} />
                {t("Les chefs de projet et l'administrateur")}</label>
              <label className="inline"><input type="radio" name="costs-visible" checked={c.visible_to === "membres"} onChange={() => setC({ visible_to: "membres" })} />
                {t("Tous les membres de l'intervention (en lecture seule pour les techniciens et lecteurs)")}</label>
            </fieldset>
            <label className="inline">
              <input type="checkbox" checked={c.done_counts_planned} onChange={(e) => setC({ done_counts_planned: e.target.checked })} />
              {t("Une tâche terminée sans temps passé saisi compte le temps prévu comme passé")}
            </label>
          </>
        )}
      </fieldset>

      <fieldset className="stackv plain">
        <legend>{t("Portefeuille")}</legend>
        <label className="inline">
          <input type="checkbox" checked={m.portfolio.enabled} onChange={(e) => setM({ ...m, portfolio: { ...m.portfolio, enabled: e.target.checked } })} />
          {t("Afficher l'onglet Portefeuille : tous les projets et interventions d'un coup d'œil, avec leur santé")}
        </label>
        {m.portfolio.enabled && (
          <label>{t("Prévenir quand la fin approche (jours)")}
            <input className="short" type="number" min={1} max={90} value={m.portfolio.horizon_days}
              onChange={(e) => setM({ ...m, portfolio: { ...m.portfolio, horizon_days: Number(e.target.value) } })} />
          </label>
        )}
      </fieldset>
      <div><button className="btn sm" disabled={!valid || busy}>{t("Enregistrer")}</button></div>
      {value.costs.enabled && <RatesEditor currency={value.costs.currency} defaultRate={value.costs.default_rate} />}
    </form>
  );
}

/** Taux horaire de chaque personne, réservé à l'administrateur. Vide : le taux par défaut s'applique. */
function RatesEditor({ currency, defaultRate }: { currency: string; defaultRate: number | null }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["rates"], queryFn: api.rates });
  const [filter, setFilter] = useState("");
  const [err, setErr] = useState("");
  const set = useMutation({
    mutationFn: ({ id, rate }: { id: string; rate: number | null }) => api.setRate(id, rate),
    onSuccess: (r) => { setErr(""); qc.setQueryData<PersonRate[]>(["rates"], (old) => old?.map((x) => (x.id === r.id ? r : x))); },
    onError: (e: Error) => setErr(why(e)),
  });
  if (q.isPending) return <p className="note">{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{why(q.error)}</p>;
  const f = filter.trim().toLowerCase();
  const rows = q.data.filter((p) => !f || `${p.name} ${p.email ?? ""}`.toLowerCase().includes(f));
  return (
    <div className="stackv">
      <div className="row between wrap">
        <strong>{t("Taux horaire des personnes")}</strong>
        <input type="search" placeholder={t("Chercher une personne")} value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      <p className="note">{t("Laissé vide, le taux par défaut s'applique ({rate}). Seul l'administrateur voit et change ces taux.", {
        rate: defaultRate === null ? t("aucun") : formatMoney(defaultRate, currency, lang()),
      })}</p>
      {err && <p className="err" role="alert">{err}</p>}
      <div className="scroll">
        <table>
          <thead><tr><th>{t("Personne")}</th><th>{t("Adresse")}</th><th className="num">{t("Taux horaire ({cur})", { cur: currency })}</th></tr></thead>
          <tbody>
            {rows.map((p) => <RateRow key={p.id} person={p} busy={set.isPending} save={(rate) => set.mutate({ id: p.id, rate })} />)}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function RateRow({ person, busy, save }: { person: PersonRate; busy: boolean; save: (rate: number | null) => void }) {
  const initial = person.rate === null ? "" : String(person.rate);
  const [v, setV] = useState(initial);
  useEffect(() => setV(initial), [initial]);
  const parsed = parseAmount(v);
  const commit = () => { if (parsed !== undefined && v !== initial) save(parsed); };
  return (
    <tr>
      <td>{person.name}{!person.has_login && <span className="note small"> · {t("intervenant")}</span>}</td>
      <td className="note">{person.email ?? ""}</td>
      <td className="num">
        <input className="amount" inputMode="decimal" value={v} disabled={busy} aria-label={t("Taux horaire de {name}", { name: person.name })}
          aria-invalid={parsed === undefined} placeholder={t("par défaut")}
          onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); commit(); } }} />
      </td>
    </tr>
  );
}
