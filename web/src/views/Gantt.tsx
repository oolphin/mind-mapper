import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Baseline, type BaselineComparison, type Dependency, type PlanNode, type Schedule, type ScheduleItem, type ScheduleWarning, type Slip, STATUS_LABEL } from "../api";
import { fmtDuration, fmtHours, fromLocalInput, toLocalInput } from "../duration";
import { fmtDateTime, locale, t, useLang } from "../i18n";
import { computeProgress } from "../progress";
import { Icon } from "../components/Icon";
import { ExportMenu } from "../components/ExportMenu";
import { TintDot } from "../components/ColorPicker";
import { tints } from "../colors";
import { useMapActions } from "../mapActions";
import { Grip, MoveButtons, type TreeMove, useTreeMove } from "./work/treeMove";
import { NodePanel } from "./NodePanel";
import { Workspace } from "./Workspace";
import { AcceptanceBadge } from "../components/Acceptance";

const ROW = 34, AXIS = 44, PAD_MIN = 30;
const NO_NODES: PlanNode[] = [];
const NO_DEPS: Dependency[] = [];
// Pas de la graduation, en minutes : on prend le plus petit qui laisse 70 px entre deux repères.
const STEPS = [5, 10, 15, 30, 60, 120, 180, 360, 720, 1440, 2880, 10080];
/** Échelle choisie : « ajustée » remplit la largeur, les autres donnent une largeur fixe par unité (on fait défiler). */
type Scale = "ajuste" | "heures" | "jours" | "semaines" | "mois";
const SCALES: { id: Scale; label: string; unit: number; px: number }[] = [
  { id: "ajuste", label: "Ajustée", unit: 0, px: 0 },
  { id: "heures", label: "Heures", unit: 60, px: 64 },
  { id: "jours", label: "Jours", unit: 1440, px: 90 },
  { id: "semaines", label: "Semaines", unit: 10080, px: 110 },
  { id: "mois", label: "Mois", unit: 43200, px: 140 },
];
const isScale = (v: string | null): v is Scale => SCALES.some((x) => x.id === v);
const readSet = (key: string) => { try { const v: unknown = JSON.parse(localStorage.getItem(key) ?? "[]"); return Array.isArray(v) ? v.filter((x) => typeof x === "string") as string[] : []; } catch { return []; } };

const ms = (iso: string) => new Date(iso).getTime();
const hhmm = (d: Date) => d.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });

const WARNING_TEXT: Record<ScheduleWarning, string> = {
  loop: "Des dépendances entre phases forment une boucle : une partie du planning les ignore. Vérifiez les liens en pointillés sur la carte.",
  overrun: "L'intervention dépasse la fin de la fenêtre prévue.",
  late: "Certaines tâches finissent après leur échéance.",
  estimated: "Des tâches n'ont pas de durée : une heure est comptée pour chacune.",
  no_return_after_deadline: "Le point de non-retour arrive après l'heure limite fixée pour décider d'un retour arrière.",
  rollback_too_long: "Si on décide de revenir en arrière au point de non-retour, le retour ne tient plus dans la fenêtre.",
  rollback_missing: "Des tâches faites avant le point de non-retour n'ont pas d'étape de retour arrière.",
};

