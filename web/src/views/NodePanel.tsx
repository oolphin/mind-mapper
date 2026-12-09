import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { NodeCosts } from "../components/CostFields";
import { type FormEvent, useEffect, useMemo, useState } from "react";
import {
  api, ApiError, CHECKLIST_TEMPLATES, CHECKS, type CheckConfig, type CheckKind, type ChecklistItem, type CheckResult,
  type Moscow, type NodeChanges, type PasteItem, type PlanNode, type Status, STATUS_LABEL,
} from "../api";
import { fmtDateTime, t } from "../i18n";
import { AcceptanceCard } from "../components/Acceptance";
import { Comments } from "../components/Comments";
import { ColorButton } from "../components/ColorPicker";
import { PasteList } from "../components/PasteList";
import { ProgressRing } from "../components/ProgressRing";
import type { Progress } from "../progress";
import { fmtDuration, fromLocalInput, parseDuration, toLocalInput } from "../duration";
import { type MapActions, useMapActions } from "../mapActions";
import { MOSCOW } from "../registers";
import { tints, usedColors } from "../colors";
import { teamColor } from "../teamsView";
import { AVAIL_LABEL } from "../components/Availability";
import { TimeSpent } from "../components/TimeSpent";
import { periodDuring } from "../availability";

function descendants(id: string, all: PlanNode[]): number {
  return all.filter((n) => n.parent_id === id).reduce((acc, k) => acc + 1 + descendants(k.id, all), 0);
}

const KIND_NAME: Record<CheckKind, string> = {
  get ping() { return t("Ping"); },
  get tcp() { return t("Port TCP"); },
  get http() { return t("Page web"); },
  get dns() { return t("DNS"); },
};

/**
 * Équipes à qui la tâche est confiée. Confier une tâche à une équipe qui ne travaille pas encore
 * sur l'intervention l'y associe (rôle technicien) : c'est ainsi que deux équipes se partagent le travail.
 */
