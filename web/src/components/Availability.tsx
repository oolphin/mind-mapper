// Disponibilités d'une personne (fiche membre, écran Temps) et planning des disponibilités.
//
// AvailabilityEditor : rythme de travail (heures par jour, jours travaillés) et liste des
// congés, absences, formations et astreintes, avec ajout, modification et suppression.
// AvailabilityPlanner : les personnes en lignes, les jours en colonnes, une case colorée par
// jour d'absence ou d'astreinte. Un clic sur une case libre propose d'y poser une période.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useMemo, useState } from "react";
import {
  api, ApiError, type AvailabilityKind, type AvailabilityPeriod, type AvailabilityPerson, type WorkPattern,
} from "../api";
import { dayStr, daysOf, isoDay } from "../availability";
import { fromLocalInput, toLocalInput } from "../duration";
import { fmtDateTime, locale, t } from "../i18n";

export const AVAIL_LABEL: Record<AvailabilityKind, string> = {
  conge: "Congé",
  absence: "Absence",
  formation: "Formation",
  astreinte: "Astreinte",
};
const KINDS: AvailabilityKind[] = ["conge", "absence", "formation", "astreinte"];
const DAY_NAMES = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"];

const errText = (e: unknown) => (e instanceof ApiError && e.status === 403 ? t("Votre rôle ne permet pas cette action.") : (e as Error).message);
const fmt = (iso: string) => fmtDateTime(iso, { dateStyle: "medium", timeStyle: "short" });

function invalidate(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries({ queryKey: ["availability"] });
  void qc.invalidateQueries({ queryKey: ["project-availability"] });
}

/** Début et fin par défaut d'une nouvelle période : la journée entière choisie (ou demain). */
function defaultRange(day?: Date): { start: string; end: string } {
  const d = day ? new Date(day) : new Date(Date.now() + 86400000);
  d.setHours(0, 0, 0, 0);
  const e = new Date(d);
  e.setDate(e.getDate() + 1);
  return { start: d.toISOString(), end: e.toISOString() };
}

