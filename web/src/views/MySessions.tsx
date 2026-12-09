// « Mes sessions » : les appareils connectés au compte, pour fermer ceux qu'on ne reconnaît pas.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { fmtDateTime, t } from "../i18n";

/** Nom lisible du navigateur et du système, tiré de l'en-tête User-Agent. */
export function browserName(ua: string | null): string {
  if (!ua) return t("Navigateur inconnu");
  const browser =
    /Edg\//.test(ua) ? "Edge" : /OPR\//.test(ua) ? "Opera" : /Firefox\//.test(ua) ? "Firefox"
      : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : /curl|python|httpx/i.test(ua) ? t("Script") : t("Navigateur");
  const os =
    /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS"
      : /Mac OS X/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${browser} · ${os}` : browser;
}

export function MySessions() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["my-sessions"], queryFn: api.mySessions });
  const [error, setError] = useState("");
  const close = useMutation({
    mutationFn: api.closeSession,
    onSuccess: () => { setError(""); qc.invalidateQueries({ queryKey: ["my-sessions"] }); },
    onError: (e: Error) => setError(e.message),
  });
  const others = (q.data ?? []).filter((s) => !s.current).length;

  return (
    <div className="card stackv">
      <h2>{t("Mes sessions")}</h2>
      <p className="note">
        {t("Chaque appareil connecté à votre compte. Si vous n'en reconnaissez pas un, fermez-le et changez votre mot de passe.")}
      </p>
      {q.isPending && <p>{t("Chargement…")}</p>}
      {q.error && <p className="err">{q.error.message}</p>}
      {q.data && (
        <div className="scroll">
          <table>
            <thead>
              <tr><th>{t("Appareil")}</th><th>{t("Adresse")}</th><th>{t("Ouverte le")}</th><th>{t("Dernière activité")}</th><th /></tr>
            </thead>
            <tbody>
              {q.data.map((s) => (
                <tr key={s.id}>
                  <td title={s.user_agent ?? ""}>{browserName(s.user_agent)}</td>
                  <td><code>{s.ip ?? "—"}</code></td>
                  <td>{fmtDateTime(s.created_at)}</td>
                  <td>{s.last_seen_at ? fmtDateTime(s.last_seen_at) : "—"}</td>
                  <td>
                    {s.current
                      ? <span className="ok">{t("Cette session")}</span>
                      : (
                        <button className="btn ghost sm" disabled={close.isPending} onClick={() => close.mutate(s.id)}>
                          {t("Fermer")}
                        </button>
                      )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {error && <p className="err" role="alert">{error}</p>}
      <div>
        <button className="btn ghost" disabled={others === 0 || close.isPending} onClick={() => close.mutate("others")}>
          {t("Fermer toutes les autres sessions")}
        </button>
      </div>
    </div>
  );
}
