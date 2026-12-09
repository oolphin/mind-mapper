// Temps passé sur une tâche : prévu / réel, saisies, ajout, modification et suppression.
//
// Le prévu vient de la chronologie (durée × personnes affectées). Une tâche maître additionne
// ses sous-tâches : on y voit le total, la saisie se fait sur les sous-tâches.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, ApiError, type Me, type PlanNode, type TimeEntry } from "../api";
import { fmtHours, isoDate, parseDuration } from "../duration";
import { fmtDateTime, t } from "../i18n";

const errText = (e: unknown) => (e instanceof ApiError && e.status === 403 ? t("Votre rôle ne permet pas cette action.") : (e as Error).message);

/** Barre prévu / réel : verte jusqu'au prévu, orange au-delà de 90 %, rouge au-delà de 100 %. */
export function SpentBar({ planned, spent, compact = false }: { planned: number; spent: number; compact?: boolean }) {
  const pct = planned > 0 ? Math.round((spent / planned) * 100) : null;
  const level = pct === null ? (spent > 0 ? "trop" : "libre") : pct > 100 ? "trop" : pct >= 90 ? "haut" : "ok";
  const label = pct === null ? t("{s} passé, rien de prévu", { s: fmtHours(spent) }) : t("{s} passé sur {p} prévu ({pct} %)", { s: fmtHours(spent), p: fmtHours(planned), pct });
  return (
    <span className={`spentbar l-${level}${compact ? " compact" : ""}`} title={label}>
      <span className="track"><span className="fill" style={{ width: `${Math.min(100, pct ?? (spent > 0 ? 100 : 0))}%` }} /></span>
      {!compact && <span className="txt">{label}</span>}
      {compact && <span className="sr-only">{label}</span>}
    </span>
  );
}

function EntryRow({ projectId, e, onError }: { projectId: string; e: TimeEntry; onError: (m: string) => void }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const done = () => { void qc.invalidateQueries({ queryKey: ["project-time", projectId] }); void qc.invalidateQueries({ queryKey: ["timesheet"] }); };
  const save = useMutation({
    mutationFn: (body: { minutes: number; day: string; note: string | null }) => api.editTime(projectId, e.id, body),
    onSuccess: () => { setEditing(false); done(); }, onError: (x) => onError(errText(x)),
  });
  const drop = useMutation({ mutationFn: () => api.deleteTime(projectId, e.id), onSuccess: done, onError: (x) => onError(errText(x)) });
  function submit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const f = new FormData(ev.currentTarget);
    const m = parseDuration(String(f.get("minutes") || ""));
    if (!m || Number.isNaN(m) || m > 1440) { onError(t("Durée illisible : écrivez 1h30, 90 ou 1:30 (24 h au plus).")); return; }
    save.mutate({ minutes: m, day: String(f.get("day")), note: String(f.get("note") || "").trim() || null });
  }
  if (editing) {
    return (
      <li>
        <form className="timeform inline" onSubmit={submit}>
          <input type="date" name="day" defaultValue={e.day} required aria-label={t("Jour")} />
          <input name="minutes" defaultValue={fmtHours(e.minutes)} required aria-label={t("Temps passé")} className="ld-num" />
          <input name="note" defaultValue={e.note ?? ""} maxLength={1000} placeholder={t("Commentaire")} aria-label={t("Commentaire")} />
          <button className="btn sm" disabled={save.isPending}>{t("Enregistrer")}</button>
          <button type="button" className="btn ghost sm" onClick={() => setEditing(false)}>{t("Annuler")}</button>
        </form>
      </li>
    );
  }
  return (
    <li>
      <span className="tday">{fmtDateTime(`${e.day}T12:00:00`, { day: "2-digit", month: "2-digit" })}</span>
      <span className="grow">{e.display_name}{e.note && <small className="note"> · {e.note}</small>}</span>
      <b>{fmtHours(e.minutes)}</b>
      {e.can_edit && (
        <span className="tacts">
          <button type="button" className="linkish" onClick={() => setEditing(true)}>{t("Modifier")}</button>
          <button type="button" className="linkish danger" disabled={drop.isPending}
            onClick={() => { if (confirm(t("Supprimer cette saisie ?"))) drop.mutate(); }}>{t("Supprimer")}</button>
        </span>
      )}
    </li>
  );
}

