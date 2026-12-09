// Mode jour J : écran de la nuit d'intervention.
//
// Tout tient sur un écran, lisible de loin : l'heure, le temps écoulé, ce qui reste avant la fin
// de la fenêtre et avant le point de non-retour, l'avancement, la tâche en cours de chacun, et
// les blocages en haut, en rouge. Le tableau est relu toutes les 5 secondes.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, type LiveAction, type LiveBoard, type LiveTask, type LiveWindow, STATUS_LABEL } from "../api";
import { initials } from "../components/ModeSwitch";
import { fmtDateTime, locale, t } from "../i18n";

const REFRESH_MS = 5000;

/** Durée lisible : 2 h 05, 12 min 30 s, 45 s. */
function span(ms: number): string {
  const s = Math.max(0, Math.floor(Math.abs(ms) / 1000));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  if (h) return `${h} h ${String(m).padStart(2, "0")}`;
  if (m) return `${m} min ${String(sec).padStart(2, "0")} s`;
  return `${sec} s`;
}

/** Heure du serveur, pour que tous les écrans affichent le même chrono même si une horloge dérive. */
function useServerClock(serverNow: string | undefined): number {
  const offset = useRef(0);
  const [, tick] = useState(0);
  useEffect(() => {
    if (serverNow) offset.current = new Date(serverNow).getTime() - Date.now();
  }, [serverNow]);
  useEffect(() => {
    const id = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(id);
  }, []);
  return Date.now() + offset.current;
}

/** Où en est la demande de changement : le jour J ne devrait pas commencer sans accord. */
function ChangeBanner({ b }: { b: LiveBoard }) {
  const list = b.changes ?? [];
  const ready = list.some((c) => c.state === "approuve" || c.state === "en_cours");
  if (!list.length && !b.change_gate) return null;
  const label: Record<string, string> = {
    brouillon: "brouillon", soumis: "en attente d'avis", approuve: "approuvé", refuse: "refusé", en_cours: "en cours", termine: "terminé",
  };
  return (
    <section className={`dj-change${ready ? " ok" : " wait"}`} role="status">
      <strong>{ready ? t("Changement approuvé") : b.change_gate ? t("Démarrage bloqué : aucun changement approuvé") : t("Changement pas encore approuvé")}</strong>
      {list.map((c) => <span key={c.id}> · {c.ref} {c.title} ({t(label[c.state] ?? c.state)})</span>)}
      {!list.length && <span> · {t("Créez la demande dans l'onglet Changements.")}</span>}
    </section>
  );
}