/** Formulaire d'une période (ajout ou modification). */
export function PeriodForm({ userId, period, day, onDone }: {
  userId: string; period?: AvailabilityPeriod; day?: Date; onDone: () => void;
}) {
  const qc = useQueryClient();
  const [err, setErr] = useState("");
  const init = period ? { start: period.start_at, end: period.end_at } : defaultRange(day);
  const save = useMutation({
    mutationFn: (body: { kind: AvailabilityKind; start_at: string; end_at: string; label: string | null }) =>
      period ? api.editPeriod(period.id, body) : api.addPeriod({ user_id: userId, ...body }),
    onSuccess: () => { invalidate(qc); onDone(); },
    onError: (e) => setErr(errText(e)),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const start = fromLocalInput(String(f.get("start") || "")), end = fromLocalInput(String(f.get("end") || ""));
    if (!start || !end) { setErr(t("Indiquez le début et la fin.")); return; }
    if (new Date(end) <= new Date(start)) { setErr(t("La fin doit être après le début.")); return; }
    save.mutate({ kind: String(f.get("kind")) as AvailabilityKind, start_at: start, end_at: end, label: String(f.get("label") || "").trim() || null });
  }
  return (
    <form className="subform avform" onSubmit={submit}>
      <label>{t("Type")}
        <select name="kind" defaultValue={period?.kind ?? "conge"}>
          {KINDS.map((k) => <option key={k} value={k}>{t(AVAIL_LABEL[k])}</option>)}
        </select>
      </label>
      <label>{t("Début")}<input type="datetime-local" name="start" required defaultValue={toLocalInput(init.start)} /></label>
      <label>{t("Fin")}<input type="datetime-local" name="end" required defaultValue={toLocalInput(init.end)} /></label>
      <label>{t("Motif (facultatif)")}
        <input name="label" maxLength={160} defaultValue={period?.label ?? ""} placeholder={t("Visible seulement par ceux qui gèrent ses disponibilités")} />
      </label>
      <div className="row">
        <button className="btn sm" disabled={save.isPending}>{period ? t("Enregistrer") : t("Ajouter")}</button>
        <button type="button" className="btn ghost sm" onClick={onDone}>{t("Annuler")}</button>
      </div>
      {err && <p className="err" role="alert">{err}</p>}
    </form>
  );
}

/** Rythme de travail : heures par jour et jours travaillés (temps partiel). */
function PatternForm({ person, onDone }: { person: AvailabilityPerson; onDone: () => void }) {
  const qc = useQueryClient();
  const [err, setErr] = useState("");
  const [days, setDays] = useState<number[]>(person.pattern?.work_days ?? [1, 2, 3, 4, 5]);
  const save = useMutation({
    mutationFn: (body: Partial<WorkPattern>) => api.setWorkPattern(person.id, body),
    onSuccess: () => { invalidate(qc); onDone(); },
    onError: (e) => setErr(errText(e)),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const h = Number(f.get("hours") || 0);
    if (!days.length) { setErr(t("Cochez au moins un jour travaillé.")); return; }
    const standard = days.join(",") === "1,2,3,4,5";
    save.mutate({ hours_per_day: h > 0 ? h : null, work_days: standard ? null : days, note: String(f.get("note") || "").trim() || null });
  }
  return (
    <form className="subform avform" onSubmit={submit}>
      <label>{t("Heures par jour")}
        <input type="number" name="hours" min={0.5} max={24} step={0.5} defaultValue={person.pattern?.hours_per_day ?? ""}
          placeholder={t("Réglage de la vue Charge")} />
      </label>
      <fieldset className="avdays">
        <legend>{t("Jours travaillés")}</legend>
        {DAY_NAMES.map((d, i) => (
          <label key={d} className="fcheck">
            <input type="checkbox" checked={days.includes(i + 1)}
              onChange={(e) => setDays(e.target.checked ? [...days, i + 1].sort() : days.filter((x) => x !== i + 1))} />
            {t(d)}
          </label>
        ))}
      </fieldset>
      <label>{t("Note")}<input name="note" maxLength={200} defaultValue={person.pattern?.note ?? ""} placeholder={t("Temps partiel à 80 %, par exemple")} /></label>
      <div className="row">
        <button className="btn sm" disabled={save.isPending}>{t("Enregistrer")}</button>
        <button type="button" className="btn ghost sm" disabled={save.isPending}
          onClick={() => save.mutate({ hours_per_day: null, work_days: null, note: null })}>{t("Revenir au rythme par défaut")}</button>
        <button type="button" className="btn ghost sm" onClick={onDone}>{t("Annuler")}</button>
      </div>
      {err && <p className="err" role="alert">{err}</p>}
    </form>
  );
}

export function patternText(p: WorkPattern | null): string {
  if (!p) return t("Rythme par défaut (réglages de la vue Charge).");
  const parts: string[] = [];
  if (p.hours_per_day) parts.push(t("{h} h par jour", { h: p.hours_per_day }));
  if (p.work_days?.length) parts.push(p.work_days.map((d) => t(DAY_NAMES[d - 1])).join(", "));
  if (p.note) parts.push(p.note);
  return parts.join(" · ") || t("Rythme par défaut (réglages de la vue Charge).");
}

/** Disponibilités d'une personne : rythme de travail et périodes, modifiables si on en a le droit. */
export function AvailabilityEditor({ personId }: { personId: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["availability"], queryFn: () => api.availability() });
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [pattern, setPattern] = useState(false);
  const [err, setErr] = useState("");
  const drop = useMutation({
    mutationFn: (id: string) => api.deletePeriod(id),
    onSuccess: () => invalidate(qc),
    onError: (e) => setErr(errText(e)),
  });
  const person = q.data?.people.find((p) => p.id === personId);
  if (q.isPending) return <p className="note">{t("Chargement…")}</p>;
  if (!person) return null;
  const now = Date.now();
  const list = (q.data?.periods ?? []).filter((p) => p.user_id === personId && Date.parse(p.end_at) > now - 30 * 86400000);
  return (
    <div className="card stackv avedit">
      <div className="tsec"><h3>{t("Disponibilités")}</h3><span className="seccount">{list.length}</span></div>
      <div className="row between">
        <p className="note small">{patternText(person.pattern)}</p>
        {person.can_edit && !pattern && <button type="button" className="btn ghost sm" onClick={() => setPattern(true)}>{t("Modifier le rythme")}</button>}
      </div>
      {pattern && <PatternForm person={person} onDone={() => setPattern(false)} />}
      {list.length === 0 ? <p className="wempty">{t("Aucun congé ni astreinte prévu.")}</p> : (
        <ul className="wlist avlist">
          {list.map((p) => (
            <li key={p.id}>
              {editing === p.id ? <PeriodForm userId={personId} period={p} onDone={() => setEditing(null)} /> : (
                <>
                  <span className={`avtag k-${p.kind}`}>{t(AVAIL_LABEL[p.kind])}</span>
                  <span className="grow">{t("du {a} au {b}", { a: fmt(p.start_at), b: fmt(p.end_at) })}
                    {p.label && <small className="note"> · {p.label}</small>}</span>
                  {p.can_edit && (
                    <>
                      <button type="button" className="linkish" onClick={() => setEditing(p.id)}>{t("Modifier")}</button>
                      <button type="button" className="linkish danger" disabled={drop.isPending}
                        onClick={() => { if (confirm(t("Supprimer cette période ?"))) drop.mutate(p.id); }}>{t("Supprimer")}</button>
                    </>
                  )}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {person.can_edit && (adding
        ? <PeriodForm userId={personId} onDone={() => setAdding(false)} />
        : <div className="row"><button type="button" className="btn sm" onClick={() => setAdding(true)}>{t("+ Poser un congé, une absence ou une astreinte")}</button></div>)}
      {err && <p className="err" role="alert">{err}</p>}
    </div>
  );
}

/** Planning des disponibilités : personnes × jours, sur quatre semaines à partir du lundi choisi. */
export function AvailabilityPlanner({ onPerson }: { onPerson?: (id: string) => void }) {
  const [monday, setMonday] = useState(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() - (isoDay(d) - 1));
    return d;
  });
  const days = useMemo(() => Array.from({ length: 28 }, (_, i) => new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + i)), [monday]);
  const q = useQuery({ queryKey: ["availability"], queryFn: () => api.availability() });
  const [form, setForm] = useState<{ user: string; day?: Date; period?: AvailabilityPeriod } | null>(null);
  const [filter, setFilter] = useState("");
  const byCell = useMemo(() => {
    const m = new Map<string, AvailabilityPeriod>();
    for (const p of q.data?.periods ?? []) for (const d of daysOf(p)) m.set(`${p.user_id}|${d}`, p);
    return m;
  }, [q.data]);
  const shift = (weeks: number) => setMonday(new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + weeks * 7));
  if (q.isPending) return <p className="note">{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{errText(q.error)}</p>;
  const people = (q.data?.people ?? []).filter((p) => !filter || p.display_name.toLowerCase().includes(filter.toLowerCase()));
  const today = dayStr(new Date());
  return (
    <div className="card stackv avplanner">
      <div className="row wrap">
        <button type="button" className="btn ghost small" onClick={() => shift(-4)} aria-label={t("Période précédente")}>◀</button>
        <strong>{t("{a} au {b}", { a: days[0].toLocaleDateString(locale(), { day: "numeric", month: "long" }), b: days[27].toLocaleDateString(locale(), { day: "numeric", month: "long", year: "numeric" }) })}</strong>
        <button type="button" className="btn ghost small" onClick={() => shift(4)} aria-label={t("Période suivante")}>▶</button>
        <button type="button" className="btn ghost small" onClick={() => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - (isoDay(d) - 1)); setMonday(d); }}>{t("Aujourd'hui")}</button>
        <input type="search" className="avfilter" placeholder={t("Filtrer par nom")} value={filter} onChange={(e) => setFilter(e.target.value)} aria-label={t("Filtrer par nom")} />
        <span className="avlegend">
          {KINDS.map((k) => <span key={k}><i className={`avtag k-${k}`} aria-hidden="true" /> {t(AVAIL_LABEL[k])}</span>)}
          <span><i className="avtag rest" aria-hidden="true" /> {t("Jour non travaillé")}</span>
        </span>
      </div>
      {form && (
        <div className="avformwrap">
          <strong>{q.data?.people.find((p) => p.id === form.user)?.display_name}</strong>
          <PeriodForm userId={form.user} day={form.day} period={form.period} onDone={() => setForm(null)} />
        </div>
      )}
      <div className="avscroll">
        <table className="avgrid">
          <thead>
            <tr>
              <th scope="col">{t("Personne")}</th>
              {days.map((d) => (
                <th key={d.getTime()} scope="col" className={`${isoDay(d) >= 6 ? "we" : ""}${dayStr(d) === today ? " today" : ""}`}
                  title={d.toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long" })}>
                  <small>{t(DAY_NAMES[isoDay(d) - 1])}</small>{d.getDate()}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {people.length === 0 && <tr><td colSpan={29} className="note">{t("Personne à afficher.")}</td></tr>}
            {people.map((p) => {
              const off = new Set(p.pattern?.work_days?.length ? [1, 2, 3, 4, 5, 6, 7].filter((x) => !p.pattern!.work_days!.includes(x)) : [6, 7]);
              return (
                <tr key={p.id}>
                  <th scope="row">
                    {onPerson ? <button type="button" className="linkish" onClick={() => onPerson(p.id)}>{p.display_name}</button> : p.display_name}
                    {p.pattern && <small className="note" title={patternText(p.pattern)}> · {t("rythme")}</small>}
                  </th>
                  {days.map((d) => {
                    const per = byCell.get(`${p.id}|${dayStr(d)}`);
                    const rest = off.has(isoDay(d));
                    const label = per ? `${t(AVAIL_LABEL[per.kind])}${per.label ? ` · ${per.label}` : ""}\n${fmt(per.start_at)} → ${fmt(per.end_at)}` : rest ? t("Jour non travaillé") : "";
                    return (
                      <td key={d.getTime()} className={`${per ? `avc k-${per.kind}` : ""}${rest ? " rest" : ""}${p.can_edit ? " can" : ""}`} title={label || undefined}
                        onClick={() => { if (p.can_edit) setForm(per ? (per.can_edit ? { user: p.id, period: per } : null) : { user: p.id, day: d }); }}>
                        {per && <span className="sr-only">{t(AVAIL_LABEL[per.kind])}</span>}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="note small">{t("Cliquez une case pour poser une période ou modifier celle qui s'y trouve (si vous gérez les disponibilités de cette personne).")}</p>
    </div>
  );
}
