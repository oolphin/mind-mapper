import { type KeyboardEvent, type PointerEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { t } from "../i18n";

/** Largeurs du panneau de détail, en pixels. */
const MIN = 260, DEFAULT = 360, STEP = 40;
const KEY_WIDTH = "mm.panel.largeur";
const KEY_VIEW = "mm.carte.vue";

type View = "both" | "map" | "panel";

function stored<T>(key: string, fallback: T, check: (v: unknown) => v is T): T {
  try {
    const raw = localStorage.getItem(key);
    const v: unknown = raw === null ? null : JSON.parse(raw);
    return check(v) ? v : fallback;
  } catch {
    return fallback;
  }
}

const isWidth = (v: unknown): v is number => typeof v === "number" && v >= MIN && v < 4000;
const isView = (v: unknown): v is View => v === "both" || v === "map" || v === "panel";

/**
 * Zone de travail de la carte : la carte à gauche, le panneau de détail à droite,
 * séparés par une poignée qu'on tire pour régler la largeur du panneau.
 * La largeur, la vue choisie et le plein écran sont retenus par le navigateur.
 */
export function Workspace({ map, panel }: { map: ReactNode; panel: ReactNode }) {
  const wrap = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(() => stored(KEY_WIDTH, DEFAULT, isWidth));
  const [view, setView] = useState<View>(() => stored(KEY_VIEW, "both", isView));
  const [full, setFull] = useState(false);
  const [dragging, setDragging] = useState(false);

  useEffect(() => { localStorage.setItem(KEY_WIDTH, JSON.stringify(width)); }, [width]);
  useEffect(() => { localStorage.setItem(KEY_VIEW, JSON.stringify(view)); }, [view]);
  useEffect(() => {
    if (!full) return;
    const quit = (e: globalThis.KeyboardEvent) => { if (e.key === "Escape") setFull(false); };
    document.addEventListener("keydown", quit);
    document.body.classList.add("noscroll");
    return () => { document.removeEventListener("keydown", quit); document.body.classList.remove("noscroll"); };
  }, [full]);

  // La carte garde toujours au moins 240 px quand les deux sont affichés.
  const clamp = (w: number) => {
    const total = wrap.current?.clientWidth ?? 1200;
    return Math.round(Math.max(MIN, Math.min(w, total - 240)));
  };

  function onPointerDown(e: PointerEvent<HTMLDivElement>) {
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragging(true);
  }
  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    if (!dragging || !wrap.current) return;
    const right = wrap.current.getBoundingClientRect().right;
    setWidth(clamp(right - e.clientX));
  }
  function onPointerUp(e: PointerEvent<HTMLDivElement>) {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    setDragging(false);
  }
  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "ArrowLeft") { e.preventDefault(); setWidth((w) => clamp(w + STEP)); }
    else if (e.key === "ArrowRight") { e.preventDefault(); setWidth((w) => clamp(w - STEP)); }
    else if (e.key === "Home") { e.preventDefault(); setWidth(DEFAULT); }
  }

  const toggle = (v: View) => setView((cur) => (cur === v ? "both" : v));
  const cls = ["mapwrap", `v-${view}`, dragging ? "dragging" : ""].filter(Boolean).join(" ");

  return (
    <div className={full ? "workspace full" : "workspace"}>
      <div className="viewbar" role="toolbar" aria-label={t("Affichage de la carte")}>
        <button className={`btn ghost small${view === "map" ? " on" : ""}`} aria-pressed={view === "map"}
          onClick={() => toggle("map")} title={t("Masquer le panneau de détail pour donner toute la place à la carte")}>
          {view === "map" ? t("Afficher le panneau") : t("Carte seule")}
        </button>
        <button className={`btn ghost small${view === "panel" ? " on" : ""}`} aria-pressed={view === "panel"}
          onClick={() => toggle("panel")} title={t("Afficher le détail et la check-list sur toute la largeur")}>
          {view === "panel" ? t("Revenir à la carte") : t("Panneau en grand")}
        </button>
        <button className="btn ghost small" onClick={() => setWidth(DEFAULT)} disabled={view !== "both" || width === DEFAULT}
          title={t("Remettre le panneau à sa largeur d'origine")}>
          {t("Largeur d'origine")}
        </button>
        <button className={`btn ghost small${full ? " on" : ""}`} aria-pressed={full} onClick={() => setFull((f) => !f)}
          title={full ? t("Quitter le plein écran (Échap)") : t("Utiliser toute la fenêtre")}>
          {full ? t("Quitter le plein écran") : t("Plein écran")}
        </button>
      </div>
      <div ref={wrap} className={cls} style={{ ["--panelw" as string]: `${width}px` }}>
        {view !== "panel" && map}
        {view === "both" && (
          <div className="splitter" role="separator" aria-orientation="vertical" tabIndex={0}
            aria-label={t("Largeur du panneau de détail")} aria-valuenow={width} aria-valuemin={MIN}
            title={t("Tirer pour élargir ou réduire le panneau (double-clic : largeur d'origine)")}
            onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp} onDoubleClick={() => setWidth(DEFAULT)} onKeyDown={onKey} />
        )}
        {view !== "map" && panel}
      </div>
    </div>
  );
}
