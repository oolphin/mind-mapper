// Petite fenêtre accrochée à un bouton : choix d'une personne, d'une date, d'une priorité,
// tri, regroupement… Posée dans <body> pour ne pas être coupée par le tableau qui défile.
// Un clic ailleurs, Échap ou un défilement de la page la referme.
import { type ReactNode, type SyntheticEvent, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

const GAP = 4, MARGIN = 8;

export function Popover({ anchor, onClose, label, children, align = "start", className = "" }: {
  anchor: HTMLElement; onClose: () => void; label: string; children: ReactNode; align?: "start" | "end"; className?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState<{ top: number; left: number } | null>(null);

  useLayoutEffect(() => {
    const place = () => {
      const a = anchor.getBoundingClientRect();
      const m = box.current?.getBoundingClientRect();
      const w = m?.width ?? 220, h = m?.height ?? 200;
      let top = a.bottom + GAP;
      if (top + h > window.innerHeight - MARGIN) top = Math.max(MARGIN, a.top - GAP - h);
      const want = align === "end" ? a.right - w : a.left;
      setAt({ top, left: Math.min(Math.max(MARGIN, want), window.innerWidth - w - MARGIN) });
    };
    place();
    const ro = typeof ResizeObserver === "function" && box.current ? new ResizeObserver(place) : null;
    if (ro && box.current) ro.observe(box.current);
    return () => ro?.disconnect();
  }, [anchor, align]);

  useEffect(() => {
    const away = (e: Event) => {
      if (box.current?.contains(e.target as Node) || anchor.contains(e.target as Node)) return;
      onClose();
    };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); anchor.focus(); } };
    const scroll = (e: Event) => { if (!box.current?.contains(e.target as Node)) onClose(); };
    document.addEventListener("pointerdown", away, true);
    document.addEventListener("keydown", key, true);
    window.addEventListener("scroll", scroll, true);
    window.addEventListener("resize", onClose);
    return () => {
      document.removeEventListener("pointerdown", away, true);
      document.removeEventListener("keydown", key, true);
      window.removeEventListener("scroll", scroll, true);
      window.removeEventListener("resize", onClose);
    };
  }, [anchor, onClose]);

  // Les événements du portail remontent dans l'arbre React : on les arrête ici pour que la ligne
  // ou la carte en dessous ne les prenne pas pour un clic à elle.
  const stop = (e: SyntheticEvent) => e.stopPropagation();
  return createPortal(
    <div ref={box} className={`popover card${at ? " on" : ""} ${className}`} role="dialog" aria-label={label}
      style={at ? { top: at.top, left: at.left } : undefined} onClick={stop} onPointerDown={stop} onDoubleClick={stop}>
      {children}
    </div>,
    document.body,
  );
}

/** Bouton qui ouvre une Popover ; garde l'ancre pour elle. */
export function usePop(): [HTMLElement | null, (e: { currentTarget: HTMLElement }) => void, () => void] {
  const [at, setAt] = useState<HTMLElement | null>(null);
  const toggle = useCallback((e: { currentTarget: HTMLElement }) => { const el = e.currentTarget; setAt((cur) => (cur === el ? null : el)); }, []);
  const close = useCallback(() => setAt(null), []);
  return [at, toggle, close];
}
