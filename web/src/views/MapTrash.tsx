import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, TRASH, type TrashedNode } from "../api";
import { locale, t } from "../i18n";
import type { MapActions } from "../mapActions";

const when = (iso: string) => new Date(iso).toLocaleString(locale(), { dateStyle: "short", timeStyle: "short" });

/** Tâches supprimées de la carte : on les remet en place, ou on les efface pour de bon. */
export function MapTrash({ projectId, actions, onClose, onMessage }: {
  projectId: string; actions: MapActions; onClose: () => void; onMessage: (m: string) => void;
}) {
  const qc = useQueryClient();
  const key = ["trash", projectId];
  const list = useQuery({ queryKey: key, queryFn: () => api.trashedNodes(projectId), staleTime: 0 });
  const failed = (e: Error) => onMessage(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message);
  const restore = useMutation({
    mutationFn: (entry: TrashedNode) => actions.restore(entry),
    onSuccess: (notes) => { onMessage(notes.join(" ")); qc.invalidateQueries({ queryKey: key }); },
    onError: failed,
  });
  const purge = useMutation({
    mutationFn: (entry: TrashedNode) => api.purgeNode(projectId, entry.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: failed,
  });
  const rows = list.data ?? [];
  return (
    <div className="trashdlg card stackv" role="dialog" aria-label={t("Corbeille de la carte")}>
      <div className="row between">
        <strong>{t("Corbeille de la carte")}</strong>
        <button className="x" aria-label={t("Fermer")} onClick={onClose}>×</button>
      </div>
      <p className="note small">{t("Les tâches supprimées restent ici {days} jours, avec leurs sous-tâches, check-lists et personnes affectées.", { days: TRASH.days })}</p>
      {list.isPending && <p>{t("Chargement…")}</p>}
      {list.error && <p className="err">{list.error.message}</p>}
      {list.isSuccess && rows.length === 0 && <p className="note">{t("La corbeille est vide.")}</p>}
      {rows.length > 0 && (
        <ul className="trashlist">
          {rows.map((e) => (
            <li key={e.id}>
              <div className="grow">
                <strong>{e.title}</strong>
                {e.count > 1 && <span className="note"> {t("+ {n} sous-tâche(s)", { n: e.count - 1 })}</span>}
                <div className="note small">
                  {t("Supprimée le {date} par {who}", { date: when(e.deleted_at), who: e.deleted_by ?? "?" })}
                  {" · "}{t("effacée le {date}", { date: when(e.purge_at) })}
                </div>
              </div>
              <button className="btn sm" disabled={restore.isPending} onClick={() => restore.mutate(e)}>{t("Restaurer")}</button>
              <button className="btn ghost sm" disabled={purge.isPending}
                onClick={() => { if (confirm(t("Effacer définitivement « {title} » ? Elle ne pourra plus être restaurée.", { title: e.title }))) purge.mutate(e); }}>
                {t("Effacer")}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