function Window({ projectId, s, canEdit }: { projectId: string; s: Schedule; canEdit: boolean }) {
  const qc = useQueryClient();
  const [err, setErr] = useState("");
  const save = useMutation({
    mutationFn: (body: Parameters<typeof api.setWindow>[1]) => api.setWindow(projectId, body),
    onSuccess: () => {
      setErr("");
      qc.invalidateQueries({ queryKey: ["schedule", projectId] });
      qc.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (e: Error) => setErr(e instanceof ApiError && e.status === 403 ? t("Votre rôle ne permet pas cette action.") : e.message),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const v = (k: string) => fromLocalInput(String(f.get(k) || ""));
    save.mutate({ window_start: v("start"), window_end: v("end"), rollback_deadline: v("deadline") });
  }
  return (
    <form className="ganttwin" onSubmit={submit} key={`${s.window_start}${s.window_end}${s.rollback_deadline}`}>
      <label>{t("Début de la fenêtre")}
        <input type="datetime-local" name="start" defaultValue={toLocalInput(s.window_start)} disabled={!canEdit} />
      </label>
      <label>{t("Fin de la fenêtre")}
        <input type="datetime-local" name="end" defaultValue={toLocalInput(s.window_end)} disabled={!canEdit} />
      </label>
      <label title={t("Heure après laquelle on ne décide plus de revenir en arrière")}>{t("Décision de retour arrière avant")}
        <input type="datetime-local" name="deadline" defaultValue={toLocalInput(s.rollback_deadline)} disabled={!canEdit} />
      </label>
      {canEdit && <button className="btn sm" disabled={save.isPending}>{t("Enregistrer")}</button>}
      {err && <p className="err" role="alert">{err}</p>}
    </form>
  );
}

function Summary({ s, onSelect }: { s: Schedule; onSelect: (id: string) => void }) {
  const byId = new Map(s.items.map((i) => [i.id, i]));
  const path = s.critical_path.map((id) => byId.get(id)).filter((i): i is ScheduleItem => !!i);
  const nr = s.no_return;
  const begin = s.window_start ?? s.start;
  const total = Math.round((ms(s.work_end) - ms(begin)) / 60000);
  const after = ms(s.end) > ms(s.work_end);
  return (
    <div className="ganttsum">
      <div className={`stat${s.overrun_min ? " bad" : ""}`}>
        <span>{t("Fin prévue")}</span>
        <strong>{fmtDateTime(s.work_end, { dateStyle: "short", timeStyle: "short" })}</strong>
        <small>
          {s.overrun_min ? t("{d} après la fin de la fenêtre", { d: fmtDuration(s.overrun_min) }) : t("Durée : {d}", { d: fmtDuration(total) })}
          {after && <><br />{t("Suite prévue jusqu'au {d}", { d: fmtDateTime(s.end, { dateStyle: "short", timeStyle: "short" }) })}</>}
        </small>
      </div>
      <div className="stat">
        <span>{t("Chemin critique")}</span>
        <strong>{t(path.length > 1 ? "{n} tâches" : "{n} tâche", { n: path.length })}</strong>
        <small>{t("Si l'une d'elles glisse, toute l'intervention finit plus tard.")}</small>
      </div>
      <div className={`stat${nr.at ? " pnr" : ""}`}>
        <span>{t("Point de non-retour")}</span>
        <strong>{nr.at ? fmtDateTime(nr.at, { dateStyle: "short", timeStyle: "short" }) : t("Aucun")}</strong>
        <small>
          {nr.at
            ? nr.decision_limit
              ? t("Retour arrière : {d}. Décider au plus tard à {h}.", { d: fmtDuration(nr.rollback_min), h: hhmm(new Date(nr.decision_limit)) })
              : t("Retour arrière : {d}.", { d: fmtDuration(nr.rollback_min) })
            : t("Cochez « Point de non-retour » sur la tâche après laquelle on ne peut plus revenir en arrière.")}
        </small>
      </div>
      {path.length > 0 && (
        <details className="stat wide">
          <summary>{t("Ce qui fixe la fin de l'intervention")}</summary>
          <ol className="critlist">
            {path.map((i) => (
              <li key={i.id}>
                <button className="linkish" onClick={() => onSelect(i.id)}>{i.title}</button>
                <span className="note"> · {fmtDuration(i.duration_min)}{i.estimated ? t(" (estimée)") : ""}</span>
              </li>
            ))}
          </ol>
          {s.late.length > 0 && (
            <>
              <strong>{t("En retard sur leur échéance")}</strong>
              <ul className="critlist">
                {s.late.map((l) => (
                  <li key={l.id}><button className="linkish" onClick={() => onSelect(l.id)}>{l.title}</button>
                    <span className="note"> · {t("{d} de retard", { d: fmtDuration(l.minutes) })}</span></li>
                ))}
              </ul>
            </>
          )}
        </details>
      )}
    </div>
  );
}

/** Écart signé lisible : « +1 h 30 », « −20 min », « à l'heure ». */
export function fmtSlip(min: number | null): string {
  if (!min) return t("à l'heure");
  return (min > 0 ? "+" : "") + fmtHours(min);
}

/** Plannings de référence : figer le planning, choisir celui qu'on compare, renommer, supprimer. */
function Baselines({ projectId, list, current, onPick, canEdit, onClose }: {
  projectId: string; list: Baseline[]; current: string | null; onPick: (id: string | null) => void; canEdit: boolean; onClose: () => void;
}) {
  const qc = useQueryClient();
  const [err, setErr] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const done = () => { setErr(""); void qc.invalidateQueries({ queryKey: ["baselines", projectId] }); void qc.invalidateQueries({ queryKey: ["baseline-compare", projectId] }); };
  const fail = (e: Error) => setErr(e instanceof ApiError && e.status === 403 ? t("Votre rôle ne permet pas cette action.") : e.message);
  const freeze = useMutation({
    mutationFn: (body: { name: string; note: string | null; is_primary: boolean }) => api.freezeBaseline(projectId, body),
    onSuccess: (b) => { done(); onPick(b.id); }, onError: fail,
  });
  const edit = useMutation({
    mutationFn: ({ id, ...body }: { id: string; name?: string; note?: string | null; is_primary?: boolean }) => api.editBaseline(projectId, id, body),
    onSuccess: () => { setRenaming(null); done(); }, onError: fail,
  });
  const drop = useMutation({
    mutationFn: (id: string) => api.deleteBaseline(projectId, id),
    onSuccess: (_, id) => { if (current === id) onPick(null); done(); }, onError: fail,
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    freeze.mutate({ name: String(f.get("name")).trim(), note: String(f.get("note") || "").trim() || null, is_primary: f.get("primary") === "on" });
    e.currentTarget.reset();
  }
  const when = (iso: string | null) => (iso ? fmtDateTime(iso, { dateStyle: "short", timeStyle: "short" }) : "—");
  return (
    <section className="card baselines" aria-label={t("Plannings de référence")}>
      <div className="row between">
        <h2>{t("Plannings de référence")}</h2>
        <button type="button" className="btn ghost sm" onClick={onClose}>{t("Fermer")}</button>
      </div>
      <p className="note">{t("Figer le planning garde les dates de chaque tâche telles qu'elles sont maintenant. La Chronologie montre ensuite ce qui a glissé par rapport à la référence choisie.")}</p>
      {canEdit && (
        <form className="row wrap" onSubmit={submit}>
          <label>{t("Nom")}<input name="name" required maxLength={120} placeholder={t("Planning validé au lancement")} /></label>
          <label className="grow">{t("Note")}<input name="note" maxLength={2000} placeholder={t("Validé en comité du 3 mars, par exemple")} /></label>
          <label className="fcheck"><input type="checkbox" name="primary" defaultChecked />{t("Référence principale")}</label>
          <button className="btn sm" disabled={freeze.isPending}>{t("Figer le planning actuel")}</button>
        </form>
      )}
      {list.length === 0 ? <p className="wempty">{t("Aucun planning figé pour l'instant.")}</p> : (
        <ul className="wlist">
          {list.map((b) => (
            <li key={b.id} className={b.id === current ? "sel" : undefined}>
              {renaming === b.id ? (
                <form className="row grow" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); edit.mutate({ id: b.id, name: String(f.get("name")).trim(), note: String(f.get("note") || "").trim() || null }); }}>
                  <input name="name" defaultValue={b.name} required maxLength={120} aria-label={t("Nom")} />
                  <input name="note" defaultValue={b.note ?? ""} maxLength={2000} className="grow" aria-label={t("Note")} />
                  <button className="btn sm">{t("Enregistrer")}</button>
                  <button type="button" className="btn ghost sm" onClick={() => setRenaming(null)}>{t("Annuler")}</button>
                </form>
              ) : (
                <>
                  <button type="button" className="rowtitle" onClick={() => onPick(b.id)} title={t("Comparer à cette référence")}>
                    {b.name}{b.is_primary && <small className="ptag">{t("principale")}</small>}
                  </button>
                  <span className="note small grow">
                    {t("figé le {d} par {who} · fin prévue alors : {end}", { d: when(b.created_at), who: b.created_by ?? "?", end: when(b.end_at) })}
                    {b.note && <> · {b.note}</>}
                  </span>
                  {canEdit && (
                    <>
                      {!b.is_primary && <button type="button" className="linkish" onClick={() => edit.mutate({ id: b.id, is_primary: true })}>{t("Rendre principale")}</button>}
                      <button type="button" className="linkish" onClick={() => setRenaming(b.id)}>{t("Renommer")}</button>
                      <button type="button" className="linkish danger" onClick={() => { if (confirm(t("Supprimer la référence « {name} » ?", { name: b.name }))) drop.mutate(b.id); }}>{t("Supprimer")}</button>
                    </>
                  )}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {err && <p className="err" role="alert">{err}</p>}
    </section>
  );
}

/** Glissements par rapport à la référence : fin de l'intervention et tâches décalées. */
function SlipSummary({ c, onSelect }: { c: BaselineComparison; onSelect: (id: string) => void }) {
  const moved = c.items.filter((i) => i.state === "moved" && i.end_delta_min).sort((a, b) => Math.abs(b.end_delta_min ?? 0) - Math.abs(a.end_delta_min ?? 0));
  const removed = c.items.filter((i) => i.state === "removed" && !c.items.some((x) => x.parent_id === i.id));
  const late = (c.end_delta_min ?? 0) > 0;
  return (
    <div className="ganttsum slipsum">
      <div className={`stat${late ? " bad" : ""}`}>
        <span>{t("Par rapport à « {name} »", { name: c.baseline.name })}</span>
        <strong>{c.end_delta_min === null ? "—" : fmtSlip(c.end_delta_min)}</strong>
        <small>{late ? t("La fin de l'intervention a glissé.") : (c.end_delta_min ?? 0) < 0 ? t("La fin arrive plus tôt que prévu.") : t("La fin tient la date de la référence.")}</small>
      </div>
      <div className="stat">
        <span>{t("Tâches décalées")}</span>
        <strong>{c.moved}</strong>
        <small>{t("{late} plus tard, {early} plus tôt · {n} nouvelle(s), {r} retirée(s)", { late: c.later, early: c.earlier, n: c.new, r: c.removed })}</small>
      </div>
      {(moved.length > 0 || removed.length > 0) && (
        <details className="stat wide">
          <summary>{t("Détail des glissements")}</summary>
          <ul className="critlist">
            {moved.slice(0, 30).map((i) => (
              <li key={i.id}>
                <button className="linkish" onClick={() => onSelect(i.id)}>{i.title}</button>
                <span className={`note slip${(i.end_delta_min ?? 0) > 0 ? " late" : " early"}`}> · {t("fin {d}", { d: fmtSlip(i.end_delta_min) })}</span>
              </li>
            ))}
            {removed.map((i) => <li key={i.id}><s>{i.title}</s> <span className="note">· {t("retirée de la carte")}</span></li>)}
          </ul>
        </details>
      )}
    </div>
  );
}

function Rollback({ s, onSelect }: { s: Schedule; onSelect: (id: string) => void }) {
  const nr = s.no_return;
  if (!nr.at) return null;
  return (
    <section className="card rollback" aria-label={t("Plan de retour arrière")}>
      <div className="row between">
        <h2>{t("Plan de retour arrière")}</h2>
        <span className="note">{t("Total : {d}", { d: fmtDuration(nr.rollback_min) })}</span>
      </div>
      <p className="note">{t("À dérouler dans cet ordre si on renonce avant le point de non-retour : on défait d'abord ce qui a été fait en dernier.")}</p>
      {nr.rollback.length === 0 ? <p className="note">{t("Rien n'est prévu avant le point de non-retour.")}</p> : (
        <ol>
          {nr.rollback.map((r) => (
            <li key={r.id} className={r.rollback_plan ? undefined : "missing"}>
              <button className="linkish" onClick={() => onSelect(r.id)}>{r.title}</button>
              {r.rollback_min !== null && <span className="note"> · {fmtDuration(r.rollback_min)}</span>}
              <div>{r.rollback_plan ?? t("Étape de retour arrière à écrire")}</div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function slipTip(x: Slip | undefined): string {
  if (!x) return "";
  if (x.state === "new") return `\n${t("Ajoutée après la référence")}`;
  if (x.state !== "moved" || !x.base_start || !x.base_end) return "";
  return `\n${t("Référence : {a} → {b}", { a: fmtDateTime(x.base_start, { dateStyle: "short", timeStyle: "short" }), b: hhmm(new Date(x.base_end)) })}`
    + `\n${t("Début {s}, fin {e}", { s: fmtSlip(x.start_delta_min), e: fmtSlip(x.end_delta_min) })}`;
}

function Chart({ s, deps, selected, onSelect, zoom, focus, scale, names, folded, onFold, nodes, move, slips }: {
  s: Schedule; deps: Dependency[]; selected: string | null; onSelect: (id: string) => void; zoom: number; focus: boolean;
  scale: Scale; names: Map<string, string>; folded: Set<string>; onFold: (id: string) => void; nodes: PlanNode[]; move: TreeMove;
  /** Glissements par rapport à la référence choisie (vide : pas de comparaison). */
  slips?: Map<string, Slip>;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(800);
  const tinted = useMemo(() => tints(nodes), [nodes]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Vue « fenêtre » : la nuit d'intervention seule, la préparation et la clôture sortent du cadre.
  const bounds = focus && s.window_start
    ? [s.window_start, s.window_end ?? s.work_end, s.work_end, s.no_return.at]
    : [s.start, s.end, s.window_start, s.window_end, s.no_return.at];
  const baseTimes = slips && !(focus && s.window_start) ? [...slips.values()].flatMap((x) => [x.base_start, x.base_end]) : [];
  const times = [...bounds, ...baseTimes].filter((x): x is string => !!x).map(ms);
  const from = Math.min(...times) - PAD_MIN * 60000, to = Math.max(...times) + PAD_MIN * 60000;
  const span = Math.max(60, (to - from) / 60000);
  const labelW = Math.min(280, Math.max(160, width * 0.28));
  const fit = Math.max(200, width - labelW - 8) / span;
  const sc = SCALES.find((x) => x.id === scale)!;
  const ppm = (sc.unit ? sc.px / sc.unit : fit) * zoom; // pixels par minute
  const chartW = Math.max(200, Math.round(span * ppm));
  const x = (iso: string | number) => ((typeof iso === "number" ? iso : ms(iso)) - from) / 60000 * ppm;
  const parents = new Set(s.items.map((r) => r.parent_id).filter(Boolean));
  // Branches repliées : leurs sous-lignes disparaissent, la phase garde sa barre de synthèse.
  const rows: ScheduleItem[] = [];
  let skipBelow: number | null = null;
  for (const r of s.items) {
    if (skipBelow !== null && r.level > skipBelow) continue;
    skipBelow = null;
    rows.push(r);
    if (folded.has(r.id) && parents.has(r.id)) skipBelow = r.level;
  }
  // Une dépendance vers une ligne cachée se raccroche à sa branche repliée.
  const shownIds = new Set(rows.map((r) => r.id));
  const parentOf = new Map(s.items.map((r) => [r.id, r.parent_id]));
  const visibleOf = (id: string) => { let cur: string | null | undefined = id; while (cur && !shownIds.has(cur)) cur = parentOf.get(cur); return cur ?? null; };
  const pct = useMemo(() => computeProgress(nodes), [nodes]);
  const height = AXIS + rows.length * ROW + 8;
  const index = new Map(rows.map((r, i) => [r.id, i]));
  const step = sc.unit && sc.unit < 43200 ? sc.unit : STEPS.find((st) => st * ppm >= 70) ?? STEPS[STEPS.length - 1];

  const ticks: { at: number; label: string; day: string | null }[] = [];
  let lastDay = "";
  if (scale === "mois") {
    // Mois du calendrier : graduations au premier de chaque mois.
    const d0 = new Date(from);
    for (let d = new Date(d0.getFullYear(), d0.getMonth() + 1, 1); d.getTime() <= to; d = new Date(d.getFullYear(), d.getMonth() + 1, 1)) {
      ticks.push({ at: d.getTime(), label: d.toLocaleDateString(locale(), { month: "long", year: "numeric" }), day: null });
    }
  } else {
    // Semaines : on aligne sur le lundi ; sinon sur un multiple du pas.
    const first = step === 10080
      ? (() => { const d = new Date(from); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() + ((8 - d.getDay()) % 7 || 7)); return d.getTime(); })()
      : step >= 1440
        ? (() => { const d = new Date(from); d.setHours(24, 0, 0, 0); return d.getTime(); })()
        : Math.ceil(from / (step * 60000)) * step * 60000;
    for (let at = first; at <= to; at += step * 60000) {
      const d = new Date(at);
      const day = d.toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" });
      ticks.push({ at, label: step >= 1440 ? day : hhmm(d), day: step < 1440 && day !== lastDay ? day : null });
      lastDay = day;
    }
  }

  const y = (i: number) => AXIS + i * ROW + ROW / 2;
  const marks: { at: string; cls: string; label: string }[] = [];
  if (s.window_start) marks.push({ at: s.window_start, cls: "win", label: t("Début de fenêtre") });
  if (s.window_end) marks.push({ at: s.window_end, cls: "win", label: t("Fin de fenêtre") });
  if (s.rollback_deadline) marks.push({ at: s.rollback_deadline, cls: "deadline", label: t("Décision retour arrière") });
  if (s.no_return.at) marks.push({ at: s.no_return.at, cls: "pnr", label: t("Point de non-retour") });
  // Étiquettes des repères décalées d'une ligne quand deux repères sont trop proches.
  marks.sort((a, b) => ms(a.at) - ms(b.at));
  const lift = marks.map(() => 0);
  marks.forEach((m, i) => { if (i && x(m.at) - x(marks[i - 1].at) < 140 && !lift[i - 1]) lift[i] = 15; });
  const nowMs = ms(s.now);
  const showNow = nowMs >= from && nowMs <= to;

  return (
    <div className="gantt" ref={box}>
      <div className="ganttlabels" style={{ width: labelW, height }}>
        <div className="ganttaxisgap" style={{ height: AXIS }} />
        {rows.map((r) => {
          const isParent = parents.has(r.id), closed = folded.has(r.id), p = pct.get(r.id), node = nodes.find((n) => n.id === r.id);
          const drag = move.rowProps(r.id);
          const tint = tinted.get(r.id);
          return (
            <div key={r.id} {...drag} className={`glrow grow-${isParent ? "phase" : r.kind}${r.id === selected ? " sel" : ""}${r.critical ? " crit" : ""} ${drag.className}${tint ? (tint.own ? " tinted-gl" : " tinted-gl inh") : ""}`}
              style={tint ? { height: ROW, paddingLeft: 2 + r.level * 14, ["--c" as string]: tint.color } : { height: ROW, paddingLeft: 2 + r.level * 14 }}>
              {move.canMove && <Grip />}
              {isParent ? (
                <button type="button" className="fold" aria-expanded={!closed} onClick={() => onFold(r.id)}
                  aria-label={closed ? t("Déplier « {title} »", { title: r.title }) : t("Replier « {title} »", { title: r.title })}>
                  <span className={`chev${closed ? "" : " down"}`}><Icon name="caret" size={12} /></span>
                </button>
              ) : <span className="fold" aria-hidden="true" />}
              <button type="button" className="glname" onClick={() => onSelect(r.id)} title={`${r.title} · ${STATUS_LABEL[r.status]}`}>
                <i className={`dot s-${r.status}`} aria-hidden />
                <TintDot tint={tint} />
                <span>{r.title}</span>
                {r.is_no_return && <b className="pnrtag" title={t("Point de non-retour")}>{t("PNR")}</b>}
              </button>
              <AcceptanceBadge acc={node?.acceptance} iconOnly />
              {node && <MoveButtons node={node} data={nodes} move={move} />}
              {p && <span className={`glpct${p.pct === 100 ? " full" : ""}`} title={t("Avancement")}>{p.pct} %</span>}
            </div>
          );
        })}
      </div>
      <div className="ganttscroll">
        <svg width={chartW} height={height} role="img" aria-label={t("Chronologie de l'intervention")}>
          <defs>
            <marker id="garrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0,0 L8,4 L0,8 z" className="garrowhead" />
            </marker>
          </defs>
          {rows.map((r, i) => i % 2 === 1 && <rect key={r.id} className="gstripe" x={0} y={AXIS + i * ROW} width={chartW} height={ROW} />)}
          {s.window_start && s.window_end && (
            <rect className="gwindow" x={x(s.window_start)} y={AXIS} width={Math.max(0, x(s.window_end) - x(s.window_start))} height={height - AXIS} />
          )}
          {ticks.map((tk) => (
            <g key={tk.at}>
              <line className="gtick" x1={x(tk.at)} x2={x(tk.at)} y1={AXIS - 6} y2={height} />
              <text className="glabel" x={x(tk.at) + 3} y={AXIS - 10}>{tk.label}</text>
              {tk.day && <text className="gday" x={x(tk.at) + 3} y={14}>{tk.day}</text>}
            </g>
          ))}
          {deps.map((d) => {
            const va = visibleOf(d.depends_on_id), vb = visibleOf(d.node_id);
            if (!va || !vb || va === vb) return null;
            const a = index.get(va), b = index.get(vb);
            if (a === undefined || b === undefined) return null;
            const x1 = x(rows[a].end), x2 = x(rows[b].start), y1 = y(a), y2 = y(b);
            const mid = Math.max(x1 + 8, Math.min(x2 - 8, x1 + 12));
            return <path key={`${d.depends_on_id}-${d.node_id}`} className="gdep" markerEnd="url(#garrow)"
              d={`M${x1},${y1} H${mid} V${y2} H${x2 - 1}`} />;
          })}
          {rows.map((r, i) => {
            const sum = parents.has(r.id), who = names.get(r.id), milestone = r.kind === "jalon" && !sum;
            const sl = slips?.get(r.id);
            const slipTxt = !sl ? "" : sl.state === "new" ? t("nouvelle") : sl.end_delta_min ? fmtSlip(sl.end_delta_min) : "";
            const x1 = x(r.start), w = Math.max(milestone ? 0 : 3, x(r.end) - x1), cy = y(i);
            const cls = `gbar k-${sum ? "phase" : r.kind} s-${r.status}${r.critical ? " crit" : ""}${r.estimated ? " est" : ""}${r.id === selected ? " sel" : ""}`;
            const tip = `${r.title}\n${fmtDateTime(r.start, { dateStyle: "short", timeStyle: "short" })} → ${hhmm(new Date(r.end))} · ${fmtDuration(r.duration_min)}`
              + (r.critical ? `\n${t("Sur le chemin critique")}` : r.slack_min ? `\n${t("Marge : {d}", { d: fmtDuration(r.slack_min) })}` : "");
            return (
              <g key={r.id} className={cls} onClick={() => onSelect(r.id)}>
                <title>{tip + slipTip(slips?.get(r.id))}</title>
                {slips?.get(r.id)?.base_start && slips.get(r.id)!.state === "moved" && (
                  // Position dans la référence : cadre en pointillés derrière la barre actuelle.
                  <rect className="gbase" x={x(slips.get(r.id)!.base_start!)} y={cy - 12} rx={4} height={24}
                    width={Math.max(milestone ? 10 : 3, x(slips.get(r.id)!.base_end!) - x(slips.get(r.id)!.base_start!))} />
                )}
                {milestone ? (
                  <path d={`M${x1},${cy - 8} L${x1 + 8},${cy} L${x1},${cy + 8} L${x1 - 8},${cy} z`} />
                ) : sum ? (
                  <path d={`M${x1},${cy + 7} V${cy - 5} H${x1 + w} V${cy + 7} L${x1 + w - 5},${cy + 1} H${x1 + 5} z`} />
                ) : (
                  <rect x={x1} y={cy - 9} width={w} height={18} rx={4} />
                )}
                {tinted.get(r.id) && !milestone && (
                  // Liseré de la couleur de repérage sous la barre (l'état garde la couleur de la barre).
                  <rect className="gtint" x={x1} y={cy + (sum ? 8 : 10)} width={w} height={3} rx={1.5} fill={tinted.get(r.id)!.color}
                    opacity={tinted.get(r.id)!.own ? 1 : 0.5} />
                )}
                {!milestone && !sum && w > 52 && (
                  <text className="gdur" x={x1 + 6} y={cy + 4}>{fmtDuration(r.duration_min)}</text>
                )}
                {r.due_at && (
                  <path className={`gdue${ms(r.due_at) < ms(r.end) && r.status !== "termine" ? " late" : ""}`}
                    d={`M${x(r.due_at) - 5},${cy - 15} h10 l-5,6 z`}><title>{t("Échéance : {d}", { d: fmtDateTime(r.due_at, { dateStyle: "short", timeStyle: "short" }) })}</title></path>
                )}
                {slipTxt && (
                  // Écart de fin par rapport à la référence, juste après la barre, avant les noms.
                  <text className={`gslip${sl!.state === "new" ? " new" : (sl!.end_delta_min ?? 0) > 0 ? " late" : " early"}`}
                    x={x1 + w + (milestone ? 12 : 6)} y={cy + 4}>{slipTxt}</text>
                )}
                {who && <text className="gwho" x={x1 + w + (milestone ? 12 : 6) + (slipTxt ? slipTxt.length * 6.5 + 8 : 0)} y={cy + 4}>{who}</text>}
                {r.is_no_return && <text className="gflag" x={x1 - 4} y={cy - 11} textAnchor="end">⛔</text>}
              </g>
            );
          })}
          {marks.map((m, i) => (
            <g key={m.cls + m.at} className={`gmark ${m.cls}`}>
              <line x1={x(m.at)} x2={x(m.at)} y1={AXIS - 4} y2={height} />
              <text x={x(m.at) > chartW - 130 ? x(m.at) - 4 : x(m.at) + 4} y={height - 6 - lift[i]}
                textAnchor={x(m.at) > chartW - 130 ? "end" : "start"}>{m.label}</text>
            </g>
          ))}
          {showNow && (
            <g className="gmark now">
              <line x1={x(nowMs)} x2={x(nowMs)} y1={AXIS - 4} y2={height} />
              <text x={x(nowMs) + 4} y={AXIS + 12}>{t("Maintenant")}</text>
            </g>
          )}
        </svg>
      </div>
    </div>
  );
}

/** Chronologie (Gantt) de l'intervention, calculée depuis les dépendances de la carte. */
export function Gantt({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
  useLang();
  const [fromNow, setFromNow] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [focus, setFocus] = useState(true);
  const [scale, setScaleState] = useState<Scale>(() => { const v = localStorage.getItem("mm.chrono.echelle"); return isScale(v) ? v : "ajuste"; });
  const setScale = (v: Scale) => { setScaleState(v); setZoom(1); try { localStorage.setItem("mm.chrono.echelle", v); } catch { /* choix pour la visite */ } };
  const [showNames, setShowNames] = useState(() => localStorage.getItem("mm.chrono.noms") !== "0");
  useEffect(() => { try { localStorage.setItem("mm.chrono.noms", showNames ? "1" : "0"); } catch { /* idem */ } }, [showNames]);
  const foldKey = `mm.chrono.replies.${projectId}`;
  const [folded, setFolded] = useState<Set<string>>(() => new Set(readSet(foldKey)));
  useEffect(() => { setFolded(new Set(readSet(foldKey))); }, [foldKey]);
  const onFold = (id: string) => setFolded((cur) => {
    const next = new Set(cur);
    if (next.has(id)) next.delete(id); else next.add(id);
    try { localStorage.setItem(foldKey, JSON.stringify([...next])); } catch { /* idem */ }
    return next;
  });
  const [selected, setSelected] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const qc = useQueryClient();
  const sched = useQuery({ queryKey: ["schedule", projectId, fromNow], queryFn: () => api.schedule(projectId, fromNow) });
  // Planning de référence comparé : celui choisi (gardé dans le navigateur), sinon la référence principale.
  const refKey = `mm.chrono.reference.${projectId}`;
  const [refChoice, setRefChoice] = useState<string | null>(() => localStorage.getItem(refKey));
  useEffect(() => { setRefChoice(localStorage.getItem(refKey)); }, [refKey]);
  const pickRef = (id: string | null) => { setRefChoice(id ?? "none"); try { localStorage.setItem(refKey, id ?? "none"); } catch { /* choix pour la visite */ } };
  const [showRefs, setShowRefs] = useState(false);
  const baselines = useQuery({ queryKey: ["baselines", projectId], queryFn: () => api.baselines(projectId) });
  const refId = refChoice === "none" ? null
    : (baselines.data ?? []).find((b) => b.id === refChoice)?.id ?? (baselines.data ?? []).find((b) => b.is_primary)?.id ?? null;
  const comparison = useQuery({
    queryKey: ["baseline-compare", projectId, refId, sched.dataUpdatedAt],
    queryFn: () => api.compareBaseline(projectId, refId!),
    enabled: !!refId && !fromNow,
  });
  const slips = useMemo(() => (comparison.data && refId && !fromNow ? new Map(comparison.data.items.map((i) => [i.id, i])) : undefined), [comparison.data, refId, fromNow]);
  const { data: nodes = NO_NODES } = useQuery({ queryKey: ["nodes", projectId], queryFn: () => api.nodes(projectId) });
  const deps = useQuery({ queryKey: ["deps", projectId], queryFn: () => api.dependencies(projectId) });
  const current = useMemo(() => nodes.find((n) => n.id === selected) ?? null, [nodes, selected]);
  // Reclasser les lignes : l'ordre des tâches sœurs, comme dans l'Arbre (le planning, lui, suit les dépendances).
  const actions = useMapActions(projectId);
  const move = useTreeMove({
    data: nodes, canMove: canEdit, selected,
    onMove: (id, to, label) => { const n = nodes.find((x) => x.id === id); if (n) actions.reorder(n, to, nodes, label).catch((e: Error) => setMessage(e.message)); },
    onOpen: (id) => { if (folded.has(id)) onFold(id); },
  });
  const directory = useQuery({ queryKey: ["directory"], queryFn: api.directory });
  // Noms des personnes au bout des barres, le responsable en premier.
  const names = useMemo(() => {
    const out = new Map<string, string>();
    if (!showNames) return out;
    const nameOf = new Map((directory.data ?? []).map((p) => [p.id, p.display_name]));
    for (const n of nodes) {
      const list = [...n.assignees].sort((a, b) => Number(b.is_lead) - Number(a.is_lead)).map((a) => nameOf.get(a.user_id)).filter(Boolean);
      if (list.length) out.set(n.id, list.join(", "));
    }
    return out;
  }, [nodes, directory.data, showNames]);
  const s = sched.data;

  if (sched.isPending) return <p>{t("Chargement…")}</p>;
  if (sched.error || !s) return <p className="err">{sched.error?.message}</p>;

  // Réglages de la chronologie, dans la barre au-dessus du plan (même place que les outils de la carte).
  const tools = (
    <div className="maptools">
      <div className="seg" role="group" aria-label={t("Base du planning")}>
        <button aria-pressed={!fromNow} onClick={() => setFromNow(false)}
          title={t("Le planning tel que prévu, depuis le début de la fenêtre")}>{t("Prévu")}</button>
        <button aria-pressed={fromNow} onClick={() => setFromNow(true)}
          title={t("Ce qui n'est pas fini repart de l'heure actuelle : on voit tout de suite si la fin glisse")}>{t("Recalé sur maintenant")}</button>
      </div>
      {s.window_start && (
        <div className="seg" role="group" aria-label={t("Période affichée")}>
          <button aria-pressed={focus} onClick={() => { setFocus(true); setZoom(1); }}
            title={t("Seulement la fenêtre d'intervention")}>{t("Fenêtre")}</button>
          <button aria-pressed={!focus} onClick={() => { setFocus(false); setZoom(1); }}
            title={t("De la préparation à la clôture")}>{t("Tout")}</button>
        </div>
      )}
      <label className="gscale">{t("Échelle")}
        <select value={scale} onChange={(e) => setScale(e.target.value as Scale)}>
          {SCALES.map((x) => <option key={x.id} value={x.id}>{t(x.label)}</option>)}
        </select>
      </label>
      <button type="button" className={`btn ghost small tb${showNames ? " on" : ""}`} aria-pressed={showNames} onClick={() => setShowNames((v) => !v)} aria-label={t("Noms")}
        title={t("Afficher les personnes au bout de chaque barre")}>
        <Icon name="people" /><span className="lbl">{t("Noms")}</span>
      </button>
      <label className="gscale" title={t("Comparer le planning à une référence figée")}>{t("Référence")}
        <select value={refId ?? ""} onChange={(e) => pickRef(e.target.value || null)} disabled={fromNow}>
          <option value="">{t("Aucune")}</option>
          {(baselines.data ?? []).map((b) => <option key={b.id} value={b.id}>{b.name}{b.is_primary ? ` (${t("principale")})` : ""}</option>)}
        </select>
      </label>
      <button type="button" className={`btn ghost small tb${showRefs ? " on" : ""}`} aria-pressed={showRefs} onClick={() => setShowRefs((v) => !v)}
        title={t("Figer le planning actuel, gérer les références")} aria-label={t("Références")}>
        <Icon name="flag" /><span className="lbl">{t("Figer…")}</span>
      </button>
      {folded.size > 0 && <button type="button" className="btn ghost small" onClick={() => { setFolded(new Set()); try { localStorage.removeItem(foldKey); } catch { /* idem */ } }}>{t("Tout déplier")}</button>}
      <div className="zoom" role="group" aria-label={t("Zoom")}>
        <button className="btn ghost small" onClick={() => setZoom((z) => Math.max(0.5, z / 1.5))} aria-label={t("Dézoomer")}>−</button>
        <button className="btn ghost small" onClick={() => setZoom(1)} disabled={zoom === 1}>{t("Ajuster")}</button>
        <button className="btn ghost small" onClick={() => setZoom((z) => Math.min(40, z * 1.5))} aria-label={t("Zoomer")}>+</button>
      </div>
      <span className="legend">
        <i className="lg crit" />{t("chemin critique")}
        <i className="lg est" />{t("durée estimée")}
        <i className="lg pnr" />{t("point de non-retour")}
        {slips && <><i className="lg base" />{t("position dans la référence")}</>}
      </span>
      <ExportMenu projectId={projectId} onError={setMessage}
        scope={{ view: "chrono", filtered: false, columns: ["wbs", "title", "start", "end", "duration", "slack", "critical", "no_return", "status", "assignees"] }} />
    </div>
  );
  const chart = (
    <div className="ganttview">
      <Window projectId={projectId} s={s} canEdit={canEdit} />
      {s.warnings.length > 0 && (
        <ul className="gwarn" role="status">
          {s.warnings.map((w) => <li key={w} className={w === "estimated" ? "info" : undefined}>{t(WARNING_TEXT[w])}{w === "estimated" ? ` (${s.estimated_count})` : ""}</li>)}
        </ul>
      )}
      {showRefs && <Baselines projectId={projectId} list={baselines.data ?? []} current={refId} onPick={pickRef} canEdit={canEdit} onClose={() => setShowRefs(false)} />}
      <Summary s={s} onSelect={setSelected} />
      {comparison.data && slips && <SlipSummary c={comparison.data} onSelect={setSelected} />}
      {s.items.length === 0 ? <p className="empty">{t("La carte est vide : ajoutez des tâches pour voir la chronologie.")}</p>
        : <Chart s={s} deps={deps.data ?? NO_DEPS} selected={selected} onSelect={setSelected} zoom={zoom} focus={focus}
          scale={scale} names={names} folded={folded} onFold={onFold} nodes={nodes} move={move} slips={slips} />}
      <Rollback s={s} onSelect={setSelected} />
      {message && <p className="err" role="alert">{message} <button className="link" onClick={() => setMessage("")}>{t("OK")}</button></p>}
    </div>
  );
  return (
    <Workspace tools={tools} map={chart} panel={
      current ? <NodePanel projectId={projectId} node={current} all={nodes} onSelect={setSelected} canEdit={canEdit}
        onError={(e) => { setMessage(e.message); qc.invalidateQueries({ queryKey: ["schedule", projectId] }); }} />
        : <aside className="card panel"><p>{t("Cliquez une barre ou un intitulé pour régler sa durée, son début au plus tôt et son retour arrière.")}</p></aside>
    } />
  );
}
