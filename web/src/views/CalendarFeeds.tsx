// Abonnements d'agenda (onglet « Mon compte ») : mes tâches ou une intervention dans Outlook, Google, Thunderbird…
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, ApiError, type CalendarFeedCreated, type CalendarOptions } from "../api";
import { feedUrls } from "../collab";
import { fmtDateTime, t } from "../i18n";
import { Icon } from "../components/Icon";

const why = (e: unknown) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : e instanceof Error ? e.message : String(e));
const ALARMS = [0, 10, 15, 30, 60, 120, 1440];

function Copy({ value, label }: { value: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <div className="feedurl">
      <input readOnly value={value} aria-label={label} onFocus={(e) => e.currentTarget.select()} />
      <button type="button" className="btn ghost sm" onClick={async () => {
        try { await navigator.clipboard.writeText(value); setDone(true); window.setTimeout(() => setDone(false), 2000); } catch { /* copie refusée : l'adresse reste sélectionnable */ }
      }}>{done ? t("Copié") : t("Copier")}</button>
    </div>
  );
}

/** Adresse fraîchement créée : montrée une seule fois, avec les liens d'abonnement en un clic. */
function Fresh({ feed, publicUrl, onClose }: { feed: CalendarFeedCreated; publicUrl: string; onClose: () => void }) {
  const u = feedUrls(feed.path, location.origin, publicUrl);
  return (
    <div className="card stackv" role="status">
      <strong>{t("Adresse de l'abonnement « {name} »", { name: feed.name })}</strong>
      <p className="note">{t("Copiez-la maintenant : elle ne sera plus affichée. Quiconque la connaît voit ces tâches ; en cas de doute, renouvelez-la.")}</p>
      <Copy value={u.https} label={t("Adresse de l'agenda")} />
      <div className="row">
        <a className="btn ghost sm" href={u.webcal}>{t("Ouvrir dans mon agenda (Outlook, Apple, Thunderbird)")}</a>
        <a className="btn ghost sm" href={u.google} target="_blank" rel="noopener noreferrer">{t("Ajouter à Google Agenda")}</a>
      </div>
      <p className="note small">
        {t("Outlook sur le web : Agenda, Ajouter un calendrier, S'abonner à partir du web, puis collez l'adresse. Google Agenda et Outlook en ligne doivent pouvoir joindre ce serveur depuis Internet.")}
      </p>
      <div><button className="btn sm" onClick={onClose}>{t("C'est noté")}</button></div>
    </div>
  );
}

