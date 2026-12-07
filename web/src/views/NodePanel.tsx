import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, ApiError, CHECKLIST_TEMPLATES, type ChecklistItem, type NodeChanges, type PlanNode, type Status, STATUS_LABEL } from "../api";
import { t } from "../i18n";
import { ProgressRing } from "../components/ProgressRing";
import type { Progress } from "../progress";
import { fmtDuration, fromLocalInput, parseDuration, toLocalInput } from "../duration";
import { type MapActions, useMapActions } from "../mapActions";

function descendants(id: string, all: PlanNode[]): number {
  return all.filter((n) => n.parent_id === id).reduce((acc, k) => acc + 1 + descendants(k.id, all), 0);
}

function Checklist({ node, canEdit, onError, actions }: {
  node: PlanNode; canEdit: boolean; onError: (e: Error) => void; actions: MapActions;
}) {
  const [label, setLabel] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const items = node.checklist;
  const item = (id: string) => items.find((c) => c.id === id) as ChecklistItem;
  const toggle = useMutation({ mutationFn: ({ id, done }: { id: string; done: boolean }) => actions.toggleItem(node, item(id), done), onError });
  const add = useMutation({ mutationFn: (l: string) => actions.addItem(node, l), onSuccess: () => setLabel(""), onError });
  const edit = useMutation({
    mutationFn: ({ id, body }: { id: string; body: { label?: string; is_blocking?: boolean } }) => actions.editItem(node, item(id), body),
    onSuccess: () => setEditing(null), onError,
  });
  const drop = useMutation({ mutationFn: (id: string) => actions.deleteItem(node, item(id)), onError });
  const order = useMutation({ mutationFn: (ids: string[]) => actions.reorderItems(node, ids), onError });
  const tpl = useMutation({
    mutationFn: (key: string) => actions.applyTemplate(node, key, CHECKLIST_TEMPLATES.find((c) => c.key === key)?.label ?? key),
    onError,
  });
  const done = items.filter((c) => c.is_done).length;
  function move(c: ChecklistItem, delta: number) {
    const ids = items.map((x) => x.id);
    const i = ids.indexOf(c.id), j = i + delta;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    order.mutate(ids);
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    if (label.trim()) add.mutate(label.trim());
  }
  return (
    <div className="checklist">
      <div className="row between">
        <strong>{t("Check-list")}</strong>
        {items.length > 0 && <span className="note">{t("{done}/{total} faits", { done, total: items.length })}</span>}
      </div>
      {items.length === 0 && <p className="note">{t("Aucun élément.")}{canEdit ? " " + t("Ajoutez-en ci-dessous ou partez d'un modèle.") : ""}</p>}
      <ul>
        {items.map((c, i) => (
          <li key={c.id} className={c.is_done ? "done" : undefined}>
            <input type="checkbox" checked={c.is_done} aria-label={c.label}
              onChange={(e) => toggle.mutate({ id: c.id, done: e.target.checked })} />
            {editing === c.id ? (
              <input className="grow" autoFocus defaultValue={c.label} maxLength={300}
                onKeyDown={(e) => { if (e.key === "Escape") setEditing(null); if (e.key === "Enter") e.currentTarget.blur(); }}
                onBlur={(e) => {
                  const v = e.target.value.trim();
                  if (v && v !== c.label) edit.mutate({ id: c.id, body: { label: v } }); else setEditing(null);
                }} />
            ) : (
              <span className="grow" onDoubleClick={() => canEdit && setEditing(c.id)} title={canEdit ? t("Double-cliquez pour renommer") : undefined}>
                {c.label}{c.is_blocking && <em className="blocking"> {t("bloquant")}</em>}
              </span>
            )}
            {canEdit && editing !== c.id && (
              <span className="tools">
                <button title={t("Renommer")} aria-label={t("Renommer {label}", { label: c.label })} onClick={() => setEditing(c.id)}>✎</button>
                <button title={c.is_blocking ? t("Ne plus bloquer") : t("Rendre bloquant : la tâche ne doit pas être close sans lui")}
                  aria-pressed={c.is_blocking} className={c.is_blocking ? "on" : undefined}
                  onClick={() => edit.mutate({ id: c.id, body: { is_blocking: !c.is_blocking } })}>!</button>
                <button title={t("Monter")} aria-label={t("Monter {label}", { label: c.label })} disabled={i === 0} onClick={() => move(c, -1)}>↑</button>
                <button title={t("Descendre")} aria-label={t("Descendre {label}", { label: c.label })} disabled={i === items.length - 1} onClick={() => move(c, 1)}>↓</button>
                <button title={t("Supprimer (Ctrl+Z pour annuler)")} aria-label={t("Supprimer {label}", { label: c.label })} onClick={() => drop.mutate(c.id)}>×</button>
              </span>
            )}
          </li>
        ))}
      </ul>
      {canEdit && (
        <>
          <form className="row" onSubmit={submit}>
            <input className="grow" aria-label={t("Nouvel élément de check-list")} placeholder={t("Nouvel élément…")} maxLength={300}
              value={label} onChange={(e) => setLabel(e.target.value)} />
            <button className="btn sm" disabled={!label.trim() || add.isPending}>{t("Ajouter")}</button>
          </form>
          {CHECKLIST_TEMPLATES.length > 0 && (
            <select aria-label={t("Appliquer un modèle de check-list")} value="" disabled={tpl.isPending}
              onChange={(e) => e.target.value && tpl.mutate(e.target.value)}>
              <option value="">{t("Partir d'un modèle…")}</option>
              {CHECKLIST_TEMPLATES.map((t) => <option key={t.key} value={t.key}>{t.label} ({t.count})</option>)}
            </select>
          )}
        </>
      )}
    </div>
  );
}

