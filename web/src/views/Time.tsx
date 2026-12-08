// Écran Temps : feuille de temps de la semaine, disponibilités de l'équipe, prévu / réel de
// l'intervention ouverte.
//
// La feuille de temps montre une ligne par tâche (celles où la personne est affectée et pas
// terminées, plus celles où elle a déjà du temps cette semaine) et une colonne par jour. On tape
// le temps dans la case (1h30, 90, 1:30) ; vider la case l'efface.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api, ApiError, type Me, type Project, type SheetRow, STATUS_LABEL } from "../api";
import { fmtHours, isoDate, parseDuration } from "../duration";
import { locale, t } from "../i18n";
import { AvailabilityEditor, AvailabilityPlanner } from "../components/Availability";
import { SpentBar } from "../components/TimeSpent";

type Sub = "feuille" | "dispos" | "intervention";
const errText = (e: unknown) => (e instanceof ApiError && e.status === 403 ? t("Votre rôle ne permet pas cette action.") : (e as Error).message);

function mondayOf(d: Date): Date {
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  x.setDate(x.getDate() - ((x.getDay() + 6) % 7));
  return x;
}

export function Time({ me, project, onOpen }: { me: Me; project: Project | null; onOpen: (projectId: string) => void }) {
  const [sub, setSub] = useState<Sub>(() => (localStorage.getItem("mm.temps.onglet") as Sub) || "feuille");
  const pick = (s: Sub) => { setSub(s); try { localStorage.setItem("mm.temps.onglet", s); } catch { /* choix pour la visite */ } };
  return (
    <section className="stackv timepage">
      <div className="row between wrap">
        <h2>{t("Temps et disponibilités")}</h2>
        <div className="seg" role="tablist" aria-label={t("Temps et disponibilités")}>
          <button role="tab" aria-selected={sub === "feuille"} aria-pressed={sub === "feuille"} onClick={() => pick("feuille")}>{t("Feuille de temps")}</button>
          <button role="tab" aria-selected={sub === "dispos"} aria-pressed={sub === "dispos"} onClick={() => pick("dispos")}>{t("Disponibilités")}</button>
          <button role="tab" aria-selected={sub === "intervention"} aria-pressed={sub === "intervention"} onClick={() => pick("intervention")}>{t("Prévu et réel")}</button>
        </div>
      </div>
      {sub === "feuille" && <Sheet me={me} onOpen={onOpen} />}
      {sub === "dispos" && (
        <>
          <AvailabilityEditor personId={me.id} />
          <AvailabilityPlanner />
        </>
      )}
      {sub === "intervention" && (project ? <ProjectSpent project={project} /> : (
        <div className="card empty"><p>{t("Ouvrez une intervention pour voir son prévu et son réel.")}</p></div>
      ))}
    </section>
  );
}