export function CalendarFeeds() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["calendars"], queryFn: api.calendars });
  const [fresh, setFresh] = useState<CalendarFeedCreated | null>(null);
  const [scope, setScope] = useState<"mine" | "project">("mine");
  const [msg, setMsg] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["calendars"] });
  const create = useMutation({ mutationFn: api.createCalendar, onSuccess: (f) => { setFresh(f); refresh(); }, onError: (e) => setMsg(why(e)) });
  const renew = useMutation({ mutationFn: api.renewCalendar, onSuccess: (f) => { setFresh(f); refresh(); }, onError: (e) => setMsg(why(e)) });
  const drop = useMutation({ mutationFn: api.deleteCalendar, onSuccess: refresh, onError: (e) => setMsg(why(e)) });

  if (!q.data) return <section className="card calcard"><p>{t("Chargement…")}</p></section>;
  const d = q.data;

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const options: CalendarOptions = {
      tasks: f.get("tasks") === "on", milestones: f.get("milestones") === "on", done: f.get("done") === "on",
      window: f.get("window") === "on", alarm: Number(f.get("alarm") || 0),
    };
    const project = String(f.get("project") || "");
    const code = d.projects.find((p) => p.id === project)?.code;
    const name = String(f.get("name") || "").trim() || (scope === "mine" ? t("Mes tâches") : code ?? t("Intervention"));
    setMsg("");
    create.mutate({ name, scope, project_id: scope === "project" ? project : null, options });
    e.currentTarget.reset();
  }

  return (
    <section className="card stackv calcard" aria-label={t("Agenda")}>
      <h2 className="withicon"><Icon name="calendar" size={20} /> {t("Agenda")}</h2>
      <p className="note">{t("Abonnez votre agenda (Outlook, Google Agenda, Thunderbird, iPhone…) à vos tâches ou à une intervention : il se met à jour tout seul, environ toutes les heures.")}</p>
      {fresh && <Fresh feed={fresh} publicUrl={d.public_url} onClose={() => setFresh(null)} />}
      {d.items.length > 0 && (
        <ul className="feeds">
          {d.items.map((f) => (
            <li key={f.id}>
              <div className="row between">
                <strong>{f.name}</strong>
                <span className="note small">{f.scope === "mine" ? t("Mes tâches") : t("Intervention {code}", { code: f.project_code ?? "?" })}</span>
              </div>
              <span className="note small">
                {f.last_used_at
                  ? t("Lu par un agenda le {at}", { at: fmtDateTime(f.last_used_at, { dateStyle: "short", timeStyle: "short" }) })
                  : t("Pas encore lu par un agenda")}
                {f.options.alarm > 0 && <> · {t("rappel {n} min avant", { n: f.options.alarm })}</>}
              </span>
              <div className="row">
                <button className="btn ghost sm" disabled={renew.isPending}
                  title={t("Nouvelle adresse : l'ancienne cesse aussitôt de marcher")}
                  onClick={() => { if (window.confirm(t("Renouveler l'adresse ? L'ancienne ne marchera plus : il faudra mettre la nouvelle dans votre agenda."))) renew.mutate(f.id); }}>
                  {t("Renouveler l'adresse")}
                </button>
                <button className="btn ghost sm" disabled={drop.isPending}
                  onClick={() => { if (window.confirm(t("Révoquer « {name} » ? L'agenda abonné ne recevra plus rien.", { name: f.name }))) drop.mutate(f.id); }}>
                  {t("Révoquer")}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <form className="stackv" onSubmit={submit}>
        <fieldset className="stackv">
          <legend>{t("Nouvel abonnement")}</legend>
          <div className="row">
            <label className="inline"><input type="radio" name="scope" checked={scope === "mine"} onChange={() => setScope("mine")} /> {t("Mes tâches, toutes interventions")}</label>
            <label className="inline"><input type="radio" name="scope" checked={scope === "project"} onChange={() => setScope("project")} disabled={!d.projects.length} /> {t("Toute une intervention")}</label>
          </div>
          {scope === "project" && (
            <label>{t("Intervention")}
              <select name="project" required>
                {d.projects.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.title}</option>)}
              </select>
            </label>
          )}
          <label>{t("Nom (pour vous y retrouver)")}<input name="name" maxLength={80} placeholder={scope === "mine" ? t("Mes tâches") : t("Bascule de Lyon")} /></label>
          <div className="checkgrid">
            <label><input type="checkbox" name="tasks" defaultChecked /> {t("Tâches")}</label>
            <label><input type="checkbox" name="milestones" defaultChecked /> {t("Jalons")}</label>
            <label><input type="checkbox" name="done" defaultChecked /> {t("Tâches terminées")}</label>
            {scope === "project" && <label><input type="checkbox" name="window" defaultChecked /> {t("Fenêtre d'intervention")}</label>}
          </div>
          <label>{t("Rappel")}
            <select name="alarm" defaultValue={0}>
              {ALARMS.map((a) => <option key={a} value={a}>{a === 0 ? t("Aucun") : a < 60 ? t("{n} min avant", { n: a }) : a < 1440 ? t("{n} h avant", { n: a / 60 }) : t("La veille")}</option>)}
            </select>
          </label>
          <p className="note small">{t("Une tâche apparaît à ses dates de la chronologie (ou à son échéance). Une tâche sans aucune date n'apparaît pas.")}</p>
        </fieldset>
        {msg && <p className="err" role="alert">{msg}</p>}
        <div><button className="btn" disabled={create.isPending}>{t("Créer l'abonnement")}</button></div>
      </form>
    </section>
  );
}
