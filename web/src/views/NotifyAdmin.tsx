// Onglet administrateur « Notifications » : canaux externes ouverts aux utilisateurs et serveur mail.
// Tout est désactivé par défaut : l'application marche hors ligne, avec la seule cloche.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, ApiError, type NotifyAdmin as Config, type NotifyTestResult } from "../api";
import { t } from "../i18n";

export function NotifyAdmin() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notify-admin"], queryFn: api.notifyAdmin });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [test, setTest] = useState<NotifyTestResult | null>(null);
  const fail = (e: Error) => setMsg({ ok: false, text: e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message });
  const save = useMutation({
    mutationFn: api.saveNotifyAdmin,
    onSuccess: (data) => {
      qc.setQueryData(["notify-admin"], data);
      qc.invalidateQueries({ queryKey: ["notify-settings"] });
      setMsg({ ok: true, text: t("Réglages enregistrés.") });
    },
    onError: fail,
  });
  const mail = useMutation({ mutationFn: api.testMail, onSuccess: setTest, onError: fail });

  if (!q.data) return <section className="card"><p>{t("Chargement…")}</p></section>;
  const c = q.data;

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const password = String(f.get("password") ?? "");
    const body: Config = {
      email: f.get("email") === "on",
      teams: f.get("teams") === "on",
      webhook: f.get("webhook") === "on",
      allow_private: f.get("allow_private") === "on",
      report_external: f.get("report_external") === "on",
      public_url: String(f.get("public_url") ?? "").trim().replace(/\/+$/, ""),
      smtp: {
        host: String(f.get("host") ?? "").trim(),
        port: Number(f.get("port") || 587),
        security: String(f.get("security")) as Config["smtp"]["security"],
        username: String(f.get("username") ?? "").trim(),
        sender: String(f.get("sender") ?? "").trim(),
        // Champ vide : on garde le mot de passe enregistré. Case cochée : on l'efface.
        password: f.get("clear_password") === "on" ? "" : password || null,
      },
    };
    setTest(null);
    save.mutate(body);
  }

  function sendTest(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setTest(null);
    mail.mutate(String(new FormData(e.currentTarget).get("to") ?? ""));
  }

  return (
    <div className="stackv">
      <form className="card stackv narrow" onSubmit={submit}>
        <h2>{t("Notifications")}</h2>
        <p className="note">{t("La cloche de l'application marche toujours, sans rien configurer. Ouvrez ici les canaux externes : chaque personne choisit ensuite ce qu'elle reçoit depuis son compte.")}</p>
        <fieldset className="stackv">
          <legend>{t("Canaux ouverts")}</legend>
          <label className="chk"><input type="checkbox" name="email" defaultChecked={c.email} /> {t("Mail (serveur SMTP ci-dessous)")}</label>
          <label className="chk"><input type="checkbox" name="teams" defaultChecked={c.teams} /> {t("Microsoft Teams (webhook de flux de travail)")}</label>
          <label className="chk"><input type="checkbox" name="webhook" defaultChecked={c.webhook} /> {t("Webhook générique (JSON en POST)")}</label>
          <label className="chk"><input type="checkbox" name="allow_private" defaultChecked={c.allow_private} /> {t("Autoriser les webhooks vers le réseau local (10.x, 192.168.x…)")}</label>
          <p className="note small">{t("Les adresses du serveur lui-même (127.0.0.1, localhost) restent toujours refusées.")}</p>
          <label className="chk"><input type="checkbox" name="report_external" defaultChecked={!!c.report_external} /> {t("Rapports planifiés : permettre l'envoi à des adresses sans compte (client, direction)")}</label>
        </fieldset>
        <label>{t("Adresse de l'application dans les messages")}
          <input name="public_url" type="url" defaultValue={c.public_url} placeholder={`https://${location.host}`} />
          <span className="note small">{t("Facultatif : sert au lien « Ouvrir » des mails et des cartes Teams, et aux adresses des abonnements d'agenda.")}</span>
        </label>
        <fieldset className="stackv">
          <legend>{t("Serveur mail (SMTP)")}</legend>
          <div className="row">
            <label className="grow">{t("Serveur")}<input name="host" defaultValue={c.smtp.host} placeholder="smtp.exemple.fr" /></label>
            <label>{t("Port")}<input name="port" type="number" min={1} max={65535} defaultValue={c.smtp.port} /></label>
          </div>
          <label>{t("Chiffrement")}
            <select name="security" defaultValue={c.smtp.security}>
              <option value="starttls">{t("STARTTLS (port 587)")}</option>
              <option value="ssl">{t("TLS direct (port 465)")}</option>
              <option value="none">{t("Aucun (relais interne uniquement)")}</option>
            </select>
          </label>
          <label>{t("Adresse d'expédition")}<input name="sender" type="email" defaultValue={c.smtp.sender} placeholder="mind-mapper@exemple.fr" /></label>
          <label>{t("Identifiant (vide si le relais n'en demande pas)")}<input name="username" defaultValue={c.smtp.username} autoComplete="off" /></label>
          <label>{t("Mot de passe")}
            <input name="password" type="password" autoComplete="new-password"
              placeholder={c.smtp.has_password ? t("enregistré, laissez vide pour le garder") : ""} />
          </label>
          {c.smtp.has_password && <label className="chk"><input type="checkbox" name="clear_password" /> {t("Effacer le mot de passe enregistré")}</label>}
        </fieldset>
        {msg && <p className={msg.ok ? "ok" : "err"} role="status">{msg.text}</p>}
        <div className="row"><button className="btn" disabled={save.isPending}>{t("Enregistrer")}</button></div>
      </form>
      <form className="card stackv narrow" onSubmit={sendTest}>
        <h2>{t("Tester le mail")}</h2>
        <p className="note">{t("Envoie un message avec les réglages enregistrés, même si le canal mail n'est pas encore ouvert.")}</p>
        <label>{t("Destinataire")}<input name="to" type="email" required /></label>
        {test && <p className={test.ok ? "ok" : "err"} role="status">{test.ok ? t("Mail envoyé.") : t("Échec : {error}", { error: test.error ?? "?" })}</p>}
        <div className="row"><button className="btn ghost" disabled={mail.isPending}>{mail.isPending ? t("Envoi…") : t("Envoyer un mail d'essai")}</button></div>
      </form>
    </div>
  );
}
