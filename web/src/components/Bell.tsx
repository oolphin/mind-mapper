// Cloche des notifications : toujours disponible, même sans mail ni Teams configurés.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";
import { api, type AppNotification } from "../api";
import { fmtDateTime, t } from "../i18n";
import { Popover } from "./Popover";

const ICON: Record<AppNotification["event"], string> = {
  assigned: "＋", dependency_done: "✓", blocked: "!", acceptance: "✎", mention: "@", comment: "”", report: "≡", security: "⚠", change: "⇄", test: "•",
};

export function Bell({ onOpenProject }: { onOpenProject: (projectId: string) => void }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => setOpen(false), []);
  const inbox = useQuery({ queryKey: ["notifications"], queryFn: api.notifications, refetchInterval: 30_000 });
  const refresh = () => qc.invalidateQueries({ queryKey: ["notifications"] });
  const read = useMutation({ mutationFn: (ids: string[]) => api.markRead(ids), onSuccess: refresh });
  const clear = useMutation({ mutationFn: api.clearNotifications, onSuccess: refresh });

  const unread = inbox.data?.unread ?? 0;
  const items = inbox.data?.items ?? [];
  function pick(n: AppNotification) {
    if (!n.read) read.mutate([n.id]);
    if (n.project_id) onOpenProject(n.project_id);
    setOpen(false);
  }

  return (
    <div className="bell">
      <button ref={btn} className="btn ghost sm bell-btn" aria-expanded={open} aria-haspopup="dialog"
        aria-label={unread ? t("Notifications, {n} non lues", { n: unread }) : t("Notifications")}
        onClick={() => setOpen((o) => !o)}>
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <path fill="currentColor" d="M12 22a2.5 2.5 0 0 0 2.45-2h-4.9A2.5 2.5 0 0 0 12 22Zm7-6V11a7 7 0 0 0-5.5-6.84V3.5a1.5 1.5 0 0 0-3 0v.66A7 7 0 0 0 5 11v5l-2 2v1h18v-1l-2-2Z" />
        </svg>
        {unread > 0 && <span className="bell-count">{unread > 99 ? "99+" : unread}</span>}
      </button>
      {open && btn.current && (
        // Popover garde la liste entière à l'écran, quelle que soit la place de la cloche.
        <Popover anchor={btn.current} onClose={close} label={t("Notifications")} align="end" className="bell-pop">
          <div className="row between">
            <strong>{t("Notifications")}</strong>
            <span className="row">
              {unread > 0 && <button className="linkbtn" onClick={() => read.mutate([])}>{t("Tout marquer comme lu")}</button>}
              {items.length > 0 && <button className="linkbtn" onClick={() => clear.mutate()}>{t("Vider")}</button>}
            </span>
          </div>
          {items.length === 0 && <p className="note">{t("Aucune notification. Vous serez prévenu ici quand on vous confie une tâche, quand une tâche dont vous dépendez est terminée, ou quand une tâche est bloquée.")}</p>}
          <ul>
            {items.map((n) => (
              <li key={n.id}>
                <button className={`bell-item e-${n.event}${n.read ? "" : " unread"}`} onClick={() => pick(n)}>
                  <span className="bell-ico" aria-hidden="true">{ICON[n.event] ?? "•"}</span>
                  <span className="grow">
                    <strong>{n.title}</strong>
                    {n.body && <span className="note small">{n.body}</span>}
                    <span className="note small">{n.project_code && <>{n.project_code} · </>}{fmtDateTime(n.created_at, { dateStyle: "short", timeStyle: "short" })}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Popover>
      )}
    </div>
  );
}