function NodeTeams({ projectId, node, canEdit, onError }: { projectId: string; node: PlanNode; canEdit: boolean; onError: (e: Error) => void }) {
  const qc = useQueryClient();
  const teams = useQuery({ queryKey: ["teams"], queryFn: api.teams, staleTime: 60_000 });
  const mine = new Set((node.teams ?? []).map((x) => x.team_id));
  const done = (n: PlanNode) => {
    qc.setQueryData<PlanNode[]>(["nodes", projectId], (old) => old?.map((x) => (x.id === n.id ? n : x)));
    void qc.invalidateQueries({ queryKey: ["project-teams", projectId] });
    void qc.invalidateQueries({ queryKey: ["team"] });
  };
  const add = useMutation({ mutationFn: (id: string) => api.addNodeTeam(projectId, node.id, id), onSuccess: done, onError });
  const drop = useMutation({ mutationFn: (id: string) => api.removeNodeTeam(projectId, node.id, id), onSuccess: done, onError });
  const all = teams.data ?? [];
  if (!all.length && !mine.size) return null;
  const byId = new Map(all.map((x) => [x.id, x]));
  return (
    <div>
      <strong>{t("Équipes")}</strong>
      {mine.size === 0 && <p className="note">{t("Aucune équipe : la tâche n'est confiée qu'aux intervenants ci-dessus.")}</p>}
      <ul className="assignees">
        {[...mine].map((id) => (
          <li key={id}>
            <span className="teamdot" style={{ background: teamColor(byId.get(id)?.name ?? id, byId.get(id)?.color) }} aria-hidden="true" />
            <span>{byId.get(id)?.name ?? "?"}</span>
            {canEdit && <button className="linkish" onClick={() => drop.mutate(id)}>{t("Retirer")}</button>}
          </li>
        ))}
      </ul>
      {canEdit && all.some((x) => !mine.has(x.id)) && (
        <select aria-label={t("Confier à une équipe")} value="" disabled={add.isPending}
          title={t("Une équipe qui ne travaille pas encore sur cette intervention y est associée, avec le rôle technicien.")}
          onChange={(e) => { if (e.target.value) add.mutate(e.target.value); }}>
          <option value="">{t("+ Confier à une équipe…")}</option>
          {all.filter((x) => !mine.has(x.id)).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
      )}
    </div>
  );
}

/** Libellé court de la vérification : « Ping 10.69.20.5 », « Port TCP 10.69.20.5:22 »… */
function checkSummary(c: CheckConfig): string {
  const where = c.kind === "tcp" ? `${c.target}:${c.port}` : c.target;
  return `${KIND_NAME[c.kind]} ${where}${c.expect ? ` → ${c.expect}` : ""}`;
}

/** Réglage de la vérification d'un élément, avec un bouton pour la tester avant de l'enregistrer. */
function CheckForm({ projectId, item, canTry, onSave, onRemove, onClose, busy }: {
  projectId: string; item: ChecklistItem; canTry: boolean; busy: boolean;
  onSave: (c: CheckConfig) => void; onRemove: () => void; onClose: () => void;
}) {
  const [kind, setKind] = useState<CheckKind>(item.check?.kind ?? "ping");
  const [target, setTarget] = useState(item.check?.target ?? "");
  const [port, setPort] = useState(item.check?.port ? String(item.check.port) : "");
  const [expect, setExpect] = useState(item.check?.expect ?? "");
  const [tried, setTried] = useState<CheckResult | null>(null);
  // Équipements du plan d'adressage, proposés comme cibles
  const mappings = useQuery({ queryKey: ["mappings", projectId], queryFn: () => api.mappings(projectId) });
  const config = (): CheckConfig => ({
    kind, target: target.trim(), port: kind === "tcp" && port ? Number(port) : null,
    expect: (kind === "http" || kind === "dns") && expect.trim() ? expect.trim() : null,
  });
  const test = useMutation({
    mutationFn: () => api.tryCheck(projectId, config()),
    onSuccess: setTried,
    onError: (e: Error) => setTried({ ok: false, detail: e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message, ms: null, address: null }),
  });
  const listId = `cibles-${item.id}`;
  const ready = target.trim() && (kind !== "tcp" || Number(port) > 0);
  return (
    <form className="subform checkform" onSubmit={(e) => { e.preventDefault(); if (ready) onSave(config()); }}>
      <strong>{t("Vérification automatique")}</strong>
      <div className="row">
        <select aria-label={t("Type de vérification")} value={kind} onChange={(e) => { setKind(e.target.value as CheckKind); setTried(null); }}>
          {(Object.keys(KIND_NAME) as CheckKind[]).map((k) => <option key={k} value={k}>{KIND_NAME[k]}</option>)}
        </select>
        <input className="grow" list={listId} required maxLength={253} value={target} onChange={(e) => setTarget(e.target.value)}
          aria-label={t("Cible")}
          placeholder={kind === "http" ? "https://intranet.lan/" : kind === "dns" ? "srv-fichiers.lan" : "10.69.20.5"} />
        <datalist id={listId}>
          {(mappings.data ?? []).flatMap((m) => [
            <option key={m.id + "n"} value={m.new_ip}>{t("{host} (nouvelle adresse)", { host: m.hostname })}</option>,
            <option key={m.id + "h"} value={m.hostname}>{m.new_ip}</option>,
          ])}
        </datalist>
      </div>
      {kind === "tcp" && (
        <label>{t("Port")}<input type="number" min={1} max={65535} required value={port} onChange={(e) => setPort(e.target.value)} placeholder="22" /></label>
      )}
      {kind === "http" && (
        <label>{t("Codes attendus (facultatif)")}<input maxLength={20} value={expect} onChange={(e) => setExpect(e.target.value)} placeholder="200-399" /></label>
      )}
      {kind === "dns" && (
        <label>{t("Adresse attendue (facultatif)")}<input maxLength={45} value={expect} onChange={(e) => setExpect(e.target.value)} placeholder="10.69.20.5" /></label>
      )}
      <p className="note">
        {kind === "dns" ? t("Le nom est résolu par le DNS du serveur ; la case se coche si la réponse contient l'adresse attendue.")
          : t("La cible doit être dans un réseau du plan d'adressage de l'intervention, ou dans un réseau ajouté par l'administrateur. La case se coche quand la vérification passe au vert.")}
      </p>
      {tried && <p className={`checkres ${tried.ok ? "ok" : "ko"}`} role="status">{tried.ok ? "● " : "○ "}{tried.detail}</p>}
      <div className="row">
        <button className="btn sm" disabled={!ready || busy}>{t("Enregistrer")}</button>
        {canTry && <button type="button" className="btn ghost sm" disabled={!ready || test.isPending} onClick={() => test.mutate()}>
          {test.isPending ? t("Test…") : t("Tester")}
        </button>}
        {item.check && <button type="button" className="btn ghost sm danger-ghost" disabled={busy} onClick={onRemove}>{t("Retirer")}</button>}
        <button type="button" className="link" onClick={onClose}>{t("Fermer")}</button>
      </div>
    </form>
  );
}

/** Pastille du dernier résultat : un clic relance la vérification. */
function CheckDot({ item, canRun, running, onRun }: { item: ChecklistItem; canRun: boolean; running: boolean; onRun: () => void }) {
  const c = item.check;
  if (!c) return null;
  const state = running ? "run" : c.ok === true ? "ok" : c.ok === false ? "ko" : "none";
  const last = c.at ? t("{detail} ({when})", { detail: c.detail ?? "", when: fmtDateTime(c.at, { dateStyle: "short", timeStyle: "short" }) })
    : t("Pas encore lancée");
  const title = `${checkSummary(c)}\n${last}${canRun ? "\n" + t("Cliquer pour relancer") : ""}`;
  return (
    <button className={`ckdot ${state}`} title={title} disabled={!canRun || running} onClick={onRun}
      aria-label={t("Vérification : {what}. {last}", { what: checkSummary(c), last })}>
      <i aria-hidden="true" />
    </button>
  );
}

function Checklist({ projectId, node, canEdit, canCheck, onError, actions }: {
  projectId: string; node: PlanNode; canEdit: boolean; canCheck: boolean; onError: (e: Error) => void; actions: MapActions;
}) {
  const qc = useQueryClient();
  const [label, setLabel] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [configuring, setConfiguring] = useState<string | null>(null);
  const [watching, setWatching] = useState(false);
  const [pasting, setPasting] = useState(false);
  const fresh = (n: PlanNode) => qc.setQueryData<PlanNode[]>(["nodes", projectId], (all) => all?.map((x) => (x.id === n.id ? n : x)));
  const items = node.checklist;
  const item = (id: string) => items.find((c) => c.id === id) as ChecklistItem;
  const toggle = useMutation({ mutationFn: ({ id, done }: { id: string; done: boolean }) => actions.toggleItem(node, item(id), done), onError });
  const add = useMutation({ mutationFn: (l: string) => actions.addItem(node, l), onSuccess: () => setLabel(""), onError });
  const edit = useMutation({
    mutationFn: ({ id, body }: { id: string; body: { label?: string; is_blocking?: boolean } }) => actions.editItem(node, item(id), body),
    onSuccess: () => setEditing(null), onError,
  });
  const drop = useMutation({ mutationFn: (id: string) => actions.deleteItem(node, item(id)), onError });
  const setCheck = useMutation({
    mutationFn: ({ id, config }: { id: string; config: CheckConfig | null }) => actions.setCheck(node, item(id), config),
    onSuccess: () => setConfiguring(null), onError,
  });
  const runOne = useMutation({ mutationFn: (id: string) => api.runCheck(projectId, id), onSuccess: fresh, onError });
  const runAll = useMutation({ mutationFn: () => api.runNodeChecks(projectId, node.id), onSuccess: fresh, onError: (e: Error) => { setWatching(false); onError(e); } });
  const withCheck = items.filter((c) => c.check);
  const pending = withCheck.filter((c) => !(c.is_done && c.check?.ok));
  // Surveillance : relance toutes les 30 s ce qui n'est pas encore au vert, et s'arrête seule.
  useEffect(() => {
    if (!watching) return;
    if (pending.length === 0) { setWatching(false); return; }
    const id = window.setInterval(() => { if (!runAll.isPending) runAll.mutate(); }, 30_000);
    return () => window.clearInterval(id);
  }, [watching, pending.length, runAll]);
  useEffect(() => setWatching(false), [node.id]);
  const order = useMutation({ mutationFn: (ids: string[]) => actions.reorderItems(node, ids), onError });
  const tpl = useMutation({
    mutationFn: (key: string) => actions.applyTemplate(node, key, CHECKLIST_TEMPLATES.find((c) => c.key === key)?.label ?? key),
    onError,
  });
  const paste = useMutation({
    mutationFn: ({ list, columns }: { list: PasteItem[]; columns: string[] | null }) => actions.pasteItems(node, list, columns),
    onSuccess: () => setPasting(false), onError,
  });
  useEffect(() => setPasting(false), [node.id]);
  const cols = node.checklist_columns?.length ? node.checklist_columns : null;
  const unTable = useMutation({ mutationFn: () => actions.setChecklistColumns(node, null), onError });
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
      {CHECKS.enabled && canCheck && withCheck.length > 0 && (
        <div className="row checkbar">
          <button className="btn ghost sm" disabled={runAll.isPending || pending.length === 0} onClick={() => runAll.mutate()}
            title={t("Lance les vérifications qui ne sont pas encore au vert")}>
            {runAll.isPending ? t("Vérification…") : t("Vérifier ({n})", { n: pending.length })}
          </button>
          <label className="inline" title={t("Relance toutes les 30 secondes tant qu'une vérification reste rouge")}>
            <input type="checkbox" checked={watching} disabled={pending.length === 0}
              onChange={(e) => { setWatching(e.target.checked); if (e.target.checked && !runAll.isPending) runAll.mutate(); }} />
            {t("Surveiller")}
          </label>
        </div>
      )}
      {cols && (
        <div className="row between tablebar">
          <span className="note">{t("Tableau : {list}", { list: cols.join(" · ") })}</span>
          {canEdit && (
            <button type="button" className="btn ghost sm" disabled={unTable.isPending} onClick={() => unTable.mutate()}
              title={t("La tuile montre alors une simple liste de cases ; les colonnes reviennent en collant à nouveau le tableau")}>
              {t("Revenir à une simple liste")}
            </button>
          )}
        </div>
      )}
      {items.length === 0 && <p className="note">{t("Aucun élément.")}{canEdit ? " " + t("Ajoutez-en ci-dessous ou partez d'un modèle.") : ""}</p>}
      <ul>
        {items.map((c, i) => (
          <li key={c.id} className={c.is_done ? "done" : undefined}>
            <input type="checkbox" checked={c.is_done} aria-label={c.label}
              onChange={(e) => toggle.mutate({ id: c.id, done: e.target.checked })} />
            <CheckDot item={c} canRun={CHECKS.enabled && canCheck} running={runOne.isPending && runOne.variables === c.id || runAll.isPending}
              onRun={() => runOne.mutate(c.id)} />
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
                {cols && c.cells && (
                  <span className="cells">
                    {c.cells.map((v, k) => (v && v !== c.label ? <span key={k} title={cols[k]}>{v}</span> : null))}
                  </span>
                )}
              </span>
            )}
            {canEdit && editing !== c.id && (
              <span className="tools">
                <button title={t("Renommer")} aria-label={t("Renommer {label}", { label: c.label })} onClick={() => setEditing(c.id)}>✎</button>
                {CHECKS.enabled && (
                  <button title={c.check ? t("Vérification : {what}", { what: checkSummary(c.check) }) : t("Ajouter une vérification automatique (ping, port, page web, DNS)")}
                    aria-label={t("Vérification automatique de {label}", { label: c.label })} aria-expanded={configuring === c.id}
                    className={c.check ? "on" : undefined} onClick={() => setConfiguring(configuring === c.id ? null : c.id)}>⚡</button>
                )}
                <button title={c.is_blocking ? t("Ne plus bloquer") : t("Rendre bloquant : la tâche ne doit pas être close sans lui")}
                  aria-pressed={c.is_blocking} className={c.is_blocking ? "on" : undefined}
                  onClick={() => edit.mutate({ id: c.id, body: { is_blocking: !c.is_blocking } })}>!</button>
                <button title={t("Monter")} aria-label={t("Monter {label}", { label: c.label })} disabled={i === 0} onClick={() => move(c, -1)}>↑</button>
                <button title={t("Descendre")} aria-label={t("Descendre {label}", { label: c.label })} disabled={i === items.length - 1} onClick={() => move(c, 1)}>↓</button>
                <button title={t("Supprimer (Ctrl+Z pour annuler)")} aria-label={t("Supprimer {label}", { label: c.label })} onClick={() => drop.mutate(c.id)}>×</button>
              </span>
            )}
            {configuring === c.id && canEdit && (
              <CheckForm projectId={projectId} item={c} canTry={canCheck} busy={setCheck.isPending}
                onSave={(config) => setCheck.mutate({ id: c.id, config })}
                onRemove={() => setCheck.mutate({ id: c.id, config: null })}
                onClose={() => setConfiguring(null)} />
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
          <div className="row">
            {CHECKLIST_TEMPLATES.length > 0 && (
              <select className="grow" aria-label={t("Appliquer un modèle de check-list")} value="" disabled={tpl.isPending}
                onChange={(e) => e.target.value && tpl.mutate(e.target.value)}>
                <option value="">{t("Partir d'un modèle…")}</option>
                {CHECKLIST_TEMPLATES.map((t) => <option key={t.key} value={t.key}>{t.label} ({t.count})</option>)}
              </select>
            )}
            <button type="button" className={`btn ghost sm${pasting ? " on" : ""}`} aria-expanded={pasting}
              title={t("Coller une liste depuis un tableau ou un texte : une ligne = un élément")}
              onClick={() => setPasting((p) => !p)}>{t("Coller une liste…")}</button>
          </div>
          {pasting && (
            <PasteList projectId={projectId} node={node} busy={paste.isPending}
              onAdd={(list, columns) => paste.mutate({ list, columns })} onClose={() => setPasting(false)} onError={onError} />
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

export function NodePanel({ projectId, node, all, progress, onSelect, canEdit, canCheck = false, onError: report }: {
  projectId: string; node: PlanNode; all: PlanNode[]; progress?: Progress; onSelect: (id: string | null) => void; canEdit: boolean; canCheck?: boolean;
  onError?: (e: Error) => void;
}) {
  const qc = useQueryClient();
  const actions = useMapActions(projectId);
  const people = useQuery({ queryKey: ["directory"], queryFn: api.directory });
  // Disponibilités : une personne affectée pendant son congé est signalée ici et dans la liste de choix.
  const avail = useQuery({ queryKey: ["project-availability", projectId], queryFn: () => api.projectAvailability(projectId) });
  const sched = useQuery({ queryKey: ["schedule", projectId, false], queryFn: () => api.schedule(projectId) });
  const refreshAvail = () => { void qc.invalidateQueries({ queryKey: ["project-availability", projectId] }); void qc.invalidateQueries({ queryKey: ["project-time", projectId] }); };
  const [creating, setCreating] = useState(false);
  const onError = (e: Error) => {
    alertMsg(e instanceof ApiError && e.status === 409 ? e.message || t("Ce nœud a été modifié par quelqu'un d'autre, la carte est rechargée.")
      : e instanceof ApiError && e.status === 403 ? t("Votre rôle ne permet pas cette action.") : e.message);
    report?.(e);
  };
  const patch = useMutation({
    mutationFn: (body: NodeChanges) => actions.patch(node, body),
    onSuccess: refreshAvail,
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
    onSuccess: refreshAvail,
    onError,
  });
  const dropPerson = useMutation({
    mutationFn: (id: string) => actions.unassign(node, id, nameOf(id)),
    onSuccess: refreshAvail,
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
  const slot = sched.data?.items.find((i) => i.id === node.id);
  const isParent = all.some((n) => n.parent_id === node.id);
  const conflicts = (avail.data?.conflicts ?? []).filter((c) => c.node_id === node.id);
  const fmtWhen = (iso: string) => fmtDateTime(iso, { dateStyle: "short", timeStyle: "short" });
  // Absent pendant la tâche : marqué dans la liste de choix, pour ne pas l'affecter par erreur.
  const awayOf = (id: string) => (slot && avail.data && !isParent ? periodDuring(avail.data.periods, id, slot.start, slot.end) : null);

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
        <strong>{t("Intervenants affectés")}</strong>
        {node.assignees.length === 0 && <p className="note">{t("Aucun intervenant pour l'instant.")}</p>}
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
        {conflicts.length > 0 && (
          <ul className="avwarn" role="status">
            {conflicts.map((c) => (
              <li key={`${c.user_id}${c.availability_id}`}>
                {t("{name} est en {kind} du {a} au {b}, pendant cette tâche.", {
                  name: name.get(c.user_id) ?? "?", kind: t(AVAIL_LABEL[c.kind]).toLowerCase(), a: fmtWhen(c.start_at), b: fmtWhen(c.end_at),
                })}
              </li>
            ))}
          </ul>
        )}
        <select aria-label={t("Ajouter un intervenant")} value="" onChange={(e) => {
          if (e.target.value === "__new") { setCreating(true); return; }
          if (e.target.value) addPerson.mutate({ id: e.target.value });
        }}>
          <option value="">{t("+ Ajouter un intervenant…")}</option>
          {list.filter((p) => !taken.has(p.id)).map((p) => (
            <option key={p.id} value={p.id}>
              {p.display_name}{p.has_login ? "" : t(" (intervenant)")}
              {awayOf(p.id) ? ` — ${t("absent(e) : {kind}", { kind: t(AVAIL_LABEL[awayOf(p.id)!.kind]).toLowerCase() })}` : ""}
            </option>
          ))}
          <option value="__new">{t("+ Nouvel intervenant…")}</option>
        </select>
      </div>
      <NodeTeams projectId={projectId} node={node} canEdit={canEdit} onError={onError} />
      {creating && (
        <form className="subform" onSubmit={createPerson}>
          <strong>{t("Nouvel intervenant")}</strong>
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
      <NodeColor node={node} all={all} canEdit={canEdit} onPick={(color) => patch.mutate({ color })} />
      <label>{t("Priorité MoSCoW")}
        <select value={node.moscow ?? ""} disabled={!canEdit} onChange={(e) => patch.mutate({ moscow: (e.target.value || null) as Moscow | null })}
          title={t("Sert à la vue Diagramme « Priorités MoSCoW » : ce qui est indispensable, important, souhaitable ou repoussé.")}>
          <option value="">{t("Pas encore classée")}</option>
          {MOSCOW.map((m) => <option key={m.id} value={m.id}>{t(m.label)}</option>)}
        </select>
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
      <NodeCosts projectId={projectId} node={node} hasChildren={all.some((n) => n.parent_id === node.id)} canEdit={canEdit} onError={onError} />
      <TimeSpent projectId={projectId} node={node} isParent={isParent} nameOf={(id) => name.get(id) ?? "?"} />
      <Checklist projectId={projectId} node={node} canEdit={canEdit} canCheck={canCheck} onError={onError} actions={actions} />
      <AcceptanceCard key={node.id} projectId={projectId} nodeId={node.id} kind={node.kind} status={node.status} />
      <Comments key={`c-${node.id}`} projectId={projectId} nodeId={node.id} />
      <button className="btn" onClick={() => add.mutate()}>{t("Ajouter une sous-tâche")}</button>
      <button className="btn danger" onClick={confirmDelete} disabled={remove.isPending}>{t("Supprimer")}</button>
    </aside>
  );
}

/** Couleur de repérage : la sienne, ou celle qu'elle reçoit de son parent. */
function NodeColor({ node, all, canEdit, onPick }: { node: PlanNode; all: PlanNode[]; canEdit: boolean; onPick: (c: string | null) => void }) {
  const tint = useMemo(() => tints(all).get(node.id) ?? null, [all, node.id]);
  const used = useMemo(() => usedColors(all), [all]);
  const from = tint && !tint.own ? all.find((n) => n.id === tint.from)?.title ?? null : null;
  return (
    <div className="colorrow">
      <span>{t("Couleur")}</span>
      <ColorButton value={node.color} inherited={tint?.color} inheritedFrom={from} used={used} title={node.title}
        canEdit={canEdit} onPick={onPick} withLabel />
      {from && !node.color && <span className="note small">{t("comme « {title} »", { title: from })}</span>}
    </div>
  );
}

function alertMsg(msg: string) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("on");
  window.setTimeout(() => el.classList.remove("on"), 3000);
}
