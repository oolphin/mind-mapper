import { type KeyboardEvent, type PointerEvent, type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Icon } from "../components/Icon";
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
export function Workspace({ map, panel, tools }: { map: ReactNode; panel: ReactNode; tools?: ReactNode }) {
  const wrap = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(() => stored(KEY_WIDTH, DEFAULT, isWidth));
  const [view, setView] = useState<View>(() => stored(KEY_VIEW, "both", isView));
  const [full, setFull] = useState(false);
  const [dragging, setDragging] = useState(false);

  // La carte descend jusqu'en bas de la fenêtre, quelle que soit la hauteur du bandeau au-dessus.
  const [top, setTop] = useState(260);
  useLayoutEffect(() => {
    const measure = () => {
      const el = wrap.current;
      if (el) setTop(Math.round(el.getBoundingClientRect().top + window.scrollY));
    };
    measure();
    window.addEventListener("resize", measure);
    const ro = typeof ResizeObserver === "function" ? new ResizeObserver(measure) : null;
    const header = document.querySelector(".topbar");
    if (ro && header) ro.observe(header);
    return () => { window.removeEventListener("resize", measure); ro?.disconnect(); };
  }, [full]);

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
      <div className="viewbar">
        {tools ?? <span className="grow" />}
        <div className="viewbtns" role="toolbar" aria-label={t("Affichage de la carte")}>
          <button className={`btn ghost small tb${view === "map" ? " on" : ""}`} aria-pressed={view === "map"}
            aria-label={view === "map" ? t("Afficher le panneau") : t("Carte seule")}
            onClick={() => toggle("map")} title={view === "map" ? t("Afficher le panneau") : t("Masquer le panneau de détail pour donner toute la place à la carte")}>
            <Icon name="map" /><span className="lbl">{view === "map" ? t("Afficher le panneau") : t("Carte seule")}</span>
          </button>
          <button className={`btn ghost small tb${view === "panel" ? " on" : ""}`} aria-pressed={view === "panel"}
            aria-label={view === "panel" ? t("Revenir à la carte") : t("Panneau en grand")}
            onClick={() => toggle("panel")} title={view === "panel" ? t("Revenir à la carte") : t("Afficher le détail et la check-list sur toute la largeur")}>
            <Icon name="panel" /><span className="lbl">{view === "panel" ? t("Revenir à la carte") : t("Panneau en grand")}</span>
          </button>
          <button className="btn ghost small tb" onClick={() => setWidth(DEFAULT)} disabled={view !== "both" || width === DEFAULT}
            aria-label={t("Largeur d'origine")} title={t("Remettre le panneau à sa largeur d'origine")}>
            <Icon name="width" />
          </button>
          <button className={`btn ghost small tb${full ? " on" : ""}`} aria-pressed={full} onClick={() => setFull((f) => !f)}
            aria-label={full ? t("Quitter le plein écran") : t("Plein écran")}
            title={full ? t("Quitter le plein écran (Échap)") : t("Utiliser toute la fenêtre")}>
            <Icon name={full ? "exitfull" : "full"} /><span className="lbl">{full ? t("Quitter le plein écran") : t("Plein écran")}</span>
          </button>
        </div>
      </div>
      <div ref={wrap} className={cls} style={{ ["--panelw" as string]: `${width}px`, ["--maptop" as string]: `${top}px` }}>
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
