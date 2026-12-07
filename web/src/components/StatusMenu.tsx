// Petit menu de statut ouvert depuis une tuile de la carte.
//
// Il est posé dans <body> et pas dans la tuile : la tuile coupe ce qui dépasse, et le menu doit
// garder une taille lisible quel que soit le zoom de la carte. Les couleurs viennent des
// variables --st-* du thème, donc de la personnalisation des états.
import { type KeyboardEvent, type SyntheticEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { STATUS_LABEL, type Status } from "../api";
import { t } from "../i18n";
import { moveChoice, STATUSES, statusFromDigit } from "../tileInfo";

const GAP = 4, MARGIN = 8;

export function StatusMenu({ anchor, current, title, onPick, onClose }: {
  anchor: HTMLElement; current: Status; title: string; onPick: (s: Status) => void; onClose: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);
  const [active, setActive] = useState(Math.max(0, STATUSES.indexOf(current)));
  const [at, setAt] = useState<{ top: number; left: number } | null>(null);

  // Sous la pastille, ramené dans la fenêtre s'il déborde (au-dessus si la place manque en bas).
  useLayoutEffect(() => {
    const a = anchor.getBoundingClientRect();
    const m = box.current?.getBoundingClientRect();
    const w = m?.width ?? 180, h = m?.height ?? 150;
    let top = a.bottom + GAP;
    if (top + h > window.innerHeight - MARGIN) top = Math.max(MARGIN, a.top - GAP - h);
    const left = Math.min(Math.max(MARGIN, a.left), window.innerWidth - w - MARGIN);
    setAt({ top, left });
  }, [anchor]);

  useEffect(() => { items.current[active]?.focus(); }, [active, at]);

  // Un clic ailleurs, la carte qui défile ou zoome, la fenêtre redimensionnée : le menu se ferme.
  useEffect(() => {
    const away = (e: Event) => {
      if (box.current?.contains(e.target as Node) || anchor.contains(e.target as Node)) return;
      onClose();
    };
    const close = () => onClose();
    document.addEventListener("pointerdown", away, true);
    window.addEventListener("wheel", close, { passive: true });
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("pointerdown", away, true);
      window.removeEventListener("wheel", close);
      window.removeEventListener("resize", close);
    };
  }, [anchor, onClose]);

  const pick = (s: Status) => {
    onClose();
    anchor.focus();
    if (s !== current) onPick(s);
  };
  const onKey = (e: KeyboardEvent) => {
    e.stopPropagation();
    if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); onClose(); anchor.focus(); return; }
    const digit = statusFromDigit(e.key);
    if (digit) { e.preventDefault(); pick(digit); return; }
    const next = moveChoice(active, e.key);
    if (next !== active) { e.preventDefault(); setActive(next); }
  };
  // Le menu est rendu hors de la tuile mais React fait remonter ses événements jusqu'à elle :
  // sans cet arrêt, un clic dans le menu sélectionnerait la tuile et ouvrirait le panneau.
  const stop = (e: SyntheticEvent) => e.stopPropagation();

  return createPortal(
    <div ref={box} className={`statusmenu${at ? " on" : ""}`} role="menu" aria-label={t("Statut de « {title} »", { title })}
      style={at ?? undefined} onKeyDown={onKey} onClick={stop} onPointerDown={stop} onMouseDown={stop} onDoubleClick={stop}>
      <p className="statusmenu-h" aria-hidden="true">{t("Changer le statut")}</p>
      {STATUSES.map((s, i) => (
        <button key={s} ref={(el) => { items.current[i] = el; }} role="menuitemradio" aria-checked={s === current}
          tabIndex={i === active ? 0 : -1} className={`statusmenu-i${s === current ? " cur" : ""}`}
          onClick={() => pick(s)} onMouseEnter={() => setActive(i)}>
          <i className={`dot s-${s}`} aria-hidden="true" />
          <span>{STATUS_LABEL[s]}</span>
          <kbd aria-hidden="true">{i + 1}</kbd>
        </button>
      ))}
    </div>,
    document.body,
  );
}
