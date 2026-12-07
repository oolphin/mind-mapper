import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, KIND_LABEL, TRASH, type TrashedProject } from "../api";
import { locale, t } from "../i18n";

const day = (iso: string) => new Date(iso).toLocaleDateString(locale(), { dateStyle: "medium" });
const when = (iso: string) => new Date(iso).toLocaleString(locale(), { dateStyle: "short", timeStyle: "short" });

/** Interventions supprimées : l'administrateur et les chefs de projet peuvent les restaurer. */
export function Trash({ onRestored }: { onRestored: (id: string) => void }) {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["projects-trash"], queryFn: api.trashedProjects, staleTime: 0 });
  const [message, setMessage] = useState("");
  const failed = (e: Error) => setMessage(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message);
  const restore = useMutation({
    mutationFn: (p: TrashedProject) => api.restoreProject(p.id),
    onSuccess: async (_, p) => {
      await qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["projects-trash"] });
      onRestored(p.id);
    },
    onError: failed,
  });
  const purge = useMutation({
    mutationFn: ({ p, code }: { p: TrashedProject; code: string }) => api.purgeProject(p.id, code),
    onSuccess: () => { setMessage(""); qc.invalidateQueries({ queryKey: ["projects-trash"] }); },
    onError: failed,
  });
  function askPurge(p: TrashedProject) {
    const code = window.prompt(t("Effacer définitivement « {title} » ? Cette fois, il n'y a plus de retour possible.\n\nSaisissez le code {code} pour confirmer :", { title: p.title, code: p.code }));
    if (code !== null) purge.mutate({ p, code: code.trim() });
  }

  const rows = list.data ?? [];
  return (
    <section className="stackv">
      <p className="note">
        {t("Une intervention supprimée reste ici {days} jours avant d'être effacée pour de bon. Pendant ce temps, l'administrateur ou un chef de projet de l'intervention peut la restaurer telle qu'elle était.", { days: TRASH.days })}
      </p>
      {message && <p className="err" role="alert">{message}</p>}
      {list.isPending && <p>{t("Chargement…")}</p>}
      {list.error && <p className="err">{list.error.message}</p>}
      {list.isSuccess && rows.length === 0 && <div className="card"><p className="note">{t("La corbeille est vide.")}</p></div>}
      {rows.length > 0 && (
        <div className="card scroll">
          <table>
            <thead>
              <tr><th>{t("Code")}</th><th>{t("Intervention")}</th><th>{t("Supprimée")}</th><th>{t("Effacée le")}</th><th></th></tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <td className="mono">{p.code}</td>
                  <td>{p.title}<div className="note small">{KIND_LABEL[p.kind] ?? p.kind}</div></td>
                  <td>{when(p.deleted_at)}<div className="note small">{p.deleted_by ?? "?"}</div></td>
                  <td>{day(p.purge_at)}</td>
                  <td className="actions">
                    <button className="btn sm" disabled={restore.isPending} onClick={() => restore.mutate(p)}>{t("Restaurer")}</button>
                    <button className="btn danger sm" disabled={purge.isPending} onClick={() => askPurge(p)}>{t("Effacer")}</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