function Sheet({ me, onOpen }: { me: Me; onOpen: (projectId: string) => void }) {
  const qc = useQueryClient();
  const [person, setPerson] = useState(me.id);
  const [monday, setMonday] = useState(() => mondayOf(new Date()));
  const [err, setErr] = useState("");
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + i)), [monday]);
  const start = isoDate(days[0]), end = isoDate(days[6]);
  const people = useQuery({ queryKey: ["availability"], queryFn: () => api.availability() });
  const q = useQuery({ queryKey: ["timesheet", person, start], queryFn: () => api.timesheet(person, start, end), retry: false });
  const set = useMutation({
    mutationFn: (body: { node_id: string; day: string; minutes: number }) => api.setTimesheetCell(person, start, end, body),
    onSuccess: (data) => {
      setErr("");
      qc.setQueryData(["timesheet", person, start], data);
      void qc.invalidateQueries({ queryKey: ["project-time"] });
    },
    onError: (e) => setErr(errText(e)),
  });
  const shift = (w: number) => setMonday(new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + w * 7));
  const sheet = q.data;
  const dayTotal = (d: string) => (sheet?.rows ?? []).reduce((acc, r) => acc + (r.cells[d]?.minutes ?? 0), 0);
  const rowTotal = (r: SheetRow) => Object.values(r.cells).reduce((acc, c) => acc + c.minutes, 0);
  function commit(r: SheetRow, d: string, text: string) {
    if (!r.node_id) return;
    const before = r.cells[d]?.minutes ?? 0;
    const m = text.trim() ? parseDuration(text) : 0;
    if (m === null || Number.isNaN(m) || m > 1440) { setErr(t("Durée illisible : écrivez 1h30, 90 ou 1:30 (24 h au plus).")); return; }
    if (m !== before) set.mutate({ node_id: r.node_id, day: d, minutes: m });
  }
  const download = (fmt: "csv" | "xlsx") => api.exportTimesheet(person, start, end, fmt).catch((e: Error) => setErr(errText(e)));
  return (
    <div className="card stackv sheet">
      <div className="row wrap">
        <label>{t("Personne")}
          <select value={person} onChange={(e) => setPerson(e.target.value)}>
            {(people.data?.people ?? [{ id: me.id, display_name: me.display_name }]).map((p) => (
              <option key={p.id} value={p.id}>{p.id === me.id ? t("Moi ({name})", { name: p.display_name }) : p.display_name}</option>
            ))}
          </select>
        </label>
        <button type="button" className="btn ghost small" onClick={() => shift(-1)} aria-label={t("Semaine précédente")}>◀</button>
        <strong>{t("Semaine du {d}", { d: days[0].toLocaleDateString(locale(), { day: "numeric", month: "long", year: "numeric" }) })}</strong>
        <button type="button" className="btn ghost small" onClick={() => shift(1)} aria-label={t("Semaine suivante")}>▶</button>
        <button type="button" className="btn ghost small" onClick={() => setMonday(mondayOf(new Date()))}>{t("Cette semaine")}</button>
        <span className="grow" />
        <button type="button" className="btn ghost sm" onClick={() => download("xlsx")}>{t("Excel")}</button>
        <button type="button" className="btn ghost sm" onClick={() => download("csv")}>{t("CSV")}</button>
      </div>
      {q.isPending && <p className="note">{t("Chargement…")}</p>}
      {q.error && <p className="err">{q.error instanceof ApiError && q.error.status === 404 ? t("Vous ne pouvez pas voir la feuille de temps de cette personne.") : errText(q.error)}</p>}
      {sheet && (
        <div className="avscroll">
          <table className="tasklist sheetgrid">
            <thead>
              <tr>
                <th scope="col" className="c-title">{t("Tâche")}</th>
                {days.map((d) => (
                  <th key={d.getTime()} scope="col" className={`num${d.getDay() === 0 || d.getDay() === 6 ? " we" : ""}${isoDate(d) === isoDate(new Date()) ? " today" : ""}`}>
                    {d.toLocaleDateString(locale(), { weekday: "short", day: "numeric" })}
                  </th>
                ))}
                <th scope="col" className="num">{t("Total")}</th>
              </tr>
            </thead>
            <tbody>
              {sheet.rows.length === 0 && (
                <tr><td colSpan={9} className="note">{t("Aucune tâche affectée ni temps saisi cette semaine. Le temps se saisit sur les tâches où la personne est affectée.")}</td></tr>
              )}
              {sheet.rows.map((r) => (
                <tr key={`${r.project_id}${r.node_id ?? r.node_title}`}>
                  <th scope="row" className="c-title">
                    <span className="ptag">{r.project_code}</span>{" "}
                    {r.can_open ? <button type="button" className="linkish" onClick={() => onOpen(r.project_id)}>{r.node_title}</button> : r.node_title}
                    {r.status && <small className="note"> · {STATUS_LABEL[r.status]}</small>}
                    {!r.node_id && <small className="note"> · {t("tâche à la corbeille")}</small>}
                  </th>
                  {days.map((d) => {
                    const key = isoDate(d), c = r.cells[key];
                    return (
                      <td key={key} className="num sheetcell" title={c?.note ?? undefined}>
                        {r.can_log ? (
                          <input key={`${key}${c?.minutes ?? 0}`} defaultValue={c ? fmtHours(c.minutes) : ""} inputMode="text"
                            aria-label={t("{task}, {day}", { task: r.node_title, day: d.toLocaleDateString(locale(), { weekday: "long", day: "numeric" }) })}
                            onBlur={(e) => commit(r, key, e.target.value)}
                            onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                        ) : (c ? fmtHours(c.minutes) : "")}
                      </td>
                    );
                  })}
                  <td className="num"><b>{rowTotal(r) ? fmtHours(rowTotal(r)) : ""}</b></td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row">{t("Total du jour")}</th>
                {days.map((d) => <td key={d.getTime()} className="num">{dayTotal(isoDate(d)) ? fmtHours(dayTotal(isoDate(d))) : ""}</td>)}
                <td className="num"><b>{fmtHours(sheet.total_min)}</b></td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
      {err && <p className="err" role="alert">{err} <button className="link" onClick={() => setErr("")}>{t("OK")}</button></p>}
      <p className="note small">{t("Tapez le temps dans la case puis Entrée : 1h30, 90 ou 1:30. Videz la case pour l'effacer.")}</p>
    </div>
  );
}

const signed = (m: number) => (m > 0 ? "+" : "") + fmtHours(m);

function ProjectSpent({ project }: { project: Project }) {
  const q = useQuery({ queryKey: ["project-time", project.id], queryFn: () => api.projectTime(project.id) });
  const sched = useQuery({ queryKey: ["schedule", project.id, false], queryFn: () => api.schedule(project.id) });
  const [err, setErr] = useState("");
  if (q.isPending || sched.isPending) return <p className="note">{t("Chargement…")}</p>;
  if (q.error || !q.data || !sched.data) return <p className="err">{errText(q.error ?? sched.error)}</p>;
  const by = new Map(q.data.nodes.map((n) => [n.node_id, n]));
  const download = (fmt: "csv" | "xlsx") => api.exportProjectTime(project.id, fmt).catch((e: Error) => setErr(errText(e)));
  const d = q.data;
  return (
    <>
      <div className="card stackv">
        <div className="row between wrap">
          <h3>{project.title} <small className="ptag">{project.code}</small></h3>
          <div className="row">
            <button type="button" className="btn ghost sm" onClick={() => download("xlsx")}>{t("Excel")}</button>
            <button type="button" className="btn ghost sm" onClick={() => download("csv")}>{t("CSV")}</button>
          </div>
        </div>
        <div className="pkpis">
          <span className="pkpi"><b>{fmtHours(d.planned_min)}</b>{t("prévues")}</span>
          <span className="pkpi"><b>{fmtHours(d.spent_min)}</b>{t("passées")}</span>
          <span className={`pkpi${d.spent_min > d.planned_min ? " late" : ""}`}><b>{signed(d.spent_min - d.planned_min)}</b>{t("d'écart")}</span>
        </div>
        <SpentBar planned={d.planned_min} spent={d.spent_min} />
        <p className="note small">{t("Prévu : durée de chaque tâche dans la chronologie multipliée par le nombre de personnes affectées (une au moins).")}</p>
        {d.orphan_min > 0 && <p className="note small">{t("{d} passées sur des tâches mises à la corbeille restent comptées.", { d: fmtHours(d.orphan_min) })}</p>}
        {err && <p className="err" role="alert">{err}</p>}
      </div>
      <div className="card stackv">
        <div className="avscroll">
          <table className="tasklist spenttable">
            <thead>
              <tr>
                <th scope="col" className="c-title">{t("Tâche")}</th>
                <th scope="col" className="num">{t("Prévu")}</th>
                <th scope="col" className="num">{t("Passé")}</th>
                <th scope="col" className="num">{t("Écart")}</th>
                <th scope="col">{t("Consommé")}</th>
              </tr>
            </thead>
            <tbody>
              {sched.data.items.map((i) => {
                const n = by.get(i.id) ?? { planned_min: 0, spent_min: 0 };
                if (i.kind === "jalon") return null;
                return (
                  <tr key={i.id} className={i.level === 0 ? "parent" : undefined}>
                    <th scope="row" className="c-title"><span className="tv-title" style={{ ["--lvl" as string]: i.level }}>{i.title}</span></th>
                    <td className="num">{fmtHours(n.planned_min)}</td>
                    <td className="num">{n.spent_min ? fmtHours(n.spent_min) : "—"}</td>
                    <td className={`num${n.spent_min > n.planned_min ? " late" : ""}`}>{n.spent_min ? signed(n.spent_min - n.planned_min) : ""}</td>
                    <td><SpentBar planned={n.planned_min} spent={n.spent_min} compact /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
      <div className="card stackv">
        <div className="tsec"><h3>{t("Par personne")}</h3><span className="seccount">{d.people.length}</span></div>
        {d.people.length === 0 ? <p className="wempty">{t("Aucun temps saisi pour l'instant.")}</p> : (
          <ul className="wlist">
            {d.people.map((p) => (
              <li key={p.user_id}><span className="grow">{p.display_name}</span><b>{fmtHours(p.minutes)}</b></li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
