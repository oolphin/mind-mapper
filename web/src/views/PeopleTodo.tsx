import { useState } from "react";
import { STATUS_LABEL } from "../api";
import { initials } from "../components/ModeSwitch";
import { ProgressRing } from "../components/ProgressRing";
import { fmtDate, t } from "../i18n";
import type { PersonWork } from "../progress";

/** Valeur du filtre de la carte : une personne, les tâches sans personne, ou rien. */
export type Focus = string | null;
export const NOBODY = "__personne";

const SHOWN_ITEMS = 4;

/**
 * Ce qui reste à faire, personne par personne : ses tâches ouvertes et les points de
 * check-list qui n'ont pas été cochés. Un clic sur une tâche la montre sur la carte.
 */
export function PeopleTodo({ work, nameOf, focus, onFocus, onPick, onClose }: {
  work: PersonWork[]; nameOf: (id: string) => string; focus: Focus;
  onFocus: (f: Focus) => void; onPick: (nodeId: string) => void; onClose: () => void;
}) {
  const [hideIdle, setHideIdle] = useState(true);
  const [open, setOpen] = useState<Set<string>>(() => new Set(focus ? [focus] : []));
  const rows = work.filter((w) => !hideIdle || w.tasksOpen > 0);
  const toggle = (k: string) => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });

  return (
    <div className="trashdlg todo card stackv" role="dialog" aria-label={t("À faire par intervenant")}>
      <div className="row between">
        <strong>{t("À faire par intervenant")}</strong>
        <button className="link" onClick={onClose}>{t("Fermer")}</button>
      </div>
      <label className="inline note">
        <input type="checkbox" checked={hideIdle} onChange={(e) => setHideIdle(e.target.checked)} />
        {t("Masquer les intervenants qui ont tout fini")}
      </label>
      {rows.length === 0 && <p className="note">{t("Personne n'a de tâche ouverte. Affectez des personnes aux tâches pour les retrouver ici.")}</p>}
      <ul className="people">
        {rows.map((w) => {
          const key = w.id ?? NOBODY;
          const name = w.id ? nameOf(w.id) : t("Sans intervenant");
          const expanded = open.has(key);
          const filtered = focus === key;
          return (
            <li key={key} className={filtered ? "on" : ""}>
              <div className="who-row">
                <span className={`avatar${w.id ? "" : " none"}`} aria-hidden>{w.id ? initials(name) : "?"}</span>
                <button className="who-name" aria-expanded={expanded} onClick={() => toggle(key)}>
                  <b>{name}</b>
                  <small>
                    {w.tasksOpen
                      ? t("{open} tâche(s) restante(s) sur {total}", { open: w.tasksOpen, total: w.tasksTotal })
                      : t("Tout est fait")}
                    {w.todo.some((x) => x.late) && <em className="late">{t(" · en retard")}</em>}
                  </small>
                </button>
                <ProgressRing pct={w.pct} state={w.pct >= 100 ? "termine" : w.pct > 0 ? "en_cours" : "a_faire"}
                  size={38} label={t("{name} : {pct} % fait", { name, pct: w.pct })} />
                <button className={`btn ghost small${filtered ? " on" : ""}`} aria-pressed={filtered}
                  onClick={() => onFocus(filtered ? null : key)}
                  title={filtered ? t("Revoir toute la carte") : t("Ne mettre en avant que les tâches de {name}", { name })}>
                  {filtered ? t("Tout voir") : t("Sur la carte")}
                </button>
              </div>
              {expanded && (
                <ol className="todos">
                  {w.todo.length === 0 && <li className="note">{t("Rien à faire.")}</li>}
                  {w.todo.map((x) => (
                    <li key={x.id} className={`s-${x.status}`}>
                      <button className="linkish" onClick={() => onPick(x.id)} title={t("Montrer sur la carte")}>
                        {x.lead && "★ "}{x.title}
                      </button>
                      <span className="tags">
                        <span className={`tag s-${x.status}`}>{STATUS_LABEL[x.status]}</span>
                        <span className="tag">{t("{pct} %", { pct: x.pct })}</span>
                        {x.due_at && <span className={`tag${x.late ? " late" : ""}`}>{x.late ? t("en retard depuis le {date}", { date: fmtDate(x.due_at) }) : t("pour le {date}", { date: fmtDate(x.due_at) })}</span>}
                      </span>
                      {x.remaining.length > 0 && (
                        <ul className="left">
                          {x.remaining.slice(0, SHOWN_ITEMS).map((r, i) => (
                            <li key={i}>☐ {r.label}{r.blocking && <i className="blocking">{t("bloquant")}</i>}</li>
                          ))}
                          {x.remaining.length > SHOWN_ITEMS && <li className="note">{t("et {n} autre(s) point(s)", { n: x.remaining.length - SHOWN_ITEMS })}</li>}
                        </ul>
                      )}
                    </li>
                  ))}
                </ol>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
