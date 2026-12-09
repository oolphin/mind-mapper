import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { api, ApiError, type ReportData, STATUS_LABEL, type Status } from "../api";
import { fmtDateTime, lang, t } from "../i18n";
import { COST_STATE_LABEL, formatMoney } from "../costs";
import { chosenThemeKey } from "../components/ExportMenu";
import { ScheduledReports } from "./ScheduledReports";

const STATUSES: Status[] = ["a_faire", "en_cours", "termine", "bloque"];

function why(e: Error): string {
  return e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message;
}

/** ISO -> valeur d'un champ datetime-local (heure locale du navigateur). */
function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function Meter({ percent, label }: { percent: number; label: string }) {
  return (
    <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-label={label}>
      <i style={{ width: `${percent}%` }} />
    </div>
  );
}

/** Rapport post-intervention : aperçu, textes de l'équipe, verrou et PDF en un clic. */
export function Report({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["report", projectId], queryFn: () => api.report(projectId), staleTime: 0 });
  const [message, setMessage] = useState("");
  const pdf = useMutation({
    mutationFn: (l: "fr" | "en") => api.reportPdf(projectId, l, chosenThemeKey()),
    onSuccess: () => setMessage(""),
    onError: (e: Error) => setMessage(why(e)),
  });

  if (q.isPending) return <p>{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{why(q.error)}</p>;
  const d = q.data;
  const p = d.progress;
  const other = lang() === "fr" ? "en" : "fr";
  const dev = d.deviations;
  const devCount = dev.blocked.length + dev.late.length + dev.keypoints.length + dev.blocking_items.length + dev.rollback.length;

  return (
    <section className="stackv narrow wide">
      <div className="card stackv">
        <div className="row between">
          <div>
            <h2>{t("Rapport d'intervention")}</h2>
            <p className="note">
              {t("Avancement, écarts, check-lists avec qui a coché quoi, plan d'adressage et journal, aux couleurs de votre installation.")}
            </p>
          </div>
          <div className="row">
            <button className="btn" disabled={pdf.isPending} onClick={() => pdf.mutate(lang())}>
              {pdf.isPending ? t("Préparation du PDF…") : t("Télécharger le rapport PDF")}
            </button>
            <button className="btn ghost sm" disabled={pdf.isPending} onClick={() => pdf.mutate(other)}
              title={t("Le même rapport, rédigé dans l'autre langue")}>
              {other === "en" ? t("Version anglaise") : t("Version française")}
            </button>
          </div>
        </div>
        {message && <p className="err" role="alert">{message}</p>}
        {d.report.locked && <p className="note"><span className="lockbadge">{t("Rapport verrouillé")}</span></p>}
      </div>

      <div className="kpis">
        <div className="card kpi">
          <span className="big">{p.percent} %</span>
          <span className="note">{t("{done} tâche(s) terminée(s) sur {total}", { done: p.done, total: p.tasks })}</span>
          <Meter percent={p.percent} label={t("Tâches terminées")} />
        </div>
        <div className="card kpi">
          <span className="big">{p.items_percent} %</span>
          <span className="note">{t("{done} point(s) de check-list coché(s) sur {total}", { done: p.items_done, total: p.items })}</span>
          <Meter percent={p.items_percent} label={t("Points de check-list cochés")} />
        </div>
        <div className="card kpi">
          <span className="big">{devCount + d.incidents.length}</span>
          <span className="note">{t("écart(s) relevé(s) automatiquement")}</span>
          <span className="note small">{STATUSES.map((s) => `${STATUS_LABEL[s]} : ${p.by_status[s] ?? 0}`).join(" · ")}</span>
        </div>
      </div>

      {d.costs && (
        <div className="card stackv">
          <div className="row between wrap">
            <strong>{t("Coûts")}</strong>
            <span className={`coststate ${d.costs.totals.state}`}>{t(COST_STATE_LABEL[d.costs.totals.state])}</span>
          </div>
          <p className="note">
            {t("Prévu {planned}, réel {actual}, prévision {forecast}.", {
              planned: formatMoney(d.costs.totals.planned, d.costs.currency, lang()),
              actual: formatMoney(d.costs.totals.actual, d.costs.currency, lang()),
              forecast: formatMoney(d.costs.totals.forecast, d.costs.currency, lang()),
            })}
            {d.costs.totals.budget !== null && ` ${t("Budget {budget}, dépensé à {pct} %.", {
              budget: formatMoney(d.costs.totals.budget, d.costs.currency, lang()), pct: d.costs.totals.consumed_pct ?? 0,
            })}`}
          </p>
          <p className="note">{t("Le détail par phase et par personne figure dans le PDF.")}</p>
        </div>
      )}

      {p.phases.length > 0 && (
        <div className="card scroll">
          <table>
            <thead>
              <tr><th>{t("Phase")}</th><th>{t("Tâches")}</th><th>{t("Terminées")}</th><th>{t("Bloquées")}</th><th className="w30"></th></tr>
            </thead>
            <tbody>
              {p.phases.map((ph, i) => (
                <tr key={`${ph.title}-${i}`}>
                  <td>{ph.title}</td><td>{ph.tasks}</td><td>{ph.done}</td><td>{ph.blocked}</td>
                  <td><Meter percent={ph.percent} label={ph.title} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {devCount > 0 && (
        <div className="card stackv">
          <strong>{t("Écarts relevés automatiquement")}</strong>
          <ul className="flat">
            {dev.blocked.length > 0 && <li>{t("Tâches bloquées : {list}", { list: dev.blocked.join(", ") })}</li>}
            {dev.late.length > 0 && <li>{t("Tâches en retard : {list}", { list: dev.late.map((x) => x.title).join(", ") })}</li>}
            {dev.keypoints.length > 0 && <li>{t("Points clés non terminés : {list}", { list: dev.keypoints.join(", ") })}</li>}
            {dev.blocking_items.length > 0 && (
              <li>{t("Points bloquants non cochés : {list}", { list: dev.blocking_items.map((x) => `${x.task} (${x.label})`).join(", ") })}</li>
            )}
            {dev.rollback.length > 0 && <li>{t("Équipements revenus à l'ancienne adresse : {list}", { list: dev.rollback.join(", ") })}</li>}
          </ul>
          <p className="note">{t("Ils figurent tels quels dans le PDF. Ajoutez vos explications dans le champ « Écarts » ci-dessous.")}</p>
        </div>
      )}

      <ReportForm data={d} projectId={projectId} onSaved={(r) => qc.setQueryData(["report", projectId], r)} />

      <ScheduledReports projectId={projectId} />

      <div className="card stackv">
        <div className="row between">
          <strong>{t("Journal")}</strong>
          <span className="note">{t("{n} action(s) enregistrée(s), toutes reprises dans le PDF", { n: d.journal.total })}</span>
        </div>
        {d.journal.entries.length === 0 ? (
          <p className="note">{t("Aucune action enregistrée.")}</p>
        ) : (
          <ul className="journal">
            {d.journal.entries.slice(-8).reverse().map((e, i) => (
              <li key={`${e.at}-${i}`}>
                <span className="note small">{fmtDateTime(e.at, { dateStyle: "short", timeStyle: "short" })}</span>{" "}
                <b>{e.who}</b> · {e.action}{e.target ? ` · ${e.target}` : ""}{e.detail ? ` (${e.detail})` : ""}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

function ReportForm({ data, projectId, onSaved }: { data: ReportData; projectId: string; onSaved: (r: ReportData) => void }) {
  const r = data.report;
  const [form, setForm] = useState({
    summary: r.summary ?? "", deviations: r.deviations ?? "", recommendations: r.recommendations ?? "",
    signed_by_client: r.signed_by_client ?? "", signed_at: toLocalInput(r.signed_at),
  });
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    setForm({
      summary: r.summary ?? "", deviations: r.deviations ?? "", recommendations: r.recommendations ?? "",
      signed_by_client: r.signed_by_client ?? "", signed_at: toLocalInput(r.signed_at),
    });
  }, [r.version]);
  const save = useMutation({
    mutationFn: (locked: boolean) => api.saveReport(projectId, {
      summary: form.summary, deviations: form.deviations, recommendations: form.recommendations,
      signed_by_client: form.signed_by_client || null,
      signed_at: form.signed_at ? new Date(form.signed_at).toISOString() : null,
      locked, version: r.version,
    }),
    onSuccess: (res) => { onSaved(res); setSaved(true); setTimeout(() => setSaved(false), 2500); },
  });
  const readOnly = !data.can_edit || r.locked;
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate(false);
  }

  return (
    <form className="card stackv report-form" onSubmit={submit}>
      <strong>{t("Textes du rapport")}</strong>
      {!data.can_edit && <p className="note">{t("Seul un chef de projet peut rédiger le rapport. Vous pouvez le télécharger.")}</p>}
      <label>{t("Synthèse")}
        <textarea rows={4} value={form.summary} onChange={set("summary")} readOnly={readOnly} maxLength={20000}
          placeholder={t("Ce qui a été fait, et le résultat en deux ou trois phrases.")} />
      </label>
      <label>{t("Écarts")}
        <textarea rows={3} value={form.deviations} onChange={set("deviations")} readOnly={readOnly} maxLength={20000}
          placeholder={t("Ce qui ne s'est pas passé comme prévu, et pourquoi.")} />
      </label>
      <label>{t("Recommandations")}
        <textarea rows={3} value={form.recommendations} onChange={set("recommendations")} readOnly={readOnly} maxLength={20000}
          placeholder={t("Ce qu'il faudra faire, ou faire autrement, la prochaine fois.")} />
      </label>
      <div className="addform">
        <label>{t("Validé par le client (nom)")}
          <input value={form.signed_by_client} onChange={set("signed_by_client")} readOnly={readOnly} maxLength={160} />
        </label>
        <label>{t("Date de validation")}
          <input type="datetime-local" value={form.signed_at} onChange={set("signed_at")} readOnly={readOnly} />
        </label>
      </div>
      {save.error && <p className="err" role="alert">{why(save.error)}</p>}
      {data.can_edit && (
        <div className="row">
          {!r.locked && <button className="btn" disabled={save.isPending}>{t("Enregistrer")}</button>}
          {!r.locked && (
            <button type="button" className="btn ghost" disabled={save.isPending}
              title={t("Plus personne ne pourra modifier les textes tant que le rapport n'est pas déverrouillé")}
              onClick={() => save.mutate(true)}>
              {t("Enregistrer et verrouiller")}
            </button>
          )}
          {r.locked && (
            <button type="button" className="btn ghost" disabled={save.isPending} onClick={() => save.mutate(false)}>
              {t("Déverrouiller")}
            </button>
          )}
          {saved && <span className="ok" role="status">{t("Enregistré.")}</span>}
        </div>
      )}
    </form>
  );
}