function Clocks({ b, now }: { b: LiveBoard; now: number }) {
  const p = b.project;
  const at = (d: string | null) => (d ? new Date(d).getTime() : null);
  const start = at(p.window_start), end = at(p.window_end), pnr = at(p.rollback_deadline);
  const hhmm = (d: number) => new Date(d).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
  return (
    <div className="dj-clocks">
      <div className="dj-clock big">
        <span>{t("Heure")}</span>
        <b>{new Date(now).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</b>
      </div>
      {start !== null && (
        <div className="dj-clock">
          <span>{now < start ? t("Début dans") : t("Écoulé depuis le début")}</span>
          <b>{span(now - start)}</b>
          <small>{t("début à {time}", { time: hhmm(start) })}</small>
        </div>
      )}
      {end !== null && (
        <div className={`dj-clock${now > end ? " late" : end - now < 30 * 60_000 ? " warn" : ""}`}>
          <span>{now > end ? t("Fenêtre dépassée de") : t("Fin de fenêtre dans")}</span>
          <b>{span(end - now)}</b>
          <small>{t("fin à {time}", { time: hhmm(end) })}</small>
        </div>
      )}
      {pnr !== null && (
        <div className={`dj-clock${now > pnr ? " late" : pnr - now < 30 * 60_000 ? " warn" : ""}`}>
          <span>{now > pnr ? t("Point de non-retour passé depuis") : t("Point de non-retour dans")}</span>
          <b>{span(pnr - now)}</b>
          <small>{hhmm(pnr)}</small>
        </div>
      )}
      {start === null && end === null && (
        <div className="dj-clock muted">
          <span>{t("Chrono")}</span>
          <b>—</b>
          <small>{t("Réglez les horaires pour afficher le chrono.")}</small>
        </div>
      )}
    </div>
  );
}

function Progress({ b }: { b: LiveBoard }) {
  const tot = b.totals;
  const part = (n: number) => (tot.total ? `${(100 * n) / tot.total}%` : "0");
  return (
    <div className="dj-progress" aria-label={t("Avancement")}>
      <div className="dj-bar" role="progressbar" aria-valuenow={tot.percent} aria-valuemin={0} aria-valuemax={100}>
        <i className="s-termine" style={{ width: part(tot.termine) }} />
        <i className="s-en_cours" style={{ width: part(tot.en_cours) }} />
        <i className="s-bloque" style={{ width: part(tot.bloque) }} />
      </div>
      <div className="dj-counts">
        <b>{tot.percent} %</b>
        <span>{t("{done} terminées sur {total}", { done: tot.termine, total: tot.total })}</span>
        <span><i className="dot s-en_cours" /> {tot.en_cours} {STATUS_LABEL.en_cours.toLowerCase()}</span>
        <span><i className="dot s-bloque" /> {tot.bloque} {STATUS_LABEL.bloque.toLowerCase()}</span>
        <span><i className="dot" /> {tot.a_faire} {STATUS_LABEL.a_faire.toLowerCase()}</span>
      </div>
    </div>
  );
}

type Act = (task: LiveTask, action: LiveAction) => void;

function TaskLine({ task, now, can, act, next = false }: { task: LiveTask; now: number; can: boolean; act: Act; next?: boolean }) {
  const started = task.started_at ? new Date(task.started_at).getTime() : null;
  const waiting = task.waiting_on.length > 0;
  return (
    <div className={`dj-task s-${task.status}`}>
      <div className="dj-task-head">
        <i className={`dot s-${task.status}`} />
        <strong>{task.title}</strong>
        {task.is_key_point && <span className="tag">{t("point clé")}</span>}
      </div>
      {task.phase && <div className="note small">{task.phase}</div>}
      {task.status === "en_cours" && started && <div className="dj-elapsed">{t("en cours depuis {time}", { time: span(now - started) })}</div>}
      {task.status === "bloque" && <div className="dj-reason">{task.blocked_reason || t("Bloquée, sans précision")}</div>}
      {next && waiting && <div className="note small">{t("Attend : {list}", { list: task.waiting_on.join(", ") })}</div>}
      {can && (
        <div className="row dj-actions">
          {next && <button className="btn sm" disabled={waiting} title={waiting ? t("Une tâche dont elle dépend n'est pas terminée") : undefined} onClick={() => act(task, "start")}>{t("Démarrer")}</button>}
          {task.status === "en_cours" && <button className="btn sm" onClick={() => act(task, "done")}>{t("Terminé")}</button>}
          {task.status === "en_cours" && <button className="btn sm danger" onClick={() => act(task, "block")}>{t("Bloqué")}</button>}
          {task.status === "bloque" && <button className="btn sm ghost" onClick={() => act(task, "unblock")}>{t("Débloquer")}</button>}
        </div>
      )}
    </div>
  );
}

function BlockDialog({ task, onCancel, onConfirm, busy }: { task: LiveTask; onCancel: () => void; onConfirm: (reason: string) => void; busy: boolean }) {
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    onConfirm(String(new FormData(e.currentTarget).get("reason") ?? ""));
  }
  return (
    <div className="dj-modal" role="dialog" aria-modal="true" aria-labelledby="dj-block-title">
      <form className="card stackv" onSubmit={submit}>
        <h2 id="dj-block-title">{t("Signaler un blocage")}</h2>
        <p><strong>{task.title}</strong></p>
        <p className="note">{t("Les chefs de projet sont prévenus tout de suite, avec la raison indiquée.")}</p>
        <label>{t("Qu'est-ce qui bloque ?")}
          <textarea name="reason" rows={3} maxLength={1000} autoFocus placeholder={t("Ex. : pas d'accès console au cœur de réseau")} />
        </label>
        <div className="row">
          <button className="btn danger" disabled={busy}>{t("Signaler le blocage")}</button>
          <button type="button" className="btn ghost" onClick={onCancel}>{t("Annuler")}</button>
        </div>
      </form>
    </div>
  );
}

