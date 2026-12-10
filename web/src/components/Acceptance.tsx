// Recette d'une tâche, d'une phase ou de toute l'intervention : pastille pour les vues,
// et fiche complète (demande, décision, réserves, historique) pour le panneau et la vue Recette.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { type Acceptance, type AcceptanceBrief, type AcceptanceList, api, ApiError, type Me, type ReserveIn, type Status } from "../api";
import { ACCEPTANCE_LABEL, ACCEPTANCE_SHORT, canAsk, openReserves, STEP_LABEL } from "../acceptance";
import { fmtDateTime, t } from "../i18n";
import { Icon } from "./Icon";

/** Pastille d'état de la recette. Rien s'il n'y a pas de recette. */
export function AcceptanceBadge({ acc, compact = false, iconOnly = false }: {
  acc?: AcceptanceBrief | null; compact?: boolean; iconOnly?: boolean;
}) {
  if (!acc) return null;
  const open = openReserves(acc);
  const label = t(compact ? ACCEPTANCE_SHORT[acc.state] : ACCEPTANCE_LABEL[acc.state]);
  const full = t(ACCEPTANCE_LABEL[acc.state]) + (open ? ` · ${t("{n} réserve(s) à lever", { n: open })}` : "")
    + (acc.round > 1 ? ` · ${t("passage {n}", { n: acc.round })}` : "");
  return (
    <span className={`accbadge acc-${acc.state}${iconOnly ? " icon" : ""}`} title={full} role="img" aria-label={full}>
      <Icon name="seal" size={12} />
      {!iconOnly && <span>{label}</span>}
      {open > 0 && <b className="accopen">{open}</b>}
    </span>
  );
}

const SHORT = { dateStyle: "short", timeStyle: "short" } as const;
const when = (iso: string) => fmtDateTime(iso, SHORT);

const errorText = (e: Error) => (e instanceof ApiError && e.status === 403 ? t("Votre rôle ne permet pas cette action.") : e.message);

/** Liste des recettes de l'intervention (une seule requête pour le panneau et la vue Recette). */
export function useAcceptances(projectId: string) {
  return useQuery({ queryKey: ["acceptances", projectId], queryFn: () => api.acceptances(projectId), refetchInterval: 15_000 });
}

function useRefresh(projectId: string) {
  const qc = useQueryClient();
  return (a?: Acceptance) => {
    if (a) qc.setQueryData<AcceptanceList>(["acceptances", projectId], (old) => old && ({
      ...old, items: old.items.some((x) => x.id === a.id) ? old.items.map((x) => (x.id === a.id ? a : x)) : [...old.items, a],
    }));
    void qc.invalidateQueries({ queryKey: ["acceptances", projectId] });
    void qc.invalidateQueries({ queryKey: ["nodes", projectId] });
    void qc.invalidateQueries({ queryKey: ["my-tasks"] });
  };
}

