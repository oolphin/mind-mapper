// Pastille de statut cliquable, avec le même menu que sur les tuiles de la carte.
// Sans le droit de suivre l'avancement, c'est une simple pastille.
import { type MouseEvent, useCallback, useState } from "react";
import { STATUS_LABEL, type Status } from "../api";
import { t } from "../i18n";
import { StatusMenu } from "./StatusMenu";

export function StatusButton({ status, title, canStatus, onPick, withLabel = false }: {
  status: Status; title: string; canStatus: boolean; onPick: (s: Status) => void; withLabel?: boolean;
}) {
  const [at, setAt] = useState<HTMLElement | null>(null);
  const close = useCallback(() => setAt(null), []);
  const label = STATUS_LABEL[status];
  if (!canStatus) {
    return (
      <span className={`stbtn ro s-${status}`} title={label}>
        <i className={`dot s-${status}`} aria-label={label} />{withLabel && <span>{label}</span>}
      </span>
    );
  }
  const tip = t("Changer le statut (actuellement « {status} »)", { status: label });
  const open = (e: MouseEvent<HTMLButtonElement>) => {
    e.stopPropagation();
    const el = e.currentTarget;
    setAt((cur) => (cur === el ? null : el));
  };
  return (
    <>
      <button type="button" className={`stbtn s-${status}`} aria-haspopup="menu" aria-expanded={at !== null}
        aria-label={`${title} : ${tip}`} title={tip} onClick={open}>
        <i className={`dot s-${status}`} aria-hidden="true" />{withLabel && <span>{label}</span>}
      </button>
      {at && <StatusMenu anchor={at} current={status} title={title} onClose={close} onPick={onPick} />}
    </>
  );
}