/** Champ datetime-local ↔ ISO : la saisie se fait à l'heure locale du poste. */
const toLocal = (iso: string | null) => {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
};
const fromLocal = (v: FormDataEntryValue | null) => (v ? new Date(String(v)).toISOString() : null);

function WindowDialog({ pid, win, onClose }: { pid: string; win: LiveWindow; onClose: () => void }) {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const startRef = useRef<HTMLInputElement>(null);
  const save = useMutation({
    mutationFn: (body: LiveWindow) => api.setWindow(pid, body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["live", pid] }); onClose(); },
    onError: (e: Error) => setError(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    save.mutate({ window_start: fromLocal(f.get("start")), window_end: fromLocal(f.get("end")), rollback_deadline: fromLocal(f.get("pnr")) });
  }
  return (
    <div className="dj-modal" role="dialog" aria-modal="true" aria-labelledby="dj-win-title">
      <form className="card stackv" onSubmit={submit}>
        <h2 id="dj-win-title">{t("Horaires de l'intervention")}</h2>
        <label>{t("Début")}
          <span className="row">
            <input ref={startRef} name="start" type="datetime-local" defaultValue={toLocal(win.window_start)} />
            <button type="button" className="btn ghost sm" onClick={() => { if (startRef.current) startRef.current.value = toLocal(new Date().toISOString()); }}>{t("Maintenant")}</button>
          </span>
        </label>
        <label>{t("Fin de la fenêtre")}<input name="end" type="datetime-local" defaultValue={toLocal(win.window_end)} /></label>
        <label>{t("Point de non-retour")}<input name="pnr" type="datetime-local" defaultValue={toLocal(win.rollback_deadline)} /></label>
        <p className="note">{t("Passé le point de non-retour, on ne revient plus en arrière : le chrono passe au rouge 30 minutes avant.")}</p>
        {error && <p className="err" role="alert">{error}</p>}
        <div className="row">
          <button className="btn" disabled={save.isPending}>{t("Enregistrer")}</button>
          <button type="button" className="btn ghost" onClick={onClose}>{t("Annuler")}</button>
        </div>
      </form>
    </div>
  );
}

