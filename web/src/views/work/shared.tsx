// Outils communs aux vues Liste, Tableau, Calendrier et Diagramme : sélecteur de vue, filtres, petits éléments.
import { type ReactNode, useEffect, useState } from "react";
import { Icon, type IconName } from "../../components/Icon";
import { initials } from "../../components/ModeSwitch";
import { fmtDateTime, t } from "../../i18n";
import { isLate } from "../../progress";
import { type Filter, isFiltered, NOBODY_KEY, NO_FILTER, type WorkView } from "../../workViews";

const VIEWS: { id: WorkView | "chrono"; label: string; icon: IconName; tip: string }[] = [
  { id: "carte", label: "Carte", icon: "map", tip: "La mind map : phases, tâches et liens" },
  { id: "arbre", label: "Arbre", icon: "treegrid", tip: "Toutes les tâches en arborescence, avec colonnes (n°, priorité, %, prévu, passé, échéance…) et filtres" },
  { id: "liste", label: "Liste", icon: "list", tip: "Toutes les tâches en lignes, rangées par phase" },
  { id: "tableau", label: "Tableau", icon: "board", tip: "Une colonne par statut : glissez une carte pour la faire avancer" },
  { id: "calendrier", label: "Calendrier", icon: "calendar", tip: "Les échéances au mois ou à la semaine" },
  { id: "diagramme", label: "Diagramme", icon: "diagram", tip: "Les mêmes tâches en organigramme, logigramme, PERT, Ishikawa, couloirs… au choix" },
  { id: "charge", label: "Charge", icon: "load", tip: "Qui est occupé combien sur une période : matrice tâches × personnes et histogramme de charge" },
  { id: "recette", label: "Recette", icon: "seal", tip: "Le procès-verbal de recette : ce qui attend une validation, les réserves à lever, le PDF à signer" },
  { id: "chrono", label: "Chronologie", icon: "timeline", tip: "Le planning en barres, avec le chemin critique" },
];

/** Choix de la vue, en tête de la barre d'outils de l'intervention. */
export function ViewSwitch({ view, onView, onChrono }: { view: WorkView; onView: (v: WorkView) => void; onChrono?: () => void }) {
  return (
    <div className="seg viewswitch" role="group" aria-label={t("Vue")}>
      {VIEWS.filter((v) => v.id !== "chrono" || onChrono).map((v) => (
        <button key={v.id} type="button" className={view === v.id ? "on" : undefined} aria-pressed={view === v.id}
          title={t(v.tip)} aria-label={t(v.label)}
          onClick={() => (v.id === "chrono" ? onChrono?.() : onView(v.id))}>
          <Icon name={v.icon} /><span className="lbl">{t(v.label)}</span>
        </button>
      ))}
    </div>
  );
}

/** Filtres partagés par la liste, le tableau et le calendrier. */
export function FilterBar({ filter, onChange, people, meId }: {
  filter: Filter; onChange: (f: Filter) => void; people: { id: string; name: string }[]; meId?: string;
}) {
  // La saisie est appliquée après une courte pause, pour ne pas tout recalculer à chaque lettre.
  const [text, setText] = useState(filter.text);
  useEffect(() => setText(filter.text), [filter.text]);
  useEffect(() => {
    if (text === filter.text) return;
    const id = window.setTimeout(() => onChange({ ...filter, text }), 180);
    return () => window.clearTimeout(id);
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="filterbar" role="group" aria-label={t("Filtres")}>
      <input type="search" className="fsearch" value={text} placeholder={t("Filtrer…")} aria-label={t("Filtrer les tâches par leur nom")}
        onChange={(e) => setText(e.target.value)} />
      <select className="focussel" value={filter.person} aria-label={t("Intervenant")} title={t("Ne montrer que les tâches d'un intervenant")}
        onChange={(e) => onChange({ ...filter, person: e.target.value })}>
        <option value="">{t("Tout le monde")}</option>
        {meId && <option value={meId}>{t("Moi")}</option>}
        {people.filter((p) => p.id !== meId).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        <option value={NOBODY_KEY}>{t("Sans intervenant")}</option>
      </select>
      <label className="fcheck" title={t("Masquer les tâches terminées")}>
        <input type="checkbox" checked={filter.hideDone} onChange={(e) => onChange({ ...filter, hideDone: e.target.checked })} />
        <span>{t("Masquer terminées")}</span>
      </label>
      {isFiltered(filter) && (
        <button type="button" className="link small" onClick={() => onChange(NO_FILTER)}>{t("Tout afficher")}</button>
      )}
    </div>
  );
}

/** Personnes d'une tâche en pastilles d'initiales, le responsable en premier. */
export function Faces({ who, max = 3 }: { who: { id: string; name: string; lead: boolean }[]; max?: number }) {
  if (!who.length) return null;
  const shown = who.slice(0, max);
  return (
    <span className="faces" title={who.map((p) => (p.lead ? t("{name} (responsable)", { name: p.name }) : p.name)).join(", ")}>
      {shown.map((p) => <span key={p.id} className={`face${p.lead ? " lead" : ""}`} aria-hidden="true">{initials(p.name)}</span>)}
      {who.length > max && <span className="face more" aria-hidden="true">+{who.length - max}</span>}
      <span className="sr-only">{who.map((p) => p.name).join(", ")}</span>
    </span>
  );
}

/** Priorité d'une tâche, en mots simples (la valeur stockée reste must/should/could/wont). */
export const PRIORITY_LABEL: Record<"must" | "should" | "could" | "wont", string> = {
  must: "Indispensable", should: "Importante", could: "Souhaitable", wont: "Pas cette fois",
};
export function PriorityPill({ value }: { value: string | null | undefined }) {
  if (!value || !(value in PRIORITY_LABEL)) return null;
  return <span className={`prio p-${value}`}>{t(PRIORITY_LABEL[value as keyof typeof PRIORITY_LABEL])}</span>;
}

/** Échéance courte, en rouge si elle est dépassée. */
export function Due({ node, children }: { node: { status: string; due_at: string | null }; children?: ReactNode }) {
  if (!node.due_at) return children ? <>{children}</> : null;
  const late = isLate(node as Parameters<typeof isLate>[0]);
  return (
    <time className={`due${late ? " late" : ""}`} dateTime={node.due_at}
      title={late ? t("Échéance dépassée : {date}", { date: fmtDateTime(node.due_at, { dateStyle: "full", timeStyle: "short" }) })
        : t("Échéance : {date}", { date: fmtDateTime(node.due_at, { dateStyle: "full", timeStyle: "short" }) })}>
      {fmtDateTime(node.due_at, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
    </time>
  );
}

/** Choix gardé par ce navigateur (vue, couloirs, sections repliées…). */
export function useStored<T>(key: string, fallback: T, check: (v: unknown) => v is T): [T, (v: T) => void] {
  const read = () => {
    try { const raw = localStorage.getItem(key); const v: unknown = raw === null ? null : JSON.parse(raw); return check(v) ? v : fallback; }
    catch { return fallback; }
  };
  const [value, setValue] = useState<T>(read);
  useEffect(() => { setValue(read()); }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = (v: T) => {
    setValue(v);
    try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* stockage refusé : le choix vaut pour la visite */ }
  };
  return [value, save];
}
