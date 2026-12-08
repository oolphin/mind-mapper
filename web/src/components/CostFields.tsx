// Module Coûts : champs de saisie des montants et bloc « Coûts » du panneau d'une tâche.
// Absent tant que le module est coupé ou que la personne ne doit pas voir les montants.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, type CostNode, MODULES, type PlanNode, type ProjectCosts } from "../api";
import { formatMoney, minutesToHours, parseAmount, parseHours } from "../costs";
import { lang, t } from "../i18n";

/** Montant saisi à la main, enregistré à la sortie du champ. */
export function AmountInput({ value, label, disabled, onSave, hideLabel }: {
  value: number | null; label: string; disabled?: boolean; onSave: (v: number | null) => void; hideLabel?: boolean;
}) {
  const [bad, setBad] = useState(false);
  const input = (
    <input key={String(value)} className="amount" inputMode="decimal" disabled={disabled} aria-invalid={bad}
      aria-label={hideLabel ? label : undefined} defaultValue={value === null ? "" : String(value).replace(".", lang() === "fr" ? "," : ".")}
      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); } }}
      onBlur={(e) => {
        const v = parseAmount(e.target.value);
        if (v === undefined) { setBad(true); return; }
        setBad(false);
        if (v !== value) onSave(v);
      }} />
  );
  if (hideLabel) return input;
  return <label>{label}{input}{bad && <span className="err small">{t("Montant illisible.")}</span>}</label>;
}

/** Temps passé en heures (1,5 ; 2h30 ; 90 min), rangé en minutes. */
export function HoursInput({ value, label, disabled, onSave, hideLabel, placeholder }: {
  value: number | null; label: string; disabled?: boolean; onSave: (v: number | null) => void; hideLabel?: boolean; placeholder?: string;
}) {
  const [bad, setBad] = useState(false);
  const input = (
    <input key={String(value)} className="amount" inputMode="decimal" disabled={disabled} aria-invalid={bad} placeholder={placeholder}
      aria-label={hideLabel ? label : undefined} defaultValue={minutesToHours(value)} title={t("Exemples : 1,5 ; 2h30 ; 90 min")}
      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); } }}
      onBlur={(e) => {
        const v = parseHours(e.target.value);
        if (v === undefined || (v !== null && v > 60 * 24 * 60)) { setBad(true); return; }
        setBad(false);
        if (v !== value) onSave(v);
      }} />
  );
  if (hideLabel) return input;
  return <label>{label}{input}{bad && <span className="err small">{t("Durée illisible. Exemples : 1,5 ; 2h30.")}</span>}</label>;
}

/** Coûts d'un projet, partagés entre l'onglet Coûts et le panneau des tâches. 403 : rien n'est affiché. */
export function useProjectCosts(projectId: string, allowed = true) {
  return useQuery({
    queryKey: ["costs", projectId],
    queryFn: () => api.costs(projectId),
    enabled: MODULES.costs && allowed,
    retry: (n, e) => !(e instanceof ApiError && (e.status === 403 || e.status === 404)) && n < 2,
  });
}

export function useSaveNodeCosts(projectId: string, onError?: (e: Error) => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<Pick<CostNode, "cost_planned" | "cost_actual" | "spent_min">> }) =>
      api.setNodeCosts(projectId, id, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["costs", projectId] }),
    onError,
  });
}

/** Bloc « Coûts » du panneau d'une tâche. */
export function NodeCosts({ projectId, node, hasChildren, canEdit, onError }: {
  projectId: string; node: PlanNode; hasChildren: boolean; canEdit: boolean; onError?: (e: Error) => void;
}) {
  // Montants réservés aux chefs de projet, sauf si l'administrateur les a ouverts à tous les membres
  const q = useProjectCosts(projectId, canEdit || MODULES.costs_visible_to === "membres");
  const save = useSaveNodeCosts(projectId, onError);
  if (!MODULES.costs || !q.data) return null;
  const data: ProjectCosts = q.data;
  const c = data.nodes.find((n) => n.id === node.id);
  if (!c) return null;
  const cur = data.currency;
  const m = (v: number | null) => formatMoney(v, cur, lang());
  const ro = !data.can_edit;
  const over = c.actual_total > c.planned_total + 0.005;
  return (
    <fieldset className="nodeplan costs">
      <legend>{t("Coûts")}</legend>
      <div className="row wrap">
        <AmountInput label={t("Dépense prévue")} value={c.cost_planned} disabled={ro} onSave={(v) => save.mutate({ id: node.id, body: { cost_planned: v } })} />
        <AmountInput label={t("Dépense réelle")} value={c.cost_actual} disabled={ro} onSave={(v) => save.mutate({ id: node.id, body: { cost_actual: v } })} />
      </div>
      {!hasChildren && (
        <HoursInput label={t("Temps passé (heures)")} value={c.spent_min} disabled={ro}
          placeholder={c.hours_assumed ? t("{h} h (temps prévu)", { h: c.hours_planned }) : ""}
          onSave={(v) => save.mutate({ id: node.id, body: { spent_min: v } })} />
      )}
      {hasChildren && <p className="note">{t("La main-d'œuvre se compte sur les sous-tâches, avec leur durée prévue et leur temps passé.")}</p>}
      <p className="note">
        {t("Main-d'œuvre : {planned} prévus, {actual} réels.", { planned: m(c.labour_planned), actual: m(c.labour_actual) })}
        {c.missing_rate && <> {t("Une personne affectée n'a pas de taux horaire.")}</>}
      </p>
      <p className={over ? "warn" : "note"}>
        <strong>{t("Total avec les sous-tâches : {planned} prévus, {actual} réels", { planned: m(c.planned_total), actual: m(c.actual_total) })}</strong>
      </p>
    </fieldset>
  );
}