/** Poids proposés : 0 sort la tâche du calcul, 1 est la valeur normale. */
const WEIGHTS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

/** Champ de durée : accepte « 90 », « 1h30 », « 1:30 »… et enregistre en minutes à la sortie du champ. */
function DurationInput({ value, label, placeholder, disabled, onSave }: {
  value: number | null; label: string; placeholder: string; disabled: boolean; onSave: (v: number | null) => void;
}) {
  const [bad, setBad] = useState(false);
  return (
    <label>{label}
      <input key={String(value)} defaultValue={value === null ? "" : fmtDuration(value)} placeholder={placeholder}
        disabled={disabled} aria-invalid={bad} inputMode="text"
        title={t("Exemples : 45, 1h30, 1:30, 2 h, 1 j")}
        onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
        onBlur={(e) => {
          const v = parseDuration(e.target.value);
          if (v !== null && (Number.isNaN(v) || v > 60 * 24 * 60)) { setBad(true); return; }
          setBad(false);
          if (v !== value) onSave(v);
        }} />
      {bad && <span className="err small">{t("Durée illisible. Exemples : 45, 1h30, 2 h.")}</span>}
    </label>
  );
}

/** Planning et retour arrière de la tâche. Le technicien les voit sans pouvoir les changer. */
function Planning({ node, canEdit, onSave }: { node: PlanNode; canEdit: boolean; onSave: (body: NodeChanges) => void }) {
  const ro = !canEdit;
  const byDefault = node.kind === "jalon" ? t("0 (jalon)") : node.kind === "phase" ? t("selon ses tâches") : t("1 h par défaut");
  return (
    <>
      <fieldset className="nodeplan">
        <legend>{t("Planning")}</legend>
        <label>{t("Début au plus tôt")}
          <input type="datetime-local" value={toLocalInput(node.start_at)} disabled={ro}
            onChange={(e) => onSave({ start_at: fromLocalInput(e.target.value) })} />
        </label>
        <DurationInput value={node.duration_min} label={t("Durée prévue")} placeholder={byDefault} disabled={ro}
          onSave={(v) => onSave({ duration_min: v })} />
      </fieldset>
      <fieldset className={`nodeplan${node.is_no_return ? " pnr" : ""}`}>
        <legend>{t("Retour arrière")}</legend>
        <label>{t("Comment revenir à l'état d'avant")}
          <textarea key={node.id + node.version} rows={3} maxLength={4000} disabled={ro} defaultValue={node.rollback_plan ?? ""}
            placeholder={t("Ex. : remettre l'ancienne configuration sauvegardée, rebrancher l'ancien lien…")}
            onBlur={(e) => {
              const v = e.target.value.trim() || null;
              if (v !== (node.rollback_plan ?? null)) onSave({ rollback_plan: v });
            }} />
        </label>
        <DurationInput value={node.rollback_min} label={t("Durée du retour arrière")} placeholder={t("ex. 30 min")} disabled={ro}
          onSave={(v) => onSave({ rollback_min: v })} />
        <label className="inline">
          <input type="checkbox" checked={node.is_no_return} disabled={ro} onChange={(e) => onSave({ is_no_return: e.target.checked })} />
          {t("Point de non-retour")}
        </label>
        <p className="note">{t("Une fois cette tâche commencée, on ne peut plus revenir en arrière. Elle est signalée sur la carte et dans la chronologie.")}</p>
      </fieldset>
    </>
  );
}