/** Bloc « Temps passé » du panneau d'une tâche. */
export function TimeSpent({ projectId, node, isParent, nameOf }: {
  projectId: string; node: PlanNode; isParent: boolean; nameOf: (id: string) => string;
}) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["project-time", projectId], queryFn: () => api.projectTime(projectId) });
  const me = useQuery<Me>({ queryKey: ["me"], queryFn: api.me, staleTime: 60_000 });
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(false);
  const log = useMutation({
    mutationFn: (body: { user_id: string | null; day: string; minutes: number; note: string | null }) => api.logTime(projectId, node.id, body),
    onSuccess: () => { setErr(""); setOpen(false); void qc.invalidateQueries({ queryKey: ["project-time", projectId] }); void qc.invalidateQueries({ queryKey: ["timesheet"] }); },
    onError: (e) => setErr(errText(e)),
  });
  if (node.kind === "jalon" || !q.data) return null;
  const sum = q.data.nodes.find((n) => n.node_id === node.id) ?? { planned_min: 0, spent_min: 0 };
  const entries = q.data.entries.filter((e) => e.node_id === node.id);
  const canLog = !isParent && (q.data.can_log || q.data.can_log_others);
  // Pour qui saisir : soi-même, et les intervenants affectés si l'on est chef de projet.
  const who = [...new Set([...(q.data.can_log && me.data ? [me.data.id] : []), ...(q.data.can_log_others ? node.assignees.map((a) => a.user_id) : [])])];
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const m = parseDuration(String(f.get("minutes") || ""));
    if (!m || Number.isNaN(m) || m > 1440) { setErr(t("Durée illisible : écrivez 1h30, 90 ou 1:30 (24 h au plus).")); return; }
    log.mutate({ user_id: String(f.get("user") || "") || null, day: String(f.get("day")), minutes: m, note: String(f.get("note") || "").trim() || null });
  }
  return (
    <div className="timespent">
      <div className="row between">
        <strong>{t("Temps passé")}</strong>
        <span className="note small">{t("Écart : {d}", { d: (sum.spent_min > sum.planned_min ? "+" : "") + fmtHours(sum.spent_min - sum.planned_min) })}</span>
      </div>
      <SpentBar planned={sum.planned_min} spent={sum.spent_min} />
      {isParent && <p className="note small">{t("Total des sous-tâches : le temps se saisit sur chacune d'elles.")}</p>}
      {entries.length > 0 && <ul className="wlist timelist">{entries.map((e) => <EntryRow key={e.id} projectId={projectId} e={e} onError={setErr} />)}</ul>}
      {canLog && who.length > 0 && (open ? (
        <form className="subform timeform" onSubmit={submit}>
          {who.length > 1 && (
            <label>{t("Pour")}
              <select name="user" defaultValue={who[0]}>
                {who.map((id) => <option key={id} value={id}>{id === me.data?.id ? t("Moi") : nameOf(id)}</option>)}
              </select>
            </label>
          )}
          {who.length === 1 && <input type="hidden" name="user" value={who[0]} />}
          <label>{t("Jour")}<input type="date" name="day" required defaultValue={isoDate(new Date())} /></label>
          <label>{t("Temps passé")}<input name="minutes" required placeholder={t("1h30, 90 ou 1:30")} autoFocus /></label>
          <label>{t("Commentaire")}<input name="note" maxLength={1000} /></label>
          <div className="row">
            <button className="btn sm" disabled={log.isPending}>{t("Ajouter")}</button>
            <button type="button" className="btn ghost sm" onClick={() => setOpen(false)}>{t("Annuler")}</button>
          </div>
        </form>
      ) : <button type="button" className="btn ghost sm" onClick={() => setOpen(true)}>{t("+ Saisir du temps")}</button>)}
      {err && <p className="err" role="alert">{err}</p>}
    </div>
  );
}