/** Choix des valideurs : cases à cocher parmi les comptes qui ont un rôle sur l'intervention. */
function ValidatorPicker({ people, value, onChange }: {
  people: { id: string; name: string }[]; value: string[]; onChange: (v: string[]) => void;
}) {
  if (!people.length) return null;
  return (
    <fieldset className="accpick">
      <legend>{t("Valideurs")}</legend>
      <p className="note">{t("Personne de coché : les chefs de projet de l'intervention valident.")}</p>
      <div className="accpeople">
        {people.map((p) => (
          <label key={p.id} className="inline">
            <input type="checkbox" checked={value.includes(p.id)}
              onChange={(e) => onChange(e.target.checked ? [...value, p.id] : value.filter((x) => x !== p.id))} />
            {p.name}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Formulaire de demande de recette (première demande, ou nouveau passage après un refus). */
function RequestForm({ projectId, nodeId, people, again, onDone, onError }: {
  projectId: string; nodeId: string | null; people: { id: string; name: string }[]; again?: Acceptance;
  onDone: () => void; onError: (msg: string) => void;
}) {
  const refresh = useRefresh(projectId);
  const [validators, setValidators] = useState<string[]>(again ? again.validators.map((v) => v.id) : []);
  const ask = useMutation({
    mutationFn: (note: string) => api.requestAcceptance(projectId, { node_id: nodeId, note: note || null, validators }),
    onSuccess: (a) => { refresh(a); onDone(); }, onError: (e: Error) => onError(errorText(e)),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    ask.mutate(String(new FormData(e.currentTarget).get("note") || "").trim());
  }
  return (
    <form className="subform accform" onSubmit={submit}>
      <label>{again ? t("Ce qui a été corrigé depuis le refus") : t("Ce qu'il faut vérifier (facultatif)")}
        <textarea name="note" rows={3} maxLength={4000}
          placeholder={t("Tests passés, points à contrôler, où trouver les preuves…")} />
      </label>
      <ValidatorPicker people={people} value={validators} onChange={setValidators} />
      <div className="row">
        <button className="btn sm" disabled={ask.isPending}>{again ? t("Redemander la recette") : t("Demander la recette")}</button>
        <button type="button" className="btn ghost sm" onClick={onDone}>{t("Annuler")}</button>
      </div>
    </form>
  );
}

/** Décision du valideur : validé, validé avec réserves (et lesquelles), refusé (et pourquoi). */
function DecisionForm({ projectId, acc, onError }: { projectId: string; acc: Acceptance; onError: (msg: string) => void }) {
  const refresh = useRefresh(projectId);
  const [choice, setChoice] = useState<"valide" | "reserves" | "refuse">("valide");
  const [reserves, setReserves] = useState<ReserveIn[]>([{ label: "", severity: "mineure", due_at: null }]);
  const decide = useMutation({
    mutationFn: (comment: string) => api.decideAcceptance(projectId, acc.id, {
      decision: choice, comment: comment || null,
      reserves: choice === "reserves" ? reserves.filter((r) => r.label.trim()).map((r) => ({ ...r, label: r.label.trim() })) : [],
    }),
    onSuccess: (a) => refresh(a), onError: (e: Error) => onError(errorText(e)),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const comment = String(new FormData(e.currentTarget).get("comment") || "").trim();
    if (choice === "refuse" && !comment) { onError(t("Dites pourquoi la recette est refusée.")); return; }
    if (choice === "reserves" && !reserves.some((r) => r.label.trim()) && !acc.reserves_open) {
      onError(t("Ajoutez au moins une réserve à lever.")); return;
    }
    decide.mutate(comment);
  }
  const set = (i: number, r: Partial<ReserveIn>) => setReserves((all) => all.map((x, j) => (j === i ? { ...x, ...r } : x)));
  return (
    <form className="subform accform" onSubmit={submit}>
      <strong>{t("Votre décision")}</strong>
      <div className="seg accchoice" role="radiogroup" aria-label={t("Votre décision")}>
        {(["valide", "reserves", "refuse"] as const).map((c) => (
          <button type="button" key={c} role="radio" aria-checked={choice === c} className={`acc-${c}${choice === c ? " on" : ""}`}
            onClick={() => setChoice(c)}>
            {t(c === "valide" ? "Valider" : c === "reserves" ? "Valider avec réserves" : "Refuser")}
          </button>
        ))}
      </div>
      {choice === "reserves" && (
        <div className="accreserves-in">
          {reserves.map((r, i) => (
            <div className="row" key={i}>
              <input aria-label={t("Réserve {n}", { n: i + 1 })} placeholder={t("Point à corriger")} value={r.label} maxLength={300}
                onChange={(e) => set(i, { label: e.target.value })} />
              <select aria-label={t("Gravité")} value={r.severity} onChange={(e) => set(i, { severity: e.target.value as "mineure" | "majeure" })}>
                <option value="mineure">{t("Mineure")}</option>
                <option value="majeure">{t("Majeure")}</option>
              </select>
              <input type="date" aria-label={t("À lever avant")} title={t("À lever avant")}
                value={r.due_at ? r.due_at.slice(0, 10) : ""}
                onChange={(e) => set(i, { due_at: e.target.value ? new Date(e.target.value + "T12:00:00").toISOString() : null })} />
              {reserves.length > 1 && (
                <button type="button" className="linkish" onClick={() => setReserves((all) => all.filter((_, j) => j !== i))}>{t("Retirer")}</button>
              )}
            </div>
          ))}
          <button type="button" className="linkish" onClick={() => setReserves((all) => [...all, { label: "", severity: "mineure", due_at: null }])}>
            {t("+ Autre réserve")}
          </button>
        </div>
      )}
      <label>{choice === "refuse" ? t("Pourquoi la recette est refusée") : t("Commentaire (facultatif)")}
        <textarea name="comment" rows={2} maxLength={4000} required={choice === "refuse"} />
      </label>
      <button className="btn sm" disabled={decide.isPending}>{t("Enregistrer la décision")}</button>
    </form>
  );
}

/** Une réserve : on la lève (avec un mot), on la remet, on la retire si elle a été saisie par erreur. */
function ReserveRow({ projectId, acc, r, onError }: {
  projectId: string; acc: Acceptance; r: Acceptance["reserves"][number]; onError: (msg: string) => void;
}) {
  const refresh = useRefresh(projectId);
  const fail = (e: Error) => onError(errorText(e));
  const lift = useMutation({ mutationFn: (comment: string | null) => api.patchReserve(projectId, acc.id, r.id, { lifted: true, comment }), onSuccess: refresh, onError: fail });
  const unlift = useMutation({ mutationFn: () => api.patchReserve(projectId, acc.id, r.id, { lifted: false }), onSuccess: refresh, onError: fail });
  const drop = useMutation({ mutationFn: () => api.deleteReserve(projectId, acc.id, r.id), onSuccess: refresh, onError: fail });
  const done = !!r.lifted_at;
  return (
    <li className={`accres${done ? " lifted" : ""}${r.severity === "majeure" ? " major" : ""}`}>
      <span className="accmark" aria-hidden="true">{done ? "✔" : "○"}</span>
      <div>
        <span className="acclabel">{r.label}</span>
        <span className="note">
          {r.severity === "majeure" ? t("Majeure") : t("Mineure")}
          {r.due_at && ` · ${t("à lever avant le {date}", { date: fmtDateTime(r.due_at, { dateStyle: "short" }) })}`}
          {done && ` · ${t("levée par {who} le {date}", { who: r.lifted_by ?? "?", date: when(r.lifted_at!) })}`}
        </span>
        {r.lift_comment && <span className="note">{r.lift_comment}</span>}
      </div>
      {acc.can_decide && (
        <span className="accact">
          {!done && (
            <button className="linkish" disabled={lift.isPending}
              onClick={() => { const c = prompt(t("Comment la réserve a été levée (facultatif)")); if (c !== null) lift.mutate(c.trim() || null); }}>
              {t("Lever")}
            </button>
          )}
          {done && <button className="linkish" disabled={unlift.isPending} onClick={() => unlift.mutate()}>{t("Remettre")}</button>}
          {!done && (
            <button className="linkish" disabled={drop.isPending}
              onClick={() => { if (confirm(t("Retirer la réserve « {label} » ?", { label: r.label }))) drop.mutate(); }}>
              {t("Retirer")}
            </button>
          )}
        </span>
      )}
    </li>
  );
}

/**
 * Fiche de recette d'un élément (tâche, phase) ou de toute l'intervention (nodeId null).
 * S'il n'y a pas encore de recette, propose de la demander.
 */
export function AcceptanceCard({ projectId, nodeId, kind, status, title }: {
  projectId: string; nodeId: string | null; kind: "projet" | "phase" | "jalon" | "tache"; status?: Status | null;
  title?: string;
}) {
  const list = useAcceptances(projectId);
  const refresh = useRefresh(projectId);
  const [asking, setAsking] = useState(false);
  const [msg, setMsg] = useState("");
  const [showLog, setShowLog] = useState(false);
  const [newReserve, setNewReserve] = useState("");
  const fail = (e: Error) => setMsg(errorText(e));
  const acc = list.data?.items.find((a) => a.node_id === nodeId) ?? null;
  const cancel = useMutation({ mutationFn: (id: string) => api.cancelAcceptance(projectId, id), onSuccess: () => refresh(), onError: fail });
  const reopen = useMutation({ mutationFn: (comment: string | null) => api.reopenAcceptance(projectId, acc!.id, comment), onSuccess: refresh, onError: fail });
  const addRes = useMutation({ mutationFn: (label: string) => api.addReserve(projectId, acc!.id, { label }), onSuccess: (a) => { setNewReserve(""); refresh(a); }, onError: fail });
  const setVal = useMutation({ mutationFn: (ids: string[]) => api.setValidators(projectId, acc!.id, ids), onSuccess: refresh, onError: fail });
  const me = useQuery<Me>({ queryKey: ["me"], queryFn: api.me, staleTime: 60_000 });
  if (list.isPending) return null;
  const people = list.data?.people ?? [];
  // Le demandeur ne valide pas sa propre recette : il n'est pas proposé comme valideur.
  const requester = acc?.state === "a_recetter" ? acc.requested_by?.id : me.data?.id;
  const pickable = people.filter((p) => p.id !== requester);
  const canRequest = !!list.data?.can_request;
  const askable = canAsk(kind, status);

  return (
    <section className={`accard${acc ? ` acc-${acc.state}` : ""}`} aria-label={t("Recette")}>
      <header>
        <strong><Icon name="seal" size={15} /> {title ?? t("Recette")}</strong>
        {acc && <AcceptanceBadge acc={{ ...acc, reserves_total: acc.reserves.length }} />}
      </header>
      {msg && <p className="err small" role="alert">{msg} <button className="link" onClick={() => setMsg("")}>{t("OK")}</button></p>}

      {!acc && !asking && (
        <div>
          <p className="note">
            {kind === "projet" ? t("Aucune recette demandée pour toute l'intervention.")
              : askable ? t("Pas encore de recette. Demandez-la quand le travail est prêt à être vérifié.")
              : t("La recette se demande une fois la tâche terminée.")}
          </p>
          {canRequest && askable && (
            <button className="btn sm" onClick={() => setAsking(true)}>{t("Demander la recette")}</button>
          )}
        </div>
      )}
      {asking && (
        <RequestForm projectId={projectId} nodeId={nodeId} people={people.filter((p) => p.id !== me.data?.id)} again={acc?.state === "refuse" ? acc : undefined}
          onDone={() => setAsking(false)} onError={setMsg} />
      )}

      {acc && (
        <div className="accbody">
          <p className="note">
            {acc.requested_at && t("Demandée par {who} le {date}", { who: acc.requested_by?.name ?? "?", date: when(acc.requested_at) })}
            {acc.round > 1 && ` · ${t("passage {n}", { n: acc.round })}`}
          </p>
          {acc.request_note && <blockquote className="accnote">{acc.request_note}</blockquote>}
          <p className="note">
            <b>{t("Valideurs")} : </b>
            {acc.validators.length ? acc.validators.map((v) => v.name).join(", ")
              : acc.default_validators.length ? t("les chefs de projet ({names})", { names: acc.default_validators.map((v) => v.name).join(", ") })
              : t("les chefs de projet (aucun autre que le demandeur : un administrateur ou un valideur désigné doit trancher)")}
          </p>
          {acc.can_set_validators && pickable.length > 0 && (
            <details className="accmore">
              <summary>{t("Changer les valideurs")}</summary>
              <ValidatorPicker people={pickable} value={acc.validators.map((v) => v.id)} onChange={(ids) => setVal.mutate(ids)} />
            </details>
          )}
          {acc.decided_at && (
            <p className="note">
              {acc.signed_by_client
                ? t("Signée sur le portail client par {who} le {date}", { who: acc.signed_by_client, date: when(acc.decided_at) })
                : t("Tranchée par {who} le {date}", { who: acc.decided_by?.name ?? "?", date: when(acc.decided_at) })}
            </p>
          )}
          {acc.decision_comment && <blockquote className="accnote">{acc.decision_comment}</blockquote>}

          {acc.reserves.length > 0 && (
            <>
              <strong className="small">{t("Réserves ({open} à lever sur {total})", { open: acc.reserves_open, total: acc.reserves.length })}</strong>
              <ul className="accreserves">
                {acc.reserves.map((r) => <ReserveRow key={r.id} projectId={projectId} acc={acc} r={r} onError={setMsg} />)}
              </ul>
            </>
          )}
          {acc.can_decide && acc.state !== "refuse" && acc.state !== "a_recetter" && (
            <form className="row accadd" onSubmit={(e) => { e.preventDefault(); if (newReserve.trim()) addRes.mutate(newReserve.trim()); }}>
              <input value={newReserve} maxLength={300} placeholder={t("Nouvelle réserve…")} aria-label={t("Nouvelle réserve")}
                onChange={(e) => setNewReserve(e.target.value)} />
              <button className="btn ghost sm" disabled={!newReserve.trim() || addRes.isPending}>{t("Ajouter")}</button>
            </form>
          )}

          {acc.state === "a_recetter" && acc.can_decide && <DecisionForm projectId={projectId} acc={acc} onError={setMsg} />}
          {acc.state === "a_recetter" && !acc.can_decide && <p className="note">{t("En attente de la décision d'un valideur.")}</p>}

          <div className="row accbtns">
            {acc.can_rerequest && !asking && (
              <button className="btn sm" onClick={() => setAsking(true)}>{t("Redemander la recette")}</button>
            )}
            {acc.can_decide && (acc.state === "valide" || acc.state === "reserves") && (
              <button className="btn ghost sm" disabled={reopen.isPending}
                onClick={() => { const c = prompt(t("Pourquoi rouvrir la recette ? (facultatif)")); if (c !== null) reopen.mutate(c.trim() || null); }}>
                {t("Rouvrir")}
              </button>
            )}
            {acc.can_cancel && (
              <button className="btn ghost sm" disabled={cancel.isPending}
                onClick={() => { if (confirm(t("Retirer la demande de recette ?"))) cancel.mutate(acc.id); }}>
                {t("Retirer la demande")}
              </button>
            )}
            <button type="button" className="linkish" aria-expanded={showLog} onClick={() => setShowLog((v) => !v)}>
              {showLog ? t("Masquer l'historique") : t("Historique ({n})", { n: acc.history.length })}
            </button>
          </div>
          {showLog && (
            <ol className="acclog">
              {acc.history.slice().reverse().map((h, i) => (
                <li key={i}>
                  <span className="note">{when(h.at)}</span>{" "}
                  <b>{t(STEP_LABEL[h.action] ?? h.action)}</b>
                  {h.by && ` · ${h.by}`}
                  {h.round > 1 && ` · ${t("passage {n}", { n: h.round })}`}
                  {h.comment && <span className="note"> · {h.comment}</span>}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}