export function NodePanel({ projectId, node, all, progress, onSelect, canEdit, onError: report }: {
  projectId: string; node: PlanNode; all: PlanNode[]; progress?: Progress; onSelect: (id: string | null) => void; canEdit: boolean;
  onError?: (e: Error) => void;
}) {
  const qc = useQueryClient();
  const actions = useMapActions(projectId);
  const people = useQuery({ queryKey: ["directory"], queryFn: api.directory });
  const [creating, setCreating] = useState(false);
  const onError = (e: Error) => {
    alertMsg(e instanceof ApiError && e.status === 409 ? e.message || t("Ce nœud a été modifié par quelqu'un d'autre, la carte est rechargée.")
      : e instanceof ApiError && e.status === 403 ? t("Votre rôle ne permet pas cette action.") : e.message);
    report?.(e);
  };
  const patch = useMutation({
    mutationFn: (body: NodeChanges) => actions.patch(node, body),
    onError,
  });
  const add = useMutation({
    mutationFn: () => actions.create({ parent_id: node.id, kind: "tache", title: t("Nouvelle tâche") }),
    onSuccess: (n) => onSelect(n.id), onError,
  });
  const remove = useMutation({
    mutationFn: () => actions.remove(node, all),
    onSuccess: () => onSelect(null), onError,
  });
  const nameOf = (id: string) => people.data?.find((p) => p.id === id)?.display_name ?? "?";
  const addPerson = useMutation({
    mutationFn: ({ id, lead, name }: { id: string; lead?: boolean; name?: string }) => actions.assign(node, id, name ?? nameOf(id), lead),
    onError,
  });
  const dropPerson = useMutation({
    mutationFn: (id: string) => actions.unassign(node, id, nameOf(id)),
    onError,
  });
  const person = useMutation({
    mutationFn: (body: { display_name: string; email: string | null }) => api.createPerson(projectId, body),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["directory"] });
      setCreating(false);
      addPerson.mutate({ id: p.id, name: p.display_name });
    },
    onError,
  });

  function confirmDelete() {
    const sub = descendants(node.id, all);
    const what = sub
      ? t(sub > 1 ? "« {title} » et ses {n} sous-tâches" : "« {title} » et sa sous-tâche", { title: node.title, n: sub })
      : t("« {title} »", { title: node.title });
    if (!sub || confirm(t("Supprimer {what} ? Vous pourrez revenir en arrière avec Annuler (Ctrl+Z) ou depuis la corbeille de la carte.", { what }))) remove.mutate();
  }

  function createPerson(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const email = String(f.get("email") || "").trim();
    person.mutate({ display_name: String(f.get("name")).trim(), email: email || null });
  }

  const list = (people.data ?? []).filter((p) => p.display_name !== "Compte supprimé");
  const name = new Map(list.map((p) => [p.id, p.display_name]));
  const taken = new Set(node.assignees.map((a) => a.user_id));

  return (
    <aside className="card panel" aria-label={t("Détail du nœud")}>
      {progress && (
        <div className="panel-progress">
          <ProgressRing pct={progress.pct} state={progress.state} size={56} />
          <div>
            <strong>{t("Avancement : {pct} %", { pct: progress.pct })}</strong>
            <span className="note">
              {progress.tasksTotal > 1 && t("{done}/{total} sous-tâches terminées", {
                done: progress.tasksDone - (node.status === "termine" ? 1 : 0), total: progress.tasksTotal - 1,
              })}
              {progress.tasksTotal > 1 && progress.itemsTotal > 0 && " · "}
              {progress.itemsTotal > 0 && t("{done}/{total} points cochés", { done: progress.itemsDone, total: progress.itemsTotal })}
              {progress.tasksTotal === 1 && progress.itemsTotal === 0 && t("Sans check-list : 50 % en cours, 100 % terminé.")}
            </span>
          </div>
        </div>
      )}
      <label>{t("Intitulé")}
        <input key={node.id + node.version} defaultValue={node.title}
          onBlur={(e) => e.target.value.trim() && e.target.value !== node.title && patch.mutate({ title: e.target.value.trim() })} />
      </label>
      <label>{t("Statut")}
        <select value={node.status} onChange={(e) => patch.mutate({ status: e.target.value as Status })}>
          {Object.entries(STATUS_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </label>
      <div>
        <strong>{t("Personnes affectées")}</strong>
        {node.assignees.length === 0 && <p className="note">{t("Personne pour l'instant.")}</p>}
        <ul className="assignees">
          {node.assignees.map((a) => (
            <li key={a.user_id}>
              <button className={`star${a.is_lead ? " on" : ""}`} title={a.is_lead ? t("Responsable de la tâche") : t("Désigner comme responsable")}
                aria-pressed={a.is_lead} onClick={() => addPerson.mutate({ id: a.user_id, lead: !a.is_lead })}>★</button>
              <span>{name.get(a.user_id) ?? "?"}</span>
              <button className="linkish" onClick={() => dropPerson.mutate(a.user_id)}>{t("Retirer")}</button>
            </li>
          ))}
        </ul>
        <select aria-label={t("Ajouter une personne")} value="" onChange={(e) => {
          if (e.target.value === "__new") { setCreating(true); return; }
          if (e.target.value) addPerson.mutate({ id: e.target.value });
        }}>
          <option value="">{t("+ Ajouter une personne…")}</option>
          {list.filter((p) => !taken.has(p.id)).map((p) => (
            <option key={p.id} value={p.id}>{p.display_name}{p.has_login ? "" : t(" (intervenant)")}</option>
          ))}
          <option value="__new">{t("+ Nouvelle personne…")}</option>
        </select>
      </div>
      {creating && (
        <form className="subform" onSubmit={createPerson}>
          <strong>{t("Nouvelle personne")}</strong>
          <label>{t("Nom")}<input name="name" required minLength={2} autoFocus placeholder={t("Prénom Nom ou société")} /></label>
          <label>{t("E-mail (facultatif)")}<input name="email" type="email" /></label>
          <p className="note">{t("Elle pourra être affectée aux tâches sans avoir accès à l'application. Un administrateur peut lui ouvrir un accès plus tard.")}</p>
          <div className="row">
            <button className="btn sm" disabled={person.isPending}>{t("Créer et affecter")}</button>
            <button type="button" className="btn ghost sm" onClick={() => setCreating(false)}>{t("Annuler")}</button>
          </div>
        </form>
      )}
      <label className="inline">
        <input type="checkbox" checked={node.is_key_point} onChange={(e) => patch.mutate({ is_key_point: e.target.checked })} />
        {t("Point clé")}
      </label>
      {node.parent_id && (
        <label>{t("Poids dans l'avancement de la tâche maître")}
          <select value={node.weight ?? 1} disabled={!canEdit} onChange={(e) => patch.mutate({ weight: Number(e.target.value) })}
            title={t("Une tâche de poids 3 compte trois fois plus qu'une tâche de poids 1. Le poids 0 la sort du calcul.")}>
            {WEIGHTS.map((w) => (
              <option key={w} value={w}>{w === 0 ? t("0 : ne compte pas") : w === 1 ? t("1 : normal") : t("{n} : compte {n} fois", { n: w })}</option>
            ))}
          </select>
        </label>
      )}
      <label>{t("Échéance")}
        <input type="date" value={node.due_at ? node.due_at.slice(0, 10) : ""}
          onChange={(e) => patch.mutate({ due_at: e.target.value ? new Date(e.target.value + "T12:00:00").toISOString() : null })} />
      </label>
      <Planning node={node} canEdit={canEdit} onSave={(body) => patch.mutate(body)} />
      <Checklist node={node} canEdit={canEdit} onError={onError} actions={actions} />
      <button className="btn" onClick={() => add.mutate()}>{t("Ajouter une sous-tâche")}</button>
      <button className="btn danger" onClick={confirmDelete} disabled={remove.isPending}>{t("Supprimer")}</button>
    </aside>
  );
}

function alertMsg(msg: string) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("on");
  window.setTimeout(() => el.classList.remove("on"), 3000);
}
