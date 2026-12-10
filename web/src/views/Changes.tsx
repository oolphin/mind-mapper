// Onglet Changements : demandes de changement (RFC) de l'intervention, ce qu'on a à approuver
// (comité des changements), le calendrier des changements avec les fenêtres de maintenance et
// les périodes de gel, et les règles du circuit pour l'administrateur.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useMemo, useState } from "react";
import {
  api, ApiError, type Change, type ChangeFields, type ChangeOverview, type ChangePolicy, type ChangeWindow, type ChangeWindowIn,
  type Person, type Project,
} from "../api";
import {
  CATEGORY_LABEL, CATEGORY_TIP, type ChangeCategory, type ChangeOutcome, dayKey, fromLocalInput, ISSUE_LABEL, monthGrid,
  OUTCOME_LABEL, RISK_LABEL, riskLevel, slotFreezeLabel, spreadByDay, STATE_LABEL, STEP_LABEL, tally, toLocalInput, type WindowKind,
} from "../changes";
import { Icon } from "../components/Icon";
import { fmtDate, fmtDateTime, locale, t } from "../i18n";

type Pane = "intervention" | "approuver" | "calendrier" | "fenetres" | "regles";
const SHORT = { dateStyle: "short", timeStyle: "short" } as const;
const CATEGORIES: ChangeCategory[] = ["normal", "standard", "urgent"];
const OUTCOMES: ChangeOutcome[] = ["succes", "partiel", "echec", "retour_arriere"];

const why = (e: Error) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message);
const when = (iso: string | null) => (iso ? fmtDateTime(iso, SHORT) : "—");

function useRefresh(projectId?: string) {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["changes"] });
    void qc.invalidateQueries({ queryKey: ["change-overview"] });
    void qc.invalidateQueries({ queryKey: ["change-calendar"] });
    if (projectId) void qc.invalidateQueries({ queryKey: ["live", projectId] });
  };
}

export function StateBadge({ state }: { state: Change["state"] }) {
  return <span className={`chstate ch-${state}`}>{t(STATE_LABEL[state])}</span>;
}

function RiskBadge({ c }: { c: Pick<Change, "risk_probability" | "risk_impact"> }) {
  const level = riskLevel(c.risk_probability, c.risk_impact);
  return (
    <span className={`chrisk risk-${level}`} title={t("Probabilité {p} × impact {i}", { p: c.risk_probability, i: c.risk_impact })}>
      {t("Risque {level}", { level: t(RISK_LABEL[level]).toLowerCase() })}
    </span>
  );
}

function Issues({ c }: { c: Change }) {
  if (!c.issues.length) return null;
  return (
    <ul className="chissues">
      {c.issues.map((i, k) => (
        <li key={k} className={i.blocking ? "block" : "warn"}>
          {t(ISSUE_LABEL[i.code] ?? i.code, {
            detail: i.code === "chevauchement" ? (i.detail ? ` (${i.detail})` : "") : i.detail,
          })}
        </li>
      ))}
    </ul>
  );
}

// --- Fiche d'une demande ---------------------------------------------------------------------------

const TEXTS: { key: keyof ChangeFields & string; label: string; hint: string }[] = [
  { key: "description", label: "Description", hint: "Ce qui va être fait, sur quoi, dans quel ordre." },
  { key: "reason", label: "Justification", hint: "Pourquoi ce changement, et ce qui arrive si on ne le fait pas." },
  { key: "impact", label: "Analyse d'impact", hint: "Ce qui peut être perturbé pendant et après le changement." },
  { key: "services", label: "Services et équipements touchés", hint: "Applications, sites, utilisateurs, équipements." },
  { key: "rollback", label: "Retour arrière", hint: "Comment revenir à l'état d'avant, et en combien de temps." },
  { key: "tests", label: "Tests et contrôles", hint: "Ce qu'on vérifie pour dire que le changement a réussi." },
  { key: "communication", label: "Communication", hint: "Qui prévenir, quand et comment." },
];

