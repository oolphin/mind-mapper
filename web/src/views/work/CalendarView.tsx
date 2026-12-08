// Vue Calendrier : chaque tâche à la date de son échéance (sinon de son début), au mois ou à la
// semaine. Glisser une tâche sur un autre jour déplace son échéance en gardant l'heure ; les
// tâches sans date attendent dans le bac à côté, d'où on les pose sur un jour.
import { type DragEvent, useMemo, useState } from "react";
import { type PlanNode } from "../../api";
import { Icon } from "../../components/Icon";
import { fmtDateTime, locale, t } from "../../i18n";
import { isLate } from "../../progress";
import {
  boardItems, byDay, calendarDate, dayKey, type Filter, fromKey, matches, monthDays, moveToDay, weekDays,
} from "../../workViews";
import { useStored } from "./shared";
import { useExportScope } from "../../components/ExportMenu";
import { AcceptanceBadge } from "../../components/Acceptance";
import { tintProps } from "../../components/ColorPicker";
import { tints } from "../../colors";

const TASK = "application/x-mind-mapper-day";
type Span = "mois" | "semaine";
const isSpan = (v: unknown): v is Span => v === "mois" || v === "semaine";
/** Au-delà, la case du mois résume « + n autres ». */
const PER_DAY = 4;

export function CalendarView({ projectId, data, filter, selected, onSelect, canEdit, onDate }: {
  projectId: string; data: PlanNode[]; filter: Filter; selected: string | null; onSelect: (id: string) => void;
  canEdit: boolean; onDate: (id: string, dueAt: string) => void;
}) {
  const [span, setSpan] = useStored<Span>("mm.calendrier.vue", "mois", isSpan);
  const [anchor, setAnchor] = useState<Date>(() => {
    // On ouvre sur le mois en cours s'il a des tâches à faire.
    // Sinon, sur la première date encore à faire.
    const now = new Date();
    const open = data.filter((n) => n.status !== "termine").map(calendarDate).filter((d): d is string => !!d).map((d) => new Date(d));
    const thisMonth = open.some((d) => d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth());
    const next = open.filter((d) => d >= now).sort((a, b) => a.getTime() - b.getTime())[0];
    return thisMonth || !next ? now : next;
  });
  const [over, setOver] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  void projectId;

  const shown = useMemo(() => data.filter((n) => matches(n, filter)), [data, filter]);
  const tinted = useMemo(() => tints(data), [data]);
  const days = useMemo(() => (span === "mois" ? monthDays(anchor.getFullYear(), anchor.getMonth()) : weekDays(anchor)), [span, anchor]);
  const map = useMemo(() => byDay(shown), [shown]);
  const undated = useMemo(() => boardItems(shown).filter((n) => !calendarDate(n) && n.status !== "termine"), [shown]);
  // Export : les tâches de la période affichée, jour par jour.
  useExportScope({
    view: "calendrier", filtered: true,
    ids: days.flatMap((d) => (map.get(dayKey(d)) ?? []).map((n) => n.id)),
    columns: ["wbs", "title", "phase", "status", "due", "start", "assignees", "priority", "pct"],
  });
  const today = dayKey(new Date());
  const byId = useMemo(() => new Map(data.map((n) => [n.id, n])), [data]);

  const step = (dir: number) => {
    const d = new Date(anchor);
    if (span === "mois") d.setMonth(d.getMonth() + dir, 1); else d.setDate(d.getDate() + 7 * dir);
    setAnchor(d);
  };
  const title = span === "mois"
    ? new Intl.DateTimeFormat(locale(), { month: "long", year: "numeric" }).format(anchor)
    : t("Semaine du {date}", { date: fmtDateTime(days[0], { day: "numeric", month: "long", year: "numeric" }) });
  const weekday = new Intl.DateTimeFormat(locale(), { weekday: "short" });

  const accept = (e: DragEvent, key: string) => {
    if (!canEdit || !e.dataTransfer.types.includes(TASK)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (over !== key) setOver(key);
  };
  function drop(e: DragEvent, key: string) {
    e.preventDefault();
    setOver(null);
    const n = byId.get(e.dataTransfer.getData(TASK));
    if (!n) return;
    const at = n.due_at ?? n.start_at;
    if (at && dayKey(new Date(at)) === key && n.due_at) return;
    onDate(n.id, moveToDay(at, key));
  }
  const chip = (n: PlanNode) => {
    const at = calendarDate(n);
    const tp = tintProps(tinted.get(n.id), "tinted-chip");
    const late = isLate(n);
    const mark = n.kind === "jalon" || n.is_key_point;
    return (
      <button key={n.id} type="button" draggable={canEdit} className={`calchip s-${n.status}${late ? " late" : ""}${mark ? " mark" : ""}${selected === n.id ? " sel" : ""}${n.due_at ? "" : " startonly"} ${tp.className}`} style={tp.style}
        onDragStart={(e) => { e.dataTransfer.setData(TASK, n.id); e.dataTransfer.effectAllowed = "move"; }}
        onClick={() => onSelect(n.id)}
        title={[n.title, at ? (n.due_at ? t("Échéance : {date}", { date: fmtDateTime(at, { dateStyle: "full", timeStyle: "short" }) })
          : t("Début : {date}", { date: fmtDateTime(at, { dateStyle: "full", timeStyle: "short" }) })) : "", late ? t("en retard") : ""].filter(Boolean).join(" · ")}>
        <i className={`dot s-${n.status}`} aria-hidden="true" />
        {mark && <span className="mk" aria-hidden="true">{n.kind === "jalon" ? "◆" : "★"}</span>}
        {at && <span className="hh">{fmtDateTime(at, { hour: "2-digit", minute: "2-digit" })}</span>}
        <span className="tt">{n.title}</span>
        <AcceptanceBadge acc={n.acceptance} iconOnly />
      </button>
    );
  };

  return (
    <div className="card workview calview">
      <div className="calhead">
        <div className="row tight">
          <button type="button" className="btn ghost small tb" onClick={() => step(-1)} aria-label={span === "mois" ? t("Mois précédent") : t("Semaine précédente")}>‹</button>
          <button type="button" className="btn ghost small" onClick={() => setAnchor(new Date())}>{t("Aujourd'hui")}</button>
          <button type="button" className="btn ghost small tb" onClick={() => step(1)} aria-label={span === "mois" ? t("Mois suivant") : t("Semaine suivante")}>›</button>
        </div>
        <h2 className="caltitle" aria-live="polite">{title}</h2>
        <div className="seg" role="group" aria-label={t("Période")}>
          <button type="button" aria-pressed={span === "mois"} onClick={() => setSpan("mois")}>{t("Mois")}</button>
          <button type="button" aria-pressed={span === "semaine"} onClick={() => setSpan("semaine")}>{t("Semaine")}</button>
        </div>
      </div>
      <div className="calbody">
        <div className={`calgrid ${span}`} role="grid" aria-label={title}>
          {days.slice(0, 7).map((d) => <div key={`h${d.getDay()}`} className="calwd" role="columnheader">{weekday.format(d)}</div>)}
          {days.map((d) => {
            const k = dayKey(d);
            const list = map.get(k) ?? [];
            const out = span === "mois" && d.getMonth() !== anchor.getMonth();
            const weekend = d.getDay() === 0 || d.getDay() === 6;
            const all = expanded === k || span === "semaine";
            return (
              <div key={k} role="gridcell" aria-label={fmtDateTime(fromKey(k), { dateStyle: "full" })}
                className={`calday${out ? " out" : ""}${weekend ? " we" : ""}${k === today ? " today" : ""}${over === k ? " over" : ""}`}
                onDragOver={(e) => accept(e, k)} onDragEnter={(e) => accept(e, k)}
                onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(null); }}
                onDrop={(e) => drop(e, k)}>
                <span className="dnum">{d.getDate()}</span>
                {(all ? list : list.slice(0, PER_DAY)).map(chip)}
                {!all && list.length > PER_DAY && (
                  <button type="button" className="link small more" onClick={() => setExpanded(k)}>{t("+ {n} autres", { n: list.length - PER_DAY })}</button>
                )}
                {expanded === k && span === "mois" && <button type="button" className="link small more" onClick={() => setExpanded(null)}>{t("Réduire")}</button>}
              </div>
            );
          })}
        </div>
        <aside className="caltray" aria-label={t("Tâches sans date")}
          onDragOver={(e) => e.preventDefault()}>
          <h3><Icon name="calendar" size={14} /> {t("Sans date ({n})", { n: undated.length })}</h3>
          <p className="note small">{canEdit ? t("Glissez une tâche sur un jour pour lui donner une échéance (17 h par défaut).") : t("Ces tâches n'ont ni échéance ni début.")}</p>
          <div className="traylist">{undated.map(chip)}</div>
        </aside>
      </div>
    </div>
  );
}
