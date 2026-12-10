// « Mes clés d'accès » : connexion sans mot de passe, par le téléphone, Windows Hello, Touch ID
// ou une clé de sécurité. Le serveur ne garde que la clé publique.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, ApiError, SSO } from "../api";
import { fmtDateTime, t } from "../i18n";
import { addPasskey, passkeysSupported } from "../passkeys";

const errText = (e: unknown) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : t("Clé d'accès non créée (annulée ou refusée par l'appareil)."));

export function MyPasskeys() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["passkeys"], queryFn: api.passkeys, enabled: SSO.passkeys });
  const [error, setError] = useState("");
  const refresh = () => { setError(""); void qc.invalidateQueries({ queryKey: ["passkeys"] }); };
  const add = useMutation({ mutationFn: (name: string) => addPasskey(name), onSuccess: refresh, onError: (e) => setError(errText(e)) });
  const drop = useMutation({ mutationFn: api.deletePasskey, onSuccess: refresh, onError: (e) => setError(errText(e)) });
  const rename = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => api.renamePasskey(id, name),
    onSuccess: refresh, onError: (e) => setError(errText(e)),
  });
  if (!SSO.passkeys) return null;

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    add.mutate(String(new FormData(e.currentTarget).get("name") ?? "").trim());
    e.currentTarget.reset();
  }

  return (
    <div className="card stackv">
      <h2>{t("Mes clés d'accès")}</h2>
      <p className="note">
        {t("Une clé d'accès remplace le mot de passe et le code à six chiffres : vous vous connectez avec le déverrouillage de votre appareil (empreinte, visage, code). Elle ne fonctionne que sur ce site, ce qui la rend insensible à l'hameçonnage.")}
      </p>
      {!passkeysSupported() && <p className="note">{t("Ce navigateur ne gère pas les clés d'accès.")}</p>}
      {q.data && q.data.length > 0 && (
        <ul className="plain passkeys">
          {q.data.map((k) => (
            <li key={k.id}>
              <strong>{k.name}</strong>
              <span className="note small">
                {t("ajoutée le {date}", { date: fmtDateTime(k.created_at) })}
                {k.last_used_at ? ` · ${t("utilisée le {date}", { date: fmtDateTime(k.last_used_at) })}` : ""}
              </span>
              <button type="button" className="linkish" onClick={() => {
                const name = window.prompt(t("Nouveau nom de la clé d'accès"), k.name);
                if (name && name.trim()) rename.mutate({ id: k.id, name: name.trim() });
              }}>{t("Renommer")}</button>
              <button type="button" className="linkish" disabled={drop.isPending} onClick={() => {
                if (window.confirm(t("Retirer la clé « {name} » ? Elle ne permettra plus de se connecter.", { name: k.name }))) drop.mutate(k.id);
              }}>{t("Retirer")}</button>
            </li>
          ))}
        </ul>
      )}
      {q.data && q.data.length === 0 && <p className="note">{t("Aucune clé d'accès pour l'instant.")}</p>}
      {passkeysSupported() && (
        <form className="row" onSubmit={submit}>
          <label>{t("Nom de la clé (facultatif)")}<input name="name" maxLength={80} placeholder={t("ex. : téléphone, portable du bureau")} /></label>
          <button className="btn" disabled={add.isPending}>{add.isPending ? t("En attente de l'appareil…") : t("Ajouter une clé d'accès")}</button>
        </form>
      )}
      {error && <p className="err" role="alert">{error}</p>}
    </div>
  );
}
