import { useEffect } from "react";
import { t } from "../i18n";

/** Bandeau affiché juste après une suppression, avec un bouton pour revenir en arrière. */
export function UndoToast({ message, onUndo, onClose, seconds = 10 }: {
  message: string; onUndo: () => void; onClose: () => void; seconds?: number;
}) {
  useEffect(() => {
    const timer = window.setTimeout(onClose, seconds * 1000);
    return () => window.clearTimeout(timer);
  }, [message, onClose, seconds]);
  return (
    <div className="undotoast" role="status" aria-live="polite">
      <span>{message}</span>
      <button className="btn sm" onClick={() => { onUndo(); onClose(); }}>{t("↶ Annuler")}</button>
      <button className="x" aria-label={t("Fermer")} onClick={onClose}>×</button>
    </div>
  );
}