export function DayJ({ projectId, onClose }: { projectId: string; onClose: () => void }) {
  const qc = useQueryClient();
  const root = useRef<HTMLDivElement>(null);
  const board = useQuery({
    queryKey: ["live", projectId],
    queryFn: () => api.live(projectId),
    refetchInterval: REFRESH_MS,
    refetchIntervalInBackground: true,
  });
  const now = useServerClock(board.data?.now);
  const [blocking, setBlocking] = useState<LiveTask | null>(null);
  const [editWindow, setEditWindow] = useState(false);
  const [error, setError] = useState("");
  const [full, setFull] = useState(false);

  const act = useMutation({
    mutationFn: ({ task, action, reason }: { task: LiveTask; action: LiveAction; reason?: string }) =>
      api.liveAction(projectId, task.id, action, reason),
    onSuccess: () => {
      setBlocking(null);
      setError("");
      qc.invalidateQueries({ queryKey: ["live", projectId] });
      qc.invalidateQueries({ queryKey: ["nodes", projectId] });
    },
    onError: (e: Error) => setError(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message),
  });
  const onAct: Act = (task, action) => (action === "block" ? setBlocking(task) : act.mutate({ task, action }));

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (blocking) setBlocking(null);
      else if (editWindow) setEditWindow(false);
      else if (!document.fullscreenElement) onClose();
    };
    const fs = () => setFull(Boolean(document.fullscreenElement));
    window.addEventListener("keydown", key);
    document.addEventListener("fullscreenchange", fs);
    return () => { window.removeEventListener("keydown", key); document.removeEventListener("fullscreenchange", fs); };
  }, [onClose, blocking, editWindow]);

  function toggleFull() {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => undefined);
    else root.current?.requestFullscreen?.().catch(() => undefined);
  }

  const b = board.data;
  return (
    <div className="dayj" ref={root} role="dialog" aria-modal="true" aria-label={t("Mode jour J")}>
      <header className="dj-head">
        <div className="grow">
          <div className="dj-kicker">{t("Jour J")}{b && <> · {b.project.code}</>}</div>
          <h1>{b?.project.title ?? t("Chargement…")}</h1>
        </div>
        {board.isError && <span className="dj-offline" role="status">{t("Connexion perdue, nouvel essai…")}</span>}
        {b?.can_edit && <button className="btn ghost sm" onClick={() => setEditWindow(true)}>{t("Horaires")}</button>}
        <button className="btn ghost sm" onClick={toggleFull}>{full ? t("Quitter le plein écran") : t("Plein écran")}</button>
        <button className="btn ghost sm" onClick={onClose} title={t("Échap pour fermer")}>{t("Fermer")}</button>
      </header>

      {b && (
        <>
          <Clocks b={b} now={now} />
          <Progress b={b} />
          {error && <p className="dj-error" role="alert">{error}</p>}
          <ChangeBanner b={b} />

          {b.blocked.length > 0 && (
            <section className="dj-blocked" aria-live="assertive">
              <h2>{t("Bloqué ({n})", { n: b.blocked.length })}</h2>
              <ul>
                {b.blocked.map((task) => (
                  <li key={task.id}>
                    <div className="grow">
                      <strong>{task.title}</strong>
                      {task.people.length > 0 && <span className="note"> · {task.people.join(", ")}</span>}
                      <div>{task.blocked_reason || t("Bloquée, sans précision")}</div>
                      <small>
                        {task.blocked_by && t("signalé par {who}", { who: task.blocked_by })}
                        {task.blocked_at && <> · {t("depuis {time}", { time: span(now - new Date(task.blocked_at).getTime()) })}</>}
                      </small>
                    </div>
                    {b.can_act && <button className="btn sm" onClick={() => onAct(task, "unblock")}>{t("Débloquer")}</button>}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="dj-main">
            <section className="dj-people" aria-label={t("Qui fait quoi")}>
              {b.people.length === 0 && (
                <p className="dj-empty">{t("Personne n'est encore affecté aux tâches. Affectez les tâches depuis la carte pour voir qui fait quoi.")}</p>
              )}
              {b.people.map((p) => (
                <article key={p.user_id} className="dj-person">
                  <header>
                    <span className="avatar" aria-hidden="true">{initials(p.display_name)}</span>
                    <strong className="grow">{p.display_name}</strong>
                    <span className="dj-score">{p.done}/{p.total}</span>
                  </header>
                  {p.current.map((task) => <TaskLine key={task.id} task={task} now={now} can={b.can_act} act={onAct} />)}
                  {p.current.length === 0 && !p.next && <p className="note">{p.done === p.total ? t("Tout est terminé.") : t("Rien en cours.")}</p>}
                  {p.next && (
                    <div className="dj-next">
                      <span className="note small">{p.current.length ? t("Ensuite") : t("À démarrer")}</span>
                      <TaskLine task={p.next} now={now} can={b.can_act} act={onAct} next />
                    </div>
                  )}
                </article>
              ))}
              {b.unassigned.length > 0 && (
                <article className="dj-person">
                  <header><strong className="grow">{t("Sans intervenant affecté")}</strong></header>
                  {b.unassigned.map((task) => <TaskLine key={task.id} task={task} now={now} can={b.can_act} act={onAct} />)}
                </article>
              )}
            </section>
            <aside className="dj-recent" aria-label={t("Dernières tâches terminées")}>
              <h2>{t("Terminé récemment")}</h2>
              {b.recent.length === 0 && <p className="note">{t("Rien pour l'instant.")}</p>}
              <ol>
                {b.recent.map((task) => (
                  <li key={task.id}>
                    <i className="dot s-termine" />
                    <span className="grow">{task.title}</span>
                    {task.finished_at && <time dateTime={task.finished_at} title={fmtDateTime(task.finished_at)}>
                      {new Date(task.finished_at).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })}
                    </time>}
                  </li>
                ))}
              </ol>
            </aside>
          </div>
        </>
      )}
      {blocking && (
        <BlockDialog task={blocking} busy={act.isPending} onCancel={() => setBlocking(null)}
          onConfirm={(reason) => act.mutate({ task: blocking, action: "block", reason })} />
      )}
      {editWindow && b && <WindowDialog pid={projectId} win={b.project} onClose={() => setEditWindow(false)} />}
    </div>
  );
}
