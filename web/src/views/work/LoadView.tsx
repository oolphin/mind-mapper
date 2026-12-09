// Vue Charge : qui est occupé combien sur une période, tâche par tâche.
//
// À gauche, la matrice tâches × personnes : le temps que chaque personne passe sur chaque tâche
// pendant la période (les phases additionnent leurs tâches). Une case rouge signale une personne
// prévue au même moment sur deux tâches. En bas, le total par personne et son pourcentage de
// charge par rapport à ce qu'elle peut faire sur la période. À droite, le même pourcentage en
// histogramme, avec la zone confortable en vert, la zone d'alerte en orange et le dépassement en rouge.
//
// Les dates viennent de la chronologie (dépendances, durées, fenêtre) : rien n'est stocké à part.
// Les réglages (période, unité, heures par jour, week-end, seuil) restent dans le navigateur.
import { useQuery } from "@tanstack/react-query";
import { Fragment, useMemo, useState } from "react";
import { api, type PlanNode } from "../../api";
import { ChecklistChip, ChecklistRow, ChecklistSwitch, useChecklistDisplay } from "../../components/ChecklistBlock";
import { Icon } from "../../components/Icon";
import { initials } from "../../components/ModeSwitch";
import { fmtDuration, fromLocalInput, toLocalInput } from "../../duration";
import { fmtDateTime, fmtNumber, t } from "../../i18n";
import { hideCollapsed, NOBODY_KEY, treeOrder } from "../../workViews";
import { computeLoad, type LoadItem, loadLevel, type LoadPreset, presetRange, shiftRange } from "../../workload";
import { useStored } from "./shared";
import { useExportScope } from "../../components/ExportMenu";
import { Grip, MoveButtons, type MoveFn, useTreeMove } from "./treeMove";
import { AcceptanceBadge } from "../../components/Acceptance";
import { TintDot, tintProps } from "../../components/ColorPicker";
import { tints } from "../../colors";
import { absentMinutes, periodDuring, personCapacity } from "../../availability";
import { AVAIL_LABEL } from "../../components/Availability";

interface Settings { unit: "h" | "j"; hoursPerDay: number; weekends: boolean | "auto"; warn: number; onlyPeriod: boolean }
const DEFAULTS: Settings = { unit: "h", hoursPerDay: 7, weekends: "auto", warn: 80, onlyPeriod: true };
const isSettings = (v: unknown): v is Settings => {
  const s = v as Settings;
  return !!s && (s.unit === "h" || s.unit === "j") && typeof s.hoursPerDay === "number" && s.hoursPerDay > 0 && s.hoursPerDay <= 24
    && (typeof s.weekends === "boolean" || s.weekends === "auto") && typeof s.warn === "number" && typeof s.onlyPeriod === "boolean";
};
const PRESETS: { id: LoadPreset; label: string }[] = [
  { id: "intervention", label: "Toute l'intervention" }, { id: "fenetre", label: "Fenêtre d'intervention" },
  { id: "semaine", label: "Cette semaine" }, { id: "mois", label: "Ce mois-ci" }, { id: "libre", label: "Dates choisies" },
];
const isPreset = (v: unknown): v is LoadPreset => PRESETS.some((p) => p.id === v);
const isIds = (v: unknown): v is string[] => Array.isArray(v) && v.every((x) => typeof x === "string");
const NO_NODES: PlanNode[] = [];