function ChangeForm({ c, people, onSaved }: { c: Change; people: Person[] | { id: string; name: string }[]; onSaved: (c: Change) => void }) {
  const [draft, setDraft] = useState<ChangeFields>({});
  const [message, setMessage] = useState("");
  const value = <K extends keyof ChangeFields>(k: K) => (k in draft ? draft[k] : (c as unknown as ChangeFields)[k]);
  const set = (patch: ChangeFields) => setDraft((d) => ({ ...d, ...patch }));
  const approvers = (draft.approvers ?? c.approvers.map((a) => a.id));
  const save = useMutation({
    mutationFn: () => api.patchChange(c.id, c.version, draft),
    onSuccess: (x) => { setDraft({}); setMessage(t("Enregistré.")); onSaved(x); },
    onError: (e: Error) => setMessage(why(e)),
  });
  const dirty = Object.keys(draft).length > 0;
  // Le demandeur n'apparaît pas : il ne valide pas sa propre demande.
  const list = people
    .map((p) => ({ id: p.id, name: "name" in p ? p.name : p.display_name }))
    .filter((p) => p.id !== c.requested_by?.id);
  return (
    <div className="stackv chform">
      <div className="row wrap">
        <label className="grow">{t("Titre")}
          <input value={String(value("title") ?? "")} maxLength={200} onChange={(e) => set({ title: e.target.value })} />
        </label>
        <label>{t("Catégorie")}
          <select value={String(value("category"))} onChange={(e) => set({ category: e.target.value as ChangeCategory })}>
            {CATEGORIES.map((k) => <option key={k} value={k} title={t(CATEGORY_TIP[k])}>{t(CATEGORY_LABEL[k])}</option>)}
          </select>
        </label>
      </div>
      <div className="row wrap">
        <label>{t("Début prévu")}
          <input type="datetime-local" value={toLocalInput(value("planned_start") as string | null)}
            onChange={(e) => set({ planned_start: fromLocalInput(e.target.value) })} />
        </label>
        <label>{t("Fin prévue")}
          <input type="datetime-local" value={toLocalInput(value("planned_end") as string | null)}
            onChange={(e) => set({ planned_end: fromLocalInput(e.target.value) })} />
        </label>
        <label>{t("Coupure de service (min)")}
          <input type="number" min={0} max={43200} value={value("downtime_min") ?? ""}
            onChange={(e) => set({ downtime_min: e.target.value === "" ? null : Number(e.target.value) })} />
        </label>
        <label>{t("Passage en comité")}
          <input type="datetime-local" value={toLocalInput(value("cab_at") as string | null)}
            onChange={(e) => set({ cab_at: fromLocalInput(e.target.value) })} />
        </label>
      </div>
      <fieldset className="row wrap chriskin">
        <legend>{t("Analyse de risque")}</legend>
        <label>{t("Probabilité (1 à 5)")}
          <input type="number" min={1} max={5} value={Number(value("risk_probability"))}
            onChange={(e) => set({ risk_probability: Math.min(5, Math.max(1, Number(e.target.value) || 1)) })} />
        </label>
        <label>{t("Impact (1 à 5)")}
          <input type="number" min={1} max={5} value={Number(value("risk_impact"))}
            onChange={(e) => set({ risk_impact: Math.min(5, Math.max(1, Number(e.target.value) || 1)) })} />
        </label>
        <RiskBadge c={{ risk_probability: Number(value("risk_probability")), risk_impact: Number(value("risk_impact")) }} />
      </fieldset>
      {TEXTS.map((f) => (
        <label key={f.key}>{t(f.label)}
          <textarea rows={f.key === "description" || f.key === "rollback" ? 4 : 2} maxLength={8000} placeholder={t(f.hint)}
            value={String(value(f.key) ?? "")} onChange={(e) => set({ [f.key]: e.target.value } as ChangeFields)} />
        </label>
      ))}
      {list.length > 0 && (
        <fieldset className="accpick">
          <legend>{t("Approbateurs")}</legend>
          <p className="note">{t("Personne de coché : le comité des changements de la Personnalisation, sinon les chefs de projet. Les approbateurs cochés doivent tous donner un avis favorable.")}</p>
          {!c.can_designate && <p className="note">{t("Seul un chef de projet choisit les approbateurs.")}</p>}
          <div className="accpeople">
            {list.map((p) => (
              <label key={p.id} className="inline">
                <input type="checkbox" checked={approvers.includes(p.id)} disabled={!c.can_designate}
                  onChange={(e) => set({ approvers: e.target.checked ? [...approvers, p.id] : approvers.filter((x) => x !== p.id) })} />
                {p.name}
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <div className="row">
        <button className="btn sm" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{t("Enregistrer le brouillon")}</button>
        {dirty && <button className="btn ghost sm" onClick={() => setDraft({})}>{t("Annuler les modifications")}</button>}
        {message && <span className="note" role="status">{message}</span>}
      </div>
    </div>
  );
}

function ReadOnlyTexts({ c }: { c: Change }) {
  const filled = TEXTS.filter((f) => (c as unknown as Record<string, string | null>)[f.key]);
  return (
    <dl className="chtexts">
      {filled.map((f) => (
        <div key={f.key}>
          <dt>{t(f.label)}</dt>
          <dd>{(c as unknown as Record<string, string>)[f.key]}</dd>
        </div>
      ))}
      {!filled.length && <p className="note">{t("Pas encore de description.")}</p>}
    </dl>
  );
}

export function ChangeCard({ c, people, onChanged, onRemoved, showProject = false }: {
  c: Change; people: { id: string; name: string }[]; onChanged: (c: Change) => void; onRemoved?: () => void; showProject?: boolean;
}) {
  const [message, setMessage] = useState("");
  const [finishing, setFinishing] = useState(false);
  const refresh = useRefresh(c.project_id);
  const done = (x: Change) => { setMessage(""); onChanged(x); refresh(); };
  const step = useMutation({
    mutationFn: (a: { step: "submit" | "revise" | "cancel" | "start"; comment?: string }) => api.changeStep(c.id, a.step, a.comment),
    onSuccess: done, onError: (e: Error) => setMessage(why(e)),
  });
  const decide = useMutation({
    mutationFn: (a: { decision: "approuve" | "refuse"; comment: string }) => api.decideChange(c.id, a.decision, a.comment),
    onSuccess: done, onError: (e: Error) => setMessage(why(e)),
  });
  const finish = useMutation({
    mutationFn: (a: { outcome: ChangeOutcome; review: string }) => api.finishChange(c.id, a.outcome, a.review),
    onSuccess: (x) => { setFinishing(false); done(x); }, onError: (e: Error) => setMessage(why(e)),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteChange(c.id),
    onSuccess: () => { refresh(); onRemoved?.(); }, onError: (e: Error) => setMessage(why(e)),
  });
  function submitDecision(e: FormEvent<HTMLFormElement>, decision: "approuve" | "refuse") {
    e.preventDefault();
    const comment = String(new FormData(e.currentTarget).get("comment") || "").trim();
    if (decision === "refuse" && !comment) { setMessage(t("Dites pourquoi le changement est refusé.")); return; }
    decide.mutate({ decision, comment });
  }
  function submitFinish(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const outcome = String(f.get("outcome")) as ChangeOutcome;
    const review = String(f.get("review") || "").trim();
    if (outcome !== "succes" && !review) { setMessage(t("Racontez ce qui s'est passé dans le bilan.")); return; }
    finish.mutate({ outcome, review });
  }
  const ask = (label: string) => window.prompt(label) ?? null;
  const count = tally(c.approvals, c.needed);
  const source = c.board_source === "designes" ? t("approbateurs désignés") : c.board_source === "cab" ? t("comité des changements") : t("chefs de projet");
  return (
    <article className="card stackv chcard">
      <header className="row between wrap">
        <div className="grow">
          <p className="kicker">{c.ref}{showProject && <> · {c.project_code}</>} · {t(CATEGORY_LABEL[c.category])}{c.round > 1 && <> · {t("passage {n}", { n: c.round })}</>}</p>
          <h3>{c.title}</h3>
          <p className="note small">
            {when(c.planned_start)} → {when(c.planned_end)}
            {c.requested_by && <> · {t("demandé par {who}", { who: c.requested_by.name })}</>}
          </p>
        </div>
        <div className="row wrap"><RiskBadge c={c} /><StateBadge state={c.state} /></div>
      </header>
      <Issues c={c} />
      {message && <p className="err" role="alert">{message}</p>}

      {c.can_edit ? <ChangeForm c={c} people={people} onSaved={done} /> : <ReadOnlyTexts c={c} />}

      <div className="chboard">
        <strong>{t("Avis ({count} favorable(s) requis)", { count: c.needed })}</strong>
        <span className="note small"> · {source} : {c.board.map((p) => p.name).join(", ") || t("personne pour l'instant")}</span>
        {c.state === "soumis" && <span className="note small"> · {t("{label} reçu(s)", { label: count.label })}</span>}
        {c.approvals.length > 0 && (
          <ul className="flat">
            {c.approvals.map((a, i) => (
              <li key={i} className={a.decision === "approuve" ? "ok" : "err"}>
                {a.decision === "approuve" ? "✔" : "✖"} {a.by?.name ?? "—"} · {when(a.at)}{a.comment && <> : {a.comment}</>}
              </li>
            ))}
          </ul>
        )}
      </div>

      {c.can_decide && (
        <form className="subform stackv" onSubmit={(e) => submitDecision(e, ((e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement)?.value === "refuse" ? "refuse" : "approuve")}>
          <strong>{t("Votre avis")}</strong>
          <textarea name="comment" rows={2} maxLength={4000} placeholder={t("Commentaire (obligatoire pour un refus)")} />
          <div className="row">
            <button className="btn sm" name="decision" value="approuve" disabled={decide.isPending}>{t("Avis favorable")}</button>
            <button className="btn ghost sm danger-ghost" name="decision" value="refuse" disabled={decide.isPending}>{t("Refuser")}</button>
          </div>
        </form>
      )}

      {(c.state === "en_cours" || c.state === "termine") && c.acceptance !== undefined && (
        <p className="note">{c.acceptance
          ? t("Recette de l'intervention : {state}", { state: t(c.acceptance === "valide" ? "validée" : c.acceptance === "reserves" ? "validée avec réserves" : c.acceptance === "refuse" ? "refusée" : "à recetter") })
          : t("La recette de l'intervention n'a pas encore été demandée.")}</p>
      )}
      {c.state === "termine" && c.outcome && (
        <p><strong>{t(OUTCOME_LABEL[c.outcome])}</strong>{c.review && <> · {c.review}</>}</p>
      )}

      {finishing && (
        <form className="subform stackv" onSubmit={submitFinish}>
          <label>{t("Résultat")}
            <select name="outcome" defaultValue={c.acceptance === "valide" ? "succes" : "succes"}>
              {OUTCOMES.map((o) => <option key={o} value={o}>{t(OUTCOME_LABEL[o])}</option>)}
            </select>
          </label>
          <label>{t("Bilan")}
            <textarea name="review" rows={3} maxLength={8000} placeholder={t("Ce qui s'est passé, les écarts, ce qu'on retient pour la prochaine fois.")} />
          </label>
          <div className="row">
            <button className="btn sm" disabled={finish.isPending}>{t("Terminer le changement")}</button>
            <button type="button" className="btn ghost sm" onClick={() => setFinishing(false)}>{t("Annuler")}</button>
          </div>
        </form>
      )}

      <div className="row wrap">
        {c.can_submit && <button className="btn sm" disabled={step.isPending} onClick={() => step.mutate({ step: "submit" })}>
          {c.category === "standard" ? t("Soumettre (pré-approuvé)") : t("Soumettre au CAB")}
        </button>}
        {c.can_start && <button className="btn sm" disabled={step.isPending} onClick={() => step.mutate({ step: "start" })}>{t("Commencer le changement")}</button>}
        {c.can_finish && !finishing && <button className="btn sm" onClick={() => setFinishing(true)}>{t("Terminer…")}</button>}
        {c.can_revise && <button className="btn ghost sm" disabled={step.isPending} onClick={() => {
          const comment = ask(t("Pourquoi repasser la demande en brouillon ? Les avis déjà donnés tomberont."));
          if (comment !== null) step.mutate({ step: "revise", comment });
        }}>{t("Revoir la demande")}</button>}
        {c.can_cancel && <button className="btn ghost sm" disabled={step.isPending} onClick={() => {
          const comment = ask(t("Pourquoi annuler ce changement ?"));
          if (comment !== null) step.mutate({ step: "cancel", comment });
        }}>{t("Annuler le changement")}</button>}
        <span className="grow" />
        {c.can_delete && <button className="btn ghost sm danger-ghost" disabled={remove.isPending}
          onClick={() => { if (window.confirm(t("Supprimer {ref} ?", { ref: c.ref }))) remove.mutate(); }}>{t("Supprimer")}</button>}
      </div>

      {c.history.length > 0 && (
        <details>
          <summary>{t("Historique ({n})", { n: c.history.length })}</summary>
          <ul className="flat small">
            {c.history.map((h, i) => (
              <li key={i}>{when(h.at)} · {t(STEP_LABEL[h.action] ?? h.action)}{h.by && <> · {h.by}</>}{h.comment && <> : {h.comment}</>}</li>
            ))}
          </ul>
        </details>
      )}
    </article>
  );
}

function ChangeRow({ c, open, onOpen, showProject }: { c: Change; open: boolean; onOpen: () => void; showProject?: boolean }) {
  return (
    <li>
      <button className={`chrow${open ? " on" : ""}`} onClick={onOpen} aria-expanded={open}>
        <span className="chref">{c.ref}</span>
        <span className="grow">
          <strong>{c.title}</strong>
          <span className="note small"> {showProject && <>{c.project_code} · </>}{when(c.planned_start)}</span>
        </span>
        {c.can_decide && <span className="acctodo">{t("à vous de donner votre avis")}</span>}
        {c.issues.some((i) => i.blocking) && <span className="chwarn" title={t("Le créneau pose problème")}>!</span>}
        <StateBadge state={c.state} />
      </button>
    </li>
  );
}

// --- Panneaux --------------------------------------------------------------------------------------

function ProjectChanges({ project }: { project: Project }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["changes", project.id], queryFn: () => api.changes(project.id), refetchInterval: 30_000 });
  const [open, setOpen] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const refresh = useRefresh(project.id);
  const create = useMutation({
    mutationFn: (b: { title: string; category: ChangeCategory; prefill: boolean }) => api.createChange(project.id, b),
    onSuccess: (c) => { setOpen(c.id); setMessage(""); refresh(); },
    onError: (e: Error) => setMessage(why(e)),
  });
  if (q.isPending) return <p>{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{why(q.error)}</p>;
  const items = q.data.items;
  const current = items.find((c) => c.id === open);
  const replace = (x: Change) => qc.setQueryData(["changes", project.id], { ...q.data, items: items.map((c) => (c.id === x.id ? x : c)) });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const title = String(f.get("title") || "").trim();
    if (!title) return;
    create.mutate({ title, category: String(f.get("category")) as ChangeCategory, prefill: f.get("prefill") === "on" });
    e.currentTarget.reset();
  }
  return (
    <div className="stackv">
      {items.length === 0 && <p className="note">{t("Aucune demande de changement pour cette intervention.")}</p>}
      {items.length > 0 && <ul className="chlist">{items.map((c) => <ChangeRow key={c.id} c={c} open={open === c.id} onOpen={() => setOpen(open === c.id ? null : c.id)} />)}</ul>}
      {current && <ChangeCard c={current} people={q.data.people} onChanged={replace} onRemoved={() => setOpen(null)} />}
      {q.data.can_create && (
        <form className="card stackv" onSubmit={submit}>
          <strong>{t("Nouvelle demande de changement")}</strong>
          <div className="row wrap">
            <input name="title" className="grow" maxLength={200} required aria-label={t("Titre de la demande")}
              placeholder={t("Bascule du cœur de réseau, mise à jour des firewalls…")} />
            <select name="category" defaultValue="normal" aria-label={t("Catégorie")}>
              {CATEGORIES.map((k) => <option key={k} value={k}>{t(CATEGORY_LABEL[k])}</option>)}
            </select>
            <label className="inline"><input type="checkbox" name="prefill" defaultChecked /> {t("Préremplir depuis l'intervention")}</label>
            <button className="btn sm" disabled={create.isPending}><Icon name="plus" /> {t("Créer")}</button>
          </div>
          <p className="note small">{t("Le préremplissage reprend la fenêtre d'intervention, les plans d'adressage, les plans de retour arrière des tâches et les check-lists.")}</p>
          {message && <p className="err">{message}</p>}
        </form>
      )}
    </div>
  );
}

function ToApprove({ data }: { data: ChangeOverview }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const pending = data.items.filter((c) => c.can_decide);
  const others = data.items.filter((c) => !c.can_decide && (c.state === "soumis" || c.state === "approuve" || c.state === "en_cours"));
  const current = data.items.find((c) => c.id === open);
  const replace = (x: Change) => qc.setQueryData<ChangeOverview>(["change-overview"], (old) => old && { ...old, items: old.items.map((c) => (c.id === x.id ? x : c)) });
  return (
    <div className="stackv">
      <h3>{t("À approuver ({n})", { n: pending.length })}</h3>
      {pending.length === 0 && <p className="note">{t("Rien n'attend votre avis.")}</p>}
      {pending.length > 0 && <ul className="chlist">{pending.map((c) => <ChangeRow key={c.id} c={c} showProject open={open === c.id} onOpen={() => setOpen(open === c.id ? null : c.id)} />)}</ul>}
      {others.length > 0 && (
        <>
          <h3>{t("En circuit dans vos interventions")}</h3>
          <ul className="chlist">{others.map((c) => <ChangeRow key={c.id} c={c} showProject open={open === c.id} onOpen={() => setOpen(open === c.id ? null : c.id)} />)}</ul>
        </>
      )}
      {current && <ChangeCard c={current} people={[]} onChanged={replace} showProject />}
    </div>
  );
}

function CalendarPane({ project }: { project: Project | null }) {
  const [month, setMonth] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [scope, setScope] = useState<"tout" | "projet">(project ? "projet" : "tout");
  const weeks = useMemo(() => monthGrid(month.getFullYear(), month.getMonth()), [month]);
  const start = weeks[0][0], end = new Date(weeks[weeks.length - 1][6].getTime() + 86_400_000);
  const pid = scope === "projet" ? project?.id : undefined;
  const q = useQuery({ queryKey: ["change-calendar", start.toISOString(), pid], queryFn: () => api.changeCalendar(start, end, pid) });
  const slots = useMemo(() => spreadByDay((q.data?.slots ?? []).map((s) => ({ ...s, start: s.starts_at, end: s.ends_at }))), [q.data]);
  const changes = useMemo(() => spreadByDay((q.data?.changes ?? []).filter((c) => c.planned_start && c.planned_end)
    .map((c) => ({ c, start: c.planned_start!, end: c.planned_end! }))), [q.data]);
  const days = [0, 1, 2, 3, 4, 5, 6].map((i) => new Date(2027, 2, 1 + i).toLocaleDateString(locale(), { weekday: "short" }));
  const move = (n: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + n, 1));
  return (
    <div className="stackv">
      <div className="row between wrap">
        <div className="row">
          <button className="btn ghost sm" onClick={() => move(-1)} aria-label={t("Mois précédent")}>‹</button>
          <strong className="chmonth">{month.toLocaleDateString(locale(), { month: "long", year: "numeric" })}</strong>
          <button className="btn ghost sm" onClick={() => move(1)} aria-label={t("Mois suivant")}>›</button>
        </div>
        {project && (
          <div className="seg" role="group" aria-label={t("Interventions affichées")}>
            <button aria-pressed={scope === "projet"} onClick={() => setScope("projet")}>{project.code}</button>
            <button aria-pressed={scope === "tout"} onClick={() => setScope("tout")}>{t("Toutes mes interventions")}</button>
          </div>
        )}
        <div className="legend row small">
          <span className="chleg maint">{t("Fenêtre de maintenance")}</span>
          <span className="chleg gel">{t("Gel")}</span>
          <span className="chleg chg">{t("Changement")}</span>
        </div>
      </div>
      {q.error && <p className="err">{why(q.error)}</p>}
      <div className="chcal" role="table" aria-label={t("Calendrier des changements")}>
        <div className="chcal-row head" role="row">{days.map((d) => <div key={d} role="columnheader">{d}</div>)}</div>
        {weeks.map((w, i) => (
          <div className="chcal-row" role="row" key={i}>
            {w.map((d) => {
              const k = dayKey(d);
              const inMonth = d.getMonth() === month.getMonth();
              const s = slots.get(k) ?? [];
              const frozen = s.some((x) => x.kind === "gel");
              return (
                <div key={k} role="cell" className={`chday${inMonth ? "" : " out"}${frozen ? " frozen" : ""}${k === dayKey(new Date()) ? " today" : ""}`}>
                  <span className="chdate">{d.getDate()}</span>
                  {s.map((x, j) => (
                    <span key={`s${j}`} className={`chslot ${x.kind === "gel" ? "gel" : "maint"}`} title={`${x.title}${x.project_code ? ` · ${x.project_code}` : ""}`}>
                      {x.kind === "gel" ? slotFreezeLabel(x.title, t("Gel")) : `${new Date(x.starts_at).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })} ${x.title}`}
                    </span>
                  ))}
                  {(changes.get(k) ?? []).map(({ c }) => (
                    <span key={c.id} className={`chslot chg ch-${c.state}`} title={`${c.ref} · ${c.title} · ${t(STATE_LABEL[c.state])}`}>
                      {c.ref} {c.title}
                    </span>
                  ))}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

function WindowForm({ project, canGlobal, initial, onDone }: {
  project: Project | null; canGlobal: boolean; initial?: ChangeWindow; onDone: () => void;
}) {
  const [message, setMessage] = useState("");
  const [weekly, setWeekly] = useState(initial?.weekly ?? false);
  const refresh = useRefresh();
  const save = useMutation({
    mutationFn: (b: ChangeWindowIn) => (initial ? api.patchWindow(initial.id, initial.version, b) : api.createWindow(b)),
    onSuccess: () => { refresh(); onDone(); }, onError: (e: Error) => setMessage(why(e)),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const starts = fromLocalInput(String(f.get("start"))), ends = fromLocalInput(String(f.get("end")));
    if (!starts || !ends) { setMessage(t("Indiquez le début et la fin.")); return; }
    save.mutate({
      project_id: initial ? initial.project_id : (String(f.get("scope")) === "projet" ? project?.id ?? null : null),
      kind: String(f.get("kind")) as WindowKind, title: String(f.get("title") || "").trim(), starts_at: starts, ends_at: ends,
      weekly, until: weekly ? fromLocalInput(String(f.get("until") || "")) : null, notes: String(f.get("notes") || "").trim() || null,
    });
  }
  return (
    <form className="subform stackv" onSubmit={submit}>
      <div className="row wrap">
        <label>{t("Type")}
          <select name="kind" defaultValue={initial?.kind ?? "maintenance"}>
            <option value="maintenance">{t("Fenêtre de maintenance")}</option>
            <option value="gel">{t("Période de gel")}</option>
          </select>
        </label>
        <label className="grow">{t("Nom")}
          <input name="title" required maxLength={160} defaultValue={initial?.title} placeholder={t("Créneau du mardi soir, gel de fin d'année…")} />
        </label>
        {!initial && (
          <label>{t("Vaut pour")}
            <select name="scope" defaultValue={canGlobal ? "tout" : "projet"}>
              {canGlobal && <option value="tout">{t("Toutes les interventions")}</option>}
              {project && <option value="projet">{t("Cette intervention ({code})", { code: project.code })}</option>}
            </select>
          </label>
        )}
      </div>
      <div className="row wrap">
        <label>{t("Début")}<input type="datetime-local" name="start" required defaultValue={toLocalInput(initial?.starts_at)} /></label>
        <label>{t("Fin")}<input type="datetime-local" name="end" required defaultValue={toLocalInput(initial?.ends_at)} /></label>
        <label className="inline"><input type="checkbox" checked={weekly} onChange={(e) => setWeekly(e.target.checked)} /> {t("Chaque semaine")}</label>
        {weekly && <label>{t("Jusqu'au (facultatif)")}<input type="datetime-local" name="until" defaultValue={toLocalInput(initial?.until)} /></label>}
      </div>
      <label>{t("Notes")}<input name="notes" maxLength={4000} defaultValue={initial?.notes ?? ""} /></label>
      <div className="row">
        <button className="btn sm" disabled={save.isPending}>{initial ? t("Enregistrer") : t("Ajouter")}</button>
        <button type="button" className="btn ghost sm" onClick={onDone}>{t("Annuler")}</button>
        {message && <span className="err">{message}</span>}
      </div>
    </form>
  );
}

function WindowsPane({ data, project, canLead }: { data: ChangeOverview; project: Project | null; canLead: boolean }) {
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const refresh = useRefresh();
  const remove = useMutation({ mutationFn: (id: string) => api.deleteWindow(id), onSuccess: refresh });
  const canAdd = data.can_manage_global || canLead;
  const describe = (w: ChangeWindow) => w.weekly
    ? t("chaque {day}, de {from} à {to}{until}", {
      day: new Date(w.starts_at).toLocaleDateString(locale(), { weekday: "long" }),
      from: new Date(w.starts_at).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }),
      to: new Date(w.ends_at).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }),
      until: w.until ? t(" jusqu'au {date}", { date: fmtDate(w.until, { dateStyle: "short" }) }) : "",
    })
    : `${when(w.starts_at)} → ${when(w.ends_at)}`;
  return (
    <div className="stackv">
      <p className="note">{t("Une fenêtre de maintenance est un créneau où l'on a le droit d'intervenir ; hors de ces créneaux, une demande reçoit un avertissement. Une période de gel bloque les changements, sauf les urgents.")}</p>
      {data.windows.length === 0 && <p className="note">{t("Aucune fenêtre ni période de gel pour l'instant.")}</p>}
      <ul className="chlist">
        {data.windows.map((w) => (
          <li key={w.id} className="chwin">
            <div className="row between wrap">
              <span className={`chslot ${w.kind === "gel" ? "gel" : "maint"}`}>{w.kind === "gel" ? t("Gel") : t("Maintenance")}</span>
              <strong className="grow">{w.title}</strong>
              <span className="note small">{w.project_code ?? t("toutes les interventions")}</span>
              <span className="note small">{describe(w)}</span>
              {w.can_edit && <button className="btn ghost sm" onClick={() => setEditing(editing === w.id ? null : w.id)}>{t("Modifier")}</button>}
              {w.can_edit && <button className="btn ghost sm danger-ghost" aria-label={t("Supprimer")}
                onClick={() => { if (window.confirm(t("Supprimer « {title} » ?", { title: w.title }))) remove.mutate(w.id); }}><Icon name="trash" /></button>}
            </div>
            {w.notes && <p className="note small">{w.notes}</p>}
            {editing === w.id && <WindowForm project={project} canGlobal={data.can_manage_global} initial={w} onDone={() => setEditing(null)} />}
          </li>
        ))}
      </ul>
      {canAdd && !adding && <button className="btn sm" onClick={() => setAdding(true)}><Icon name="plus" /> {t("Ajouter une fenêtre ou un gel")}</button>}
      {adding && <WindowForm project={canLead ? project : null} canGlobal={data.can_manage_global} onDone={() => setAdding(false)} />}
    </div>
  );
}

function RulesPane({ policy }: { policy: ChangePolicy }) {
  const users = useQuery({ queryKey: ["directory"], queryFn: api.directory });
  const [p, setP] = useState(policy);
  const [message, setMessage] = useState("");
  const refresh = useRefresh();
  const save = useMutation({
    mutationFn: () => api.saveChangePolicy(p),
    onSuccess: () => { setMessage(t("Règles enregistrées.")); refresh(); },
    onError: (e: Error) => setMessage(why(e)),
  });
  const people = (users.data ?? []).filter((u) => u.has_login);
  return (
    <div className="stackv">
      <fieldset className="accpick">
        <legend>{t("Comité des changements (CAB)")}</legend>
        <p className="note">{t("Les membres cochés approuvent les changements de toutes les interventions, même sans rôle dessus. Personne de coché : ce sont les chefs de projet de chaque intervention.")}</p>
        <div className="accpeople">
          {people.map((u) => (
            <label key={u.id} className="inline">
              <input type="checkbox" checked={p.cab.includes(u.id)}
                onChange={(e) => setP({ ...p, cab: e.target.checked ? [...p.cab, u.id] : p.cab.filter((x) => x !== u.id) })} />
              {u.display_name}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="row wrap">
        <label>{t("Avis favorables requis")}
          <input type="number" min={1} max={10} value={p.quorum} onChange={(e) => setP({ ...p, quorum: Math.min(10, Math.max(1, Number(e.target.value) || 1)) })} />
        </label>
        <label>{t("Délai de prévenance (jours)")}
          <input type="number" min={0} max={60} value={p.lead_days} onChange={(e) => setP({ ...p, lead_days: Math.min(60, Math.max(0, Number(e.target.value) || 0)) })} />
        </label>
      </div>
      <label className="inline"><input type="checkbox" checked={p.freeze_blocks} onChange={(e) => setP({ ...p, freeze_blocks: e.target.checked })} />
        {t("Une période de gel bloque les changements standard et normaux")}</label>
      <label className="inline"><input type="checkbox" checked={p.gate_dayj} onChange={(e) => setP({ ...p, gate_dayj: e.target.checked })} />
        {t("Le jour J ne démarre pas sans changement approuvé")}</label>
      <div className="row">
        <button className="btn sm" disabled={save.isPending} onClick={() => save.mutate()}>{t("Enregistrer les règles")}</button>
        {message && <span className="note" role="status">{message}</span>}
      </div>
    </div>
  );
}

export function Changes({ project, isAdmin }: { project: Project | null; isAdmin: boolean }) {
  const overview = useQuery({ queryKey: ["change-overview"], queryFn: api.changeOverview, refetchInterval: 30_000 });
  const [pane, setPane] = useState<Pane>(project ? "intervention" : "approuver");
  const data = overview.data;
  const panes: [Pane, string, boolean][] = [
    ["intervention", project ? t("Cette intervention") : "", !!project],
    ["approuver", data?.to_decide ? t("À approuver ({n})", { n: data.to_decide }) : t("À approuver"), true],
    ["calendrier", t("Calendrier"), true],
    ["fenetres", t("Fenêtres et gel"), true],
    ["regles", t("Règles"), isAdmin],
  ];
  return (
    <section className="stackv wide">
      <div className="card stackv">
        <div>
          <h2>{t("Demandes de changement")}</h2>
          <p className="note">{t("Chaque intervention passe par une demande de changement : analyse de risque et d'impact, retour arrière, créneau, puis l'avis des approbateurs avant le jour J.")}</p>
        </div>
        <div className="seg" role="group" aria-label={t("Rubriques")}>
          {panes.filter(([, , ok]) => ok).map(([id, label]) => (
            <button key={id} aria-pressed={pane === id} onClick={() => setPane(id)}>{label}</button>
          ))}
        </div>
      </div>
      {overview.error && <p className="err">{why(overview.error)}</p>}
      <div className="card stackv">
        {pane === "intervention" && project && <ProjectChanges project={project} />}
        {pane === "approuver" && (data ? <ToApprove data={data} /> : <p>{t("Chargement…")}</p>)}
        {pane === "calendrier" && <CalendarPane project={project} />}
        {pane === "fenetres" && (data ? <WindowsPane data={data} project={project} canLead={!!project?.can_edit} /> : <p>{t("Chargement…")}</p>)}
        {pane === "regles" && isAdmin && (data ? <RulesPane policy={data.policy} /> : <p>{t("Chargement…")}</p>)}
      </div>
    </section>
  );
}
