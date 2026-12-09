// Réglages de notification de la personne connectée (onglet « Mon compte »).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, ApiError, type NotifyEvent, type NotifySettings as Settings, type NotifyTestResult } from "../api";
import { t } from "../i18n";

const EVENTS: { key: NotifyEvent; label: string }[] = [
  { key: "assigned", label: "Quand on me confie une tâche" },
  { key: "dependency_done", label: "Quand une tâche dont la mienne dépend est terminée" },
  { key: "blocked", label: "Quand une tâche est signalée bloquée (chefs de projet et responsables)" },
  { key: "acceptance", label: "Recette : quand on me demande de valider, et quand ma recette est tranchée" },
  { key: "change", label: "Changements : quand on attend mon avis, et quand ma demande est approuvée ou refusée" },
  { key: "mention", label: "Quand quelqu'un me cite (@) dans un commentaire" },
  { key: "comment", label: "Quand on commente une tâche qui m'est confiée" },
  { key: "security", label: "Sécurité : quand mon compte se connecte depuis une adresse inhabituelle" },
];
const CHANNEL: Record<NotifyTestResult["channel"], string> = {
  app: "Dans l'application", email: "Mail", teams: "Teams", webhook: "Webhook",
};

export function NotifySettings() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notify-settings"], queryFn: api.notifySettings });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [results, setResults] = useState<NotifyTestResult[] | null>(null);
  const fail = (e: Error) => setMsg({ ok: false, text: e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message });
  const save = useMutation({
    mutationFn: api.saveNotifySettings,
    onSuccess: (data) => { qc.setQueryData(["notify-settings"], data); setMsg({ ok: true, text: t("Réglages enregistrés.") }); },
    onError: fail,
  });
  const test = useMutation({
    mutationFn: api.testNotify,
    onSuccess: (r) => { setResults(r); qc.invalidateQueries({ queryKey: ["notifications"] }); },
    onError: fail,
  });

  if (!q.data) return <section className="login card"><p>{t("Chargement…")}</p></section>;
  const s = q.data;
  const av = s.available ?? { email: false, teams: false, webhook: false, allow_private: false };
  const external = av.email || av.teams || av.webhook;

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body: Settings = {
      email: f.get("email") === "on",
      teams_url: String(f.get("teams_url") ?? s.teams_url ?? "").trim() || null,
      webhook_url: String(f.get("webhook_url") ?? s.webhook_url ?? "").trim() || null,
      events: Object.fromEntries(EVENTS.map((ev) => [ev.key, f.get(ev.key) === "on"])) as Settings["events"],
    };
    setResults(null);
    save.mutate(body);
  }

  return (
    <form className="login card" onSubmit={submit}>
      <h2>{t("Notifications")}</h2>
      <p className="note">{t("La cloche en haut de l'écran reçoit toujours vos notifications. Choisissez ce qui vous intéresse et, si l'administrateur les a ouverts, les autres canaux.")}</p>
      <fieldset className="stackv">
        <legend>{t("Me prévenir")}</legend>
        {EVENTS.map((ev) => (
          <label key={ev.key} className="chk"><input type="checkbox" name={ev.key} defaultChecked={s.events[ev.key] ?? true} /> {t(ev.label)}</label>
        ))}
      </fieldset>
      <fieldset className="stackv">
        <legend>{t("Canaux")}</legend>
        {!external && <p className="note">{t("Seule la cloche est active : l'administrateur n'a ouvert ni le mail, ni Teams, ni les webhooks.")}</p>}
        {av.email && (
          s.address
            ? <label className="chk"><input type="checkbox" name="email" defaultChecked={s.email} /> {t("Par mail à {address}", { address: s.address })}</label>
            : <p className="note">{t("Pas d'adresse mail sur votre compte : demandez à l'administrateur d'en ajouter une.")}</p>
        )}
        {!av.email && <input type="hidden" name="email" value={s.email ? "on" : ""} />}
        {av.teams && (
          <label>{t("Teams : adresse du webhook de votre canal")}
            <input name="teams_url" type="url" defaultValue={s.teams_url ?? ""} placeholder="https://…" />
            <span className="note small">{t("Dans Teams : Flux de travail, « Publier dans un canal lorsqu'une requête webhook est reçue », puis copiez l'adresse.")}</span>
          </label>
        )}
        {av.webhook && (
          <label>{t("Webhook (n8n, Node-RED, Mattermost, Slack…)")}
            <input name="webhook_url" type="url" defaultValue={s.webhook_url ?? ""} placeholder="https://…" />
            <span className="note small">
              {av.allow_private
                ? t("Reçoit un JSON en POST. Les adresses du réseau local sont autorisées par l'administrateur.")
                : t("Reçoit un JSON en POST. Adresse publique en HTTPS uniquement.")}
            </span>
          </label>
        )}
      </fieldset>
      {msg && <p className={msg.ok ? "ok" : "err"} role="status">{msg.text}</p>}
      {results && (
        <ul className="checks">
          {results.map((r) => (
            <li key={r.channel} className={r.ok ? "ok" : "err"}>
              {t(CHANNEL[r.channel])} : {r.ok ? t("envoyé") : t("échec ({error})", { error: r.error ?? "?" })}
            </li>
          ))}
        </ul>
      )}
      <div className="row">
        <button className="btn" disabled={save.isPending}>{t("Enregistrer")}</button>
        <button type="button" className="btn ghost" disabled={test.isPending} onClick={() => { setMsg(null); test.mutate(); }}>
          {test.isPending ? t("Envoi…") : t("Envoyer un essai")}
        </button>
      </div>
    </form>
  );
}