export function LoadView({ projectId, data, nameOf, selected, onSelect, onMove, canStatus = false }: {
  projectId: string; data: PlanNode[]; nameOf: (id: string) => string; selected: string | null; onSelect: (id: string) => void;
  /** Droit de cocher les check-lists. */
  canStatus?: boolean;
  /** Reclasser les lignes ; absent sans le droit de modifier la structure. */
  onMove?: MoveFn;
}) {
  const sched = useQuery({ queryKey: ["schedule", projectId, false], queryFn: () => api.schedule(projectId) });
  // Disponibilités : temps partiel et absences de chacun, déduits de sa capacité.
  const avail = useQuery({ queryKey: ["project-availability", projectId], queryFn: () => api.projectAvailability(projectId) });
  const [opts, setOpts] = useStored<Settings>("mm.charge.reglages", DEFAULTS, isSettings);
  const [preset, setPreset] = useStored<LoadPreset>(`mm.charge.periode.${projectId}`, "intervention", isPreset);
  const [folded, setFolded] = useStored<string[]>(`mm.charge.replies.${projectId}`, [], isIds);
  const checklists = useChecklistDisplay(projectId);
  const [custom, setCustom] = useState<{ from: Date; to: Date } | null>(null);
  const s = sched.data;
  const reorder = useTreeMove({
    data, canMove: !!onMove, selected, onMove: (id, to, label) => onMove?.(id, to, label),
    onOpen: (id) => { if (folded.includes(id)) setFolded(folded.filter((x) => x !== id)); },
  });

  const range = useMemo(() => {
    if (!s) return null;
    if (preset === "libre" && custom) return custom;
    return presetRange(preset === "libre" ? "intervention" : preset, s);
  }, [s, preset, custom]);

  const nodes = data.length ? data : NO_NODES;
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const tinted = useMemo(() => tints(nodes), [nodes]);
  const items: LoadItem[] = useMemo(() => (s?.items ?? []).map((i) => {
    const n = byId.get(i.id);
    const who = n?.assignees.map((a) => a.user_id) ?? [];
    return { id: i.id, parent_id: i.parent_id, title: i.title, kind: i.kind, start: i.start, end: i.end, duration_min: i.duration_min, people: who.length ? who : [NOBODY_KEY] };
  }), [s, byId]);
  // Colonnes : les personnes qui ont au moins une tâche, dans l'ordre alphabétique ; « sans personne » en dernier.
  const people = useMemo(() => {
    const ids = new Set<string>();
    for (const n of nodes) for (const a of n.assignees) ids.add(a.user_id);
    return [...ids].sort((a, b) => nameOf(a).localeCompare(nameOf(b)));
  }, [nodes, nameOf]);
  const periods = avail.data?.periods;
  const patterns = useMemo(() => new Map((avail.data?.people ?? []).map((p) => [p.id, p.pattern])), [avail.data]);
  const load = useMemo(() => {
    if (!range) return null;
    const capacityOf = periods ? (who: string, wk: boolean | Set<string>) =>
      personCapacity(range.from, range.to, opts.hoursPerDay, wk, patterns.get(who), periods.filter((p) => p.user_id === who)) : undefined;
    return computeLoad(items, people, { ...opts, from: range.from, to: range.to, capacityOf });
  }, [items, people, opts, range, periods, patterns]);
  const when = useMemo(() => new Map((s?.items ?? []).map((i) => [i.id, i])), [s]);
  // Export : les lignes de la charge (tâches de la chronologie, limitées à la période si demandé).
  const exportIds = useMemo(() => {
    const inPlan = new Set(items.map((i) => i.id));
    return treeOrder(nodes.filter((n) => inPlan.has(n.id)))
      .filter((r) => !opts.onlyPeriod || !load || load.cells.has(r.node.id)).map((r) => r.node.id);
  }, [items, nodes, opts.onlyPeriod, load]);
  useExportScope(s ? {
    view: "charge", ids: exportIds, filtered: opts.onlyPeriod || exportIds.length !== nodes.length,
    columns: ["n", "wbs", "title", "assignees", "teams", "start", "end", "duration", "status", "pct"],
  } : null);

  if (sched.isPending) return <div className="card workview"><p>{t("Chargement…")}</p></div>;
  if (sched.error || !s || !range || !load) return <div className="card workview"><p className="err">{sched.error?.message}</p></div>;

  const cols = [...people, ...(load.people.some((p) => p.id === NOBODY_KEY) ? [NOBODY_KEY] : [])];
  const who = (id: string) => (id === NOBODY_KEY ? t("Sans intervenant") : nameOf(id));
  const perById = new Map(load.people.map((p) => [p.id, p]));
  const fmt = (m: number) => (opts.unit === "h" ? fmtDuration(Math.round(m)) : fmtNumber(m / (opts.hoursPerDay * 60), { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

  // Lignes : l'arbre de la carte, limité aux tâches de la chronologie (et à la période si demandé).
  const inSched = new Set(items.map((i) => i.id));
  const tree = treeOrder(nodes.filter((n) => inSched.has(n.id)));
  const visible = hideCollapsed(tree.filter((r) => !opts.onlyPeriod || load.cells.has(r.node.id)), new Set(folded));
  const parents = new Set(nodes.map((n) => n.parent_id).filter(Boolean));
  const toggle = (id: string) => setFolded(folded.includes(id) ? folded.filter((x) => x !== id) : [...folded, id]);
  const set = (p: Partial<Settings>) => setOpts({ ...opts, ...p });
  const pickPreset = (p: LoadPreset) => { if (p === "libre") setCustom(range); setPreset(p); };
  const move = (dir: -1 | 1) => { setCustom(shiftRange(range, dir)); setPreset("libre"); };
  const capTxt = load.capacity > 0 ? fmt(load.capacity) : "0";
  const persons = load.people.filter((p) => p.id !== NOBODY_KEY);
  const fmtDay = (iso: string) => fmtDateTime(iso, { dateStyle: "short", timeStyle: "short" });
  // Absences de chacun qui tombent dans la période affichée (en-tête de colonne).
  const offIn = (who: string) => (periods ?? []).filter((p) => p.user_id === who);
  const offMinutes = (who: string) => absentMinutes(offIn(who), range.from.getTime(), range.to.getTime());
  const special = persons.some((p) => patterns.get(p.id) || offMinutes(p.id) > 0);

  return (
    <div className="card workview loadview">
      <div className="ld-bar" role="group" aria-label={t("Période et réglages de la charge")}>
        <label>{t("Période")}
          <select value={preset} onChange={(e) => pickPreset(e.target.value as LoadPreset)}>
            {PRESETS.filter((p) => p.id !== "fenetre" || s.window_start).map((p) => <option key={p.id} value={p.id}>{t(p.label)}</option>)}
          </select>
        </label>
        <span className="ld-range">
          <button type="button" className="btn ghost small" onClick={() => move(-1)} aria-label={t("Période précédente")} title={t("Période précédente")}>◀</button>
          <input type="datetime-local" value={toLocalInput(range.from.toISOString())} aria-label={t("Début de la période")}
            onChange={(e) => { const v = fromLocalInput(e.target.value); if (v && new Date(v) < range.to) { setCustom({ from: new Date(v), to: range.to }); setPreset("libre"); } }} />
          <span aria-hidden="true">→</span>
          <input type="datetime-local" value={toLocalInput(range.to.toISOString())} aria-label={t("Fin de la période")}
            onChange={(e) => { const v = fromLocalInput(e.target.value); if (v && new Date(v) > range.from) { setCustom({ from: range.from, to: new Date(v) }); setPreset("libre"); } }} />
          <button type="button" className="btn ghost small" onClick={() => move(1)} aria-label={t("Période suivante")} title={t("Période suivante")}>▶</button>
        </span>
        <div className="seg" role="group" aria-label={t("Unité")}>
          <button type="button" aria-pressed={opts.unit === "h"} onClick={() => set({ unit: "h" })} title={t("Afficher en heures")}>{t("Heures")}</button>
          <button type="button" aria-pressed={opts.unit === "j"} onClick={() => set({ unit: "j" })} title={t("Afficher en jours de travail")}>{t("Jours")}</button>
        </div>
        <label title={t("Heures de travail d'une personne sur une journée")}>{t("Heures par jour")}
          <input type="number" min={1} max={24} step={0.5} value={opts.hoursPerDay} className="ld-num"
            onChange={(e) => { const v = Number(e.target.value); if (v > 0 && v <= 24) set({ hoursPerDay: v }); }} />
        </label>
        <label title={t("Au-delà, la charge passe en orange")}>{t("Alerte à (%)")}
          <input type="number" min={10} max={100} step={5} value={opts.warn} className="ld-num"
            onChange={(e) => { const v = Number(e.target.value); if (v >= 10 && v <= 100) set({ warn: v }); }} />
        </label>
        <label title={t("Capacité d'une personne le samedi et le dimanche")}>{t("Week-end")}
          <select value={String(opts.weekends)} onChange={(e) => set({ weekends: e.target.value === "auto" ? "auto" : e.target.value === "true" })}>
            <option value="auto">{t("Compté s'il y a des tâches")}</option>
            <option value="true">{t("Toujours travaillé")}</option>
            <option value="false">{t("Jamais travaillé")}</option>
          </select>
        </label>
        <label className="fcheck"><input type="checkbox" checked={opts.onlyPeriod} onChange={(e) => set({ onlyPeriod: e.target.checked })} />{t("Seulement les tâches de la période")}</label>
        <ChecklistSwitch display={checklists} />
      </div>
      <p className="note small ld-cap">
        {t("Du {a} au {b} : chaque personne peut travailler {cap} sur cette période.", {
          a: fmtDateTime(range.from, { dateStyle: "short", timeStyle: "short" }), b: fmtDateTime(range.to, { dateStyle: "short", timeStyle: "short" }), cap: capTxt,
        })}
        {load.capacity === 0 && <> {t("La période tombe sur un week-end non travaillé : changez le réglage « Week-end » si l'équipe intervient.")}</>}
        {special && <> {t("Les temps partiels et les absences sont déduits personne par personne (ligne « Capacité »).")}</>}
      </p>

      <div className="ld-body">
        <div className="ld-scroll">
          <table className="tasklist ld">
            <thead>
              <tr>
                <th scope="col" className="c-title">{t("Tâche")}</th>
                {cols.map((p) => {
                  const off = p !== NOBODY_KEY && offMinutes(p) > 0;
                  return (
                    <th key={p} scope="col" className={`ld-p${off ? " off" : ""}`}
                      title={off ? t("{name} est absent(e) une partie de la période", { name: who(p) }) : who(p)}>
                      {p === NOBODY_KEY ? <em>{who(p)}</em> : who(p)}
                      {off && <span className="offdot" aria-label={t("Absence sur la période")} />}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {visible.length === 0 && <tr><td colSpan={cols.length + 1} className="note">{t("Aucune tâche prévue sur cette période.")}</td></tr>}
              {visible.map((r) => {
                const n = r.node, isParent = parents.has(n.id), closed = folded.includes(n.id);
                const row = load.cells.get(n.id);
                const tp = tintProps(tinted.get(n.id), "tinted-row");
                return (
                  <Fragment key={n.id}>
                  <tr {...reorder.rowProps(n.id)} onClick={() => onSelect(n.id)} style={tp.style}
                    className={`${isParent ? "parent" : ""}${selected === n.id ? " sel" : ""} s-${n.status} ${reorder.rowProps(n.id).className} ${tp.className}`}>
                    <th scope="row" className="c-title">
                      <span className="tv-title" style={{ ["--lvl" as string]: r.depth }}>
                        {reorder.canMove && <Grip />}
                        {isParent ? (
                          <button type="button" className="fold" aria-expanded={!closed} onClick={(e) => { e.stopPropagation(); toggle(n.id); }}
                            aria-label={closed ? t("Déplier « {title} »", { title: n.title }) : t("Replier « {title} »", { title: n.title })}>
                            <span className={`chev${closed ? "" : " down"}`}><Icon name="caret" size={12} /></span>
                          </button>
                        ) : <span className="fold" aria-hidden="true" />}
                        <TintDot tint={tinted.get(n.id)} />
                        <span className="tv-name">{n.title}</span>
                        <ChecklistChip node={n} display={checklists} />
                        <AcceptanceBadge acc={n.acceptance} compact />
                        <MoveButtons node={n} data={data} move={reorder} />
                      </span>
                    </th>
                    {cols.map((p) => {
                      const m = row?.get(p);
                      const clash = !isParent ? load.clashes.get(`${n.id}|${p}`) : undefined;
                      const it = when.get(n.id);
                      const off = !isParent && m && it && periods ? periodDuring(periods, p, it.start, it.end) : null;
                      const tips = [
                        clash ? t("{name} est prévu(e) au même moment sur : {list}", { name: who(p), list: clash.join(", ") }) : "",
                        off ? t("{name} : {kind} du {a} au {b}", { name: who(p), kind: t(AVAIL_LABEL[off.kind]), a: fmtDay(off.start_at), b: fmtDay(off.end_at) }) : "",
                      ].filter(Boolean);
                      return (
                        <td key={p} className={`num ld-c${m ? " on" : ""}${clash ? " clash" : ""}${off ? " off" : ""}`}
                          title={tips.length ? tips.join("\n") : undefined}>
                          {m ? fmt(m) : ""}
                          {clash && <span className="sr-only">{t("Conflit")}</span>}
                          {off && <span className="sr-only">{t("Absent(e)")}</span>}
                        </td>
                      );
                    })}
                  </tr>
                  <ChecklistRow node={n} span={cols.length + 1} depth={r.depth} canCheck={canStatus} display={checklists} />
                  </Fragment>
                );
              })}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row">{opts.unit === "h" ? t("Temps alloué") : t("Jours alloués")}</th>
                {cols.map((p) => <td key={p} className="num">{fmt(perById.get(p)?.minutes ?? 0)}</td>)}
              </tr>
              <tr>
                <th scope="row" title={t("Ce que chacun peut travailler sur la période, temps partiel et absences déduits")}>{t("Capacité")}</th>
                {cols.map((p) => <td key={p} className="num">{p === NOBODY_KEY ? "—" : fmt(perById.get(p)?.capacity ?? load.capacity)}</td>)}
              </tr>
              <tr>
                <th scope="row">{t("Tâches allouées")}</th>
                {cols.map((p) => <td key={p} className="num">{perById.get(p)?.tasks ?? 0}</td>)}
              </tr>
              <tr>
                <th scope="row">{t("Charge")}</th>
                {cols.map((p) => {
                  if (p === NOBODY_KEY) return <td key={p} className="num muted">—</td>;
                  const pct = perById.get(p)?.pct ?? null;
                  return <td key={p} className={`num ld-pct l-${loadLevel(pct, opts.warn)}`}>{pct === null ? "—" : `${fmtNumber(pct, { maximumFractionDigits: 1 })} %`}</td>;
                })}
              </tr>
            </tfoot>
          </table>
        </div>
        <Histogram people={persons.map((p) => ({ id: p.id, name: nameOf(p.id), pct: p.pct }))} warn={opts.warn} />
      </div>
    </div>
  );
}

/** « Camille Durand » devient « Camille D. » sous l'histogramme, pour que les noms tiennent. */
function shortName(full: string): string {
  const name = full.replace(/\s*\(.*?\)\s*/g, " ").trim() || full;
  const parts = name.split(/\s+/);
  if (name.length <= 11 || parts.length < 2) return name.length > 14 ? initials(name) : name;
  return `${parts[0]} ${parts[parts.length - 1][0]}.`;
}

/** Pourcentage de charge par personne, en barres, sur fond vert / orange / rouge. */
function Histogram({ people, warn }: { people: { id: string; name: string; pct: number | null }[]; warn: number }) {
  if (!people.length) return <aside className="ld-hist empty"><p className="note small">{t("Affectez des personnes aux tâches pour voir leur charge.")}</p></aside>;
  const top = Math.max(100, Math.ceil(Math.max(...people.map((p) => p.pct ?? 0)) / 20) * 20 + 10);
  const W = 300, H = 260, L = 36, B = 64, T = 10;
  const plotH = H - B - T, plotW = W - L - 8;
  const y = (v: number) => T + plotH - (Math.min(v, top) / top) * plotH;
  const bw = Math.min(34, (plotW / people.length) * 0.6);
  const step = plotW / people.length;
  const grid = Array.from({ length: Math.floor(top / 20) + 1 }, (_, i) => i * 20);
  return (
    <aside className="ld-hist" aria-label={t("Charge par intervenant")}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={people.map((p) => `${p.name} ${p.pct ?? "—"} %`).join(", ")}>
        <rect className="z-ok" x={L} width={plotW} y={y(warn)} height={y(0) - y(warn)} />
        <rect className="z-haut" x={L} width={plotW} y={y(100)} height={y(warn) - y(100)} />
        <rect className="z-trop" x={L} width={plotW} y={T} height={y(100) - T} />
        {grid.map((g) => (
          <g key={g}>
            <line className="hgrid" x1={L} x2={L + plotW} y1={y(g)} y2={y(g)} />
            <text className="hax" x={L - 4} y={y(g) + 3} textAnchor="end">{g}</text>
          </g>
        ))}
        {people.map((p, i) => {
          const v = p.pct ?? 0, cx = L + step * i + step / 2;
          return (
            <g key={p.id} className={`hbar l-${loadLevel(p.pct, warn)}`}>
              <title>{`${p.name} : ${p.pct === null ? "—" : `${fmtNumber(v, { maximumFractionDigits: 1 })} %`}`}</title>
              <rect x={cx - bw / 2} width={bw} y={y(v)} height={Math.max(0, y(0) - y(v))} rx={2} />
              <text className="hname" transform={`translate(${cx + 3},${y(0) + 8}) rotate(-50)`} textAnchor="end">
                {shortName(p.name)}
              </text>
            </g>
          );
        })}
        <text className="hax ttl" transform={`translate(10,${T + plotH / 2}) rotate(-90)`} textAnchor="middle">{t("% de charge")}</text>
      </svg>
    </aside>
  );
}
