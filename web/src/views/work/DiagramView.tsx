// Vue Diagramme : les tâches de l'intervention dessinées dans la forme choisie (organigramme,
// logigramme, PERT, Ishikawa, couloirs…). Le calcul est dans diagrams.ts ; ici on choisit,
// on dessine en SVG, on zoome et on exporte. Tout est fait dans le navigateur, sans rien
// charger d'extérieur (CSP stricte).
import { useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, type RefObject, useEffect, useId, useMemo, useRef, useState } from "react";
import { api, type PlanNode, STATUS_LABEL } from "../../api";
import { Icon } from "../../components/Icon";
import {
  buildDiagram, DIAGRAMS, type DiagramFamily, type DiagramKind, FAMILY_LABEL, isDiagramKind, NEEDS, REGISTER_OF, type Scene, type Shape,
} from "../../diagrams";
import type { RegisterKind } from "../../registers";
import { RegisterEditor } from "./RegisterEditor";
import { fmtDateTime, t, useLang } from "../../i18n";
import type { Progress } from "../../progress";
import { type Filter, isFiltered, matches, treeOrder, type WorkView } from "../../workViews";
import { useExportScope } from "../../components/ExportMenu";
import { useStored } from "./shared";

const FAMILIES: DiagramFamily[] = ["gantt", "planning", "suivi", "gouvernance", "structure", "processus", "analyse", "reseau"];

/** Petits pictogrammes du catalogue, au trait, en 24 × 24. */
const PICTO: Record<DiagramKind, string> = {
  organigramme: "M9 3h6v4H9zM3 15h6v4H3zM15 15h6v4h-6zM12 7v4M6 15v-4h12v4",
  arbre: "M3 10h5v4H3zM16 3h5v4h-5zM16 10h5v4h-5zM16 17h5v4h-5zM8 12h4M12 5v14M12 5h4M12 12h4M12 19h4",
  radial: "M12 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M12 3v7M12 14v7M3 12h7M14 12h7M5.5 5.5l5 5M13.5 13.5l5 5",
  treemap: "M3 3h18v18H3zM12 3v18M12 10h9M3 14h9M16 10v11",
  soleil: "M12 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M12 3v6M21 12h-6M5.6 18.4l4.3-4.3",
  logigramme: "M8 2h8v4H8zM12 6v3M12 9l4 3-4 3-4-3zM12 15v3M8 18h8v4H8z",
  couloirs: "M2 4h20v16H2zM2 9.5h20M2 15h20M7 4v16M9 5.5h4v2.5H9zM14 11h5v2.5h-5zM10 16.5h4v2.5h-4z",
  sequence: "M3 3h6v3H3zM15 3h6v3h-6zM6 6v16M18 6v16M6 10h11M18 15H7",
  etats: "M5 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0M19 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0M8 11h7M15 13H9M12 19m-2 0a2 2 0 1 0 4 0",
  pert: "M2 9h6v6H2zM16 3h6v6h-6zM16 15h6v6h-6zM8 12l8-6M8 12l8 6",
  precedences: "M4 6m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M12 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M20 6m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M20 18m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M6 7l4 4M14 11l4-4M14 13l4 4",
  frise: "M2 12h20M6 9v6M12 9v6M18 9v6M4 4h6v3H4zM14 17h6v3h-6z",
  ishikawa: "M2 12h15M17 8h5v8h-5zM5 4l4 8M11 4l4 8M5 20l4-8M11 20l4-8",
  raci: "M3 3h18v18H3zM3 9h18M3 15h18M9 3v18M15 3v18",
  charge: "M3 3h6v6H3zM9 3h6v6H9zM15 9h6v6h-6zM3 15h6v6H3zM9 9h6v6H9z",
  phases_statuts: "M3 3h18v18H3zM3 8h18M8 3v18M13 3v18M18 3v18",
  anneau: "M12 3a9 9 0 1 1-9 9M12 3v5M12 8a4 4 0 1 1-4 4H3",
  topologie: "M9 2h6v4H9zM12 6v4M4 10h16M4 10v4M12 10v4M20 10v4M2 14h4v3H2zM10 14h4v3h-4zM18 14h4v3h-4z",
  gantt_detail: "M3 3v18M3 6h7M6 10h8M9 14h6M13 18h7M10 6v4M14 10v4",
  gantt_phases: "M3 3v18M4 7h10M8 12h9M12 17h9M7 7v0M4 7h5",
  gantt_personnes: "M5 6m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M5 14m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M9 6h6M12 8h8M9 14h11",
  gantt_jalons: "M3 20h18M7 8l2 2-2 2-2-2zM14 13l2 2-2 2-2-2zM7 12v8M14 17v3",
  gantt_reel: "M3 3v18M5 6h8M5 9h11M8 14h7M8 17h10",
  roadmap: "M2 5h20M2 12h20M2 19h20M4 7.5h7M13 7.5h5M6 14.5h9M3 21.5h6",
  burndown: "M3 3v18h18M5 5l4 5 4 2 6 7",
  burnup: "M3 3v18h18M3 5h18M5 19l4-5 4-2 6-6",
  courbe_s: "M3 3v18h18M4 19c6 0 6-14 16-14",
  flux_cumules: "M3 3v18h18M3 18l6-3 6-1 6-1M3 13l6-3 6-3 6-2",
  histogramme: "M3 3v18h18M6 21v-6M10 21v-10M14 21v-13M18 21v-8",
  pareto: "M3 3v18h18M5 21V7M9 21v-9M13 21v-5M17 21v-3M5 7l4-2 4-1 6-1",
  eisenhower: "M3 3h18v18H3zM12 3v18M3 12h18",
  cycle_v: "M3 4l9 16 9-16M6 9h12",
  matrice_risques: "M3 3h18v18H3zM3 9h18M3 15h18M9 3v18M15 3v18M17 5l2 2M5 17l2 2",
  parties_prenantes: "M3 3v18h18M3 12h18M12 3v18M7 7m-1.5 0a1.5 1.5 0 1 0 3 0M16 6m-1.5 0a1.5 1.5 0 1 0 3 0M17 16m-1.5 0a1.5 1.5 0 1 0 3 0",
  swot: "M3 3h8v8H3zM13 3h8v8h-8zM3 13h8v8H3zM13 13h8v8h-8z",
  moscow: "M3 4h4v16H3zM8.5 4h4v12h-4zM14 4h4v8h-4zM19.5 4h1.5v4h-1.5z",
  itil_changements: "M2 4h20M2 10h20M2 16h20M4 6h4v2H4zM9 12h4v2H9zM14 18h4v2h-4zM8 7l1 5M13 13l1 5",
  carte_applicative: "M2 4h7v5H2zM15 2h7v5h-7zM15 10h7v5h-7zM8 17h7v5H8zM9 6.5h6M9 7l6 5M18.5 15v2.5h-4",
};

/** Les vues déjà présentes, rappelées dans le catalogue sous leur nom de diagramme. */
const OTHER_VIEWS: { view: WorkView | "chrono"; label: string; aka: string; icon: Parameters<typeof Icon>[0]["name"] }[] = [
  { view: "carte", label: "Carte mentale", aka: "Mind map", icon: "map" },
  { view: "chrono", label: "Diagramme de Gantt", aka: "Chronologie, chemin critique", icon: "timeline" },
  { view: "tableau", label: "Tableau Kanban", aka: "Colonnes par statut", icon: "board" },
  { view: "liste", label: "Liste hiérarchique", aka: "Plan, sommaire", icon: "list" },
  { view: "calendrier", label: "Calendrier", aka: "Mois, semaine", icon: "calendar" },
];

export function Picto({ kind }: { kind: DiagramKind }) {
  return (
    <svg className="picto" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PICTO[kind]} />
    </svg>
  );
}

const ZOOMS = [0.25, 0.33, 0.5, 0.67, 0.8, 1, 1.25, 1.5, 2, 3];

export function DiagramView({ projectId, data, prog, filter, nameOf, selected, onSelect, onView, onChrono, canEdit = false, onError }: {
  projectId: string; data: PlanNode[]; prog: Map<string, Progress>; filter: Filter; nameOf: (id: string) => string;
  selected: string | null; onSelect: (id: string) => void; onView: (v: WorkView) => void; onChrono?: () => void;
  canEdit?: boolean; onError?: (e: Error) => void;
}) {
  useLang();
  const [kind, setKind] = useStored<DiagramKind>("mm.diagramme", "organigramme", isDiagramKind);
  const [gallery, setGallery] = useState(false);
  const [zoom, setZoom] = useState<number | "fit">("fit");
  const needs = NEEDS[kind] ?? [];
  const deps = useQuery({ queryKey: ["deps", projectId], queryFn: () => api.dependencies(projectId) });
  const sched = useQuery({ queryKey: ["schedule", projectId, false], queryFn: () => api.schedule(projectId), enabled: needs.includes("schedule") });
  const plans = useQuery({ queryKey: ["plans", projectId], queryFn: () => api.plans(projectId), enabled: needs.includes("network") });
  const maps = useQuery({ queryKey: ["mappings", projectId], queryFn: () => api.mappings(projectId), enabled: needs.includes("network") });
  const actuals = useQuery({ queryKey: ["actuals", projectId], queryFn: () => api.actuals(projectId), enabled: needs.includes("actuals") });
  const entries = useQuery({ queryKey: ["entries", projectId], queryFn: () => api.entries(projectId), enabled: needs.includes("entries") });
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  const register = REGISTER_OF[kind] as RegisterKind | undefined;
  const project = projects.data?.find((p) => p.id === projectId);
  const title = project ? `${project.code} · ${project.title}` : t("Intervention");
  const info = DIAGRAMS.find((d) => d.id === kind)!;

  // nameOf change à chaque rendu : on ne recalcule que si les noms affichés changent.
  const nameKey = [...new Set(data.flatMap((n) => n.assignees.map((a) => a.user_id)))].map(nameOf).join("|");
  const scene: Scene = useMemo(() => buildDiagram(kind, {
    nodes: data, deps: deps.data ?? [], nameOf, title, filter,
    pct: new Map([...prog].map(([id, p]) => [id, p.pct])),
    schedule: sched.data?.items ?? null,
    plans: plans.data ?? null,
    mappings: maps.data ?? null,
    actuals: actuals.data ?? null,
    entries: entries.data ?? null,
    t, statusLabel: (s) => STATUS_LABEL[s],
    fmtTime: (iso) => fmtDateTime(iso, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }),
    fmtDay: (iso) => fmtDateTime(iso, { weekday: "short", day: "numeric", month: "short" }),
  }), [kind, data, deps.data, nameKey, title, filter, prog, sched.data, plans.data, maps.data, actuals.data, entries.data]); // eslint-disable-line react-hooks/exhaustive-deps

  // Export : les tâches retenues par le filtre, dans l'ordre de la carte.
  const exportIds = useMemo(() => treeOrder(data).filter((r) => matches(r.node, filter)).map((r) => r.node.id), [data, filter]);
  useExportScope({ view: "diagramme", ids: exportIds, filtered: isFiltered(filter) });

  // « Ajuster » : la scène entière dans la zone visible, sans grossir au-delà de 100 % ni descendre
  // sous 50 % (au-delà, le texte ne se lit plus : on fait défiler).
  const scroller = useRef<HTMLDivElement>(null);
  const [box, setBox] = useState({ w: 1000, h: 600 });
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBox({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const fitScale = scene.w && scene.h ? Math.max(0.5, Math.min(1, (box.w - 8) / scene.w, (box.h - 8) / scene.h)) : 1;
  const scale = zoom === "fit" ? fitScale : zoom;
  const step = (dir: 1 | -1) => {
    const cur = scale;
    const next = dir > 0 ? ZOOMS.find((z) => z > cur + 0.01) : [...ZOOMS].reverse().find((z) => z < cur - 0.01);
    if (next) setZoom(next);
  };
  const pick = (k: DiagramKind) => { setKind(k); setGallery(false); setZoom("fit"); };
  const svgRef = useRef<SVGSVGElement>(null);
  const fileName = `${project?.code ?? "intervention"}-${kind}`;
  const loading = (needs.includes("schedule") && sched.isPending) || (needs.includes("actuals") && actuals.isPending) || (needs.includes("entries") && entries.isPending) || (needs.includes("network") && (plans.isPending || maps.isPending));

  return (
    <div className="card workview diagview">
      <div className="diagbar">
        <button type="button" className={`btn ghost small diagpick${gallery ? " on" : ""}`} aria-expanded={gallery} aria-haspopup="dialog"
          onClick={() => setGallery((v) => !v)} title={t("Choisir un autre type de diagramme")}>
          <Picto kind={kind} /><span>{t(info.label)}</span><Icon name="more" />
        </button>
        <span className="diagtip note">{t(info.tip)}</span>
        <span className="diagzoom" role="group" aria-label={t("Zoom")}>
          <button type="button" className="btn ghost small" onClick={() => step(-1)} aria-label={t("Dézoomer")} title={t("Dézoomer")}>−</button>
          <button type="button" className={`btn ghost small${zoom === "fit" ? " on" : ""}`} onClick={() => setZoom(zoom === "fit" ? 1 : "fit")}
            title={zoom === "fit" ? t("Taille réelle") : t("Ajuster à la fenêtre")}>{Math.round(scale * 100)} %</button>
          <button type="button" className="btn ghost small" onClick={() => step(1)} aria-label={t("Zoomer")} title={t("Zoomer")}>+</button>
        </span>
        <button type="button" className="btn ghost small" disabled={!!scene.empty} onClick={() => svgRef.current && void saveSvg(svgRef.current, fileName)}
          title={t("Télécharger le diagramme en SVG, à reprendre dans un éditeur de dessin ou un document")}>SVG</button>
        <button type="button" className="btn ghost small" disabled={!!scene.empty} onClick={() => svgRef.current && void savePng(svgRef.current, fileName)}
          title={t("Télécharger le diagramme en image PNG")}>PNG</button>
      </div>
      {gallery && (
        <Gallery current={kind} onPick={pick} onClose={() => setGallery(false)}
          onView={(v) => { setGallery(false); if (v === "chrono") onChrono?.(); else onView(v); }} hasChrono={!!onChrono} />
      )}
      <div className="diagscroll" ref={scroller}>
        {loading ? <p className="note">{t("Chargement…")}</p>
          : scene.empty ? <div className="empty"><p>{scene.empty}</p></div>
            : <Drawing scene={scene} scale={scale} selected={selected} onSelect={onSelect} svgRef={svgRef} label={t(info.label)} />}
      </div>
      {register && entries.data && (
        <RegisterEditor key={register} projectId={projectId} kind={register} entries={entries.data} canEdit={canEdit} onError={onError ?? (() => undefined)} />
      )}
    </div>
  );
}

function Gallery({ current, onPick, onClose, onView, hasChrono }: {
  current: DiagramKind; onPick: (k: DiagramKind) => void; onClose: () => void; onView: (v: WorkView | "chrono") => void; hasChrono: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { ref.current?.querySelector<HTMLButtonElement>("button.on")?.focus(); }, []);
  const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } };
  return (
    <div className="diaggallery" role="dialog" aria-label={t("Types de diagrammes")} ref={ref} onKeyDown={onKey}>
      {FAMILIES.map((f) => (
        <section key={f}>
          <h4>{t(FAMILY_LABEL[f])}</h4>
          <div className="dgrid">
            {DIAGRAMS.filter((d) => d.family === f).map((d) => (
              <button key={d.id} type="button" className={d.id === current ? "on" : undefined} aria-pressed={d.id === current}
                onClick={() => onPick(d.id)} title={t(d.tip)}>
                <Picto kind={d.id} />
                <span className="dname">{t(d.label)}</span>
                <span className="daka">{t(d.aka)}</span>
              </button>
            ))}
          </div>
        </section>
      ))}
      <section>
        <h4>{t("Autres vues de l'intervention")}</h4>
        <div className="dgrid">
          {OTHER_VIEWS.filter((v) => v.view !== "chrono" || hasChrono).map((v) => (
            <button key={v.view} type="button" onClick={() => onView(v.view)}>
              <span className="picto"><Icon name={v.icon} size={22} /></span>
              <span className="dname">{t(v.label)}</span>
              <span className="daka">{t(v.aka)}</span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}

function shapePath(shape: Shape, w: number, h: number): string | null {
  if (shape === "diamond") return `M${w / 2},0 L${w},${h / 2} L${w / 2},${h} L0,${h / 2} Z`;
  if (shape === "note") return `M0,0 H${w - 14} L${w},14 V${h} H0 Z`;
  return null;
}

function Drawing({ scene, scale, selected, onSelect, svgRef, label }: {
  scene: Scene; scale: number; selected: string | null; onSelect: (id: string) => void;
  svgRef: RefObject<SVGSVGElement | null>; label: string;
}) {
  const uid = useId().replace(/:/g, "");
  const arrow = `dga${uid}`, arrowDep = `dgd${uid}`, arrowCrit = `dgc${uid}`;
  const markerOf = (kind: string) => (kind === "dep" ? arrowDep : kind === "crit" ? arrowCrit : arrow);
  const activate = (id?: string) => { if (id) onSelect(id); };
  return (
    <svg ref={svgRef} className="diagram" role="img" aria-label={label} xmlns="http://www.w3.org/2000/svg"
      width={Math.ceil(scene.w * scale)} height={Math.ceil(scene.h * scale)} viewBox={`0 0 ${scene.w} ${scene.h}`}>
      <defs>
        {[[arrow, "dg-arrow"], [arrowDep, "dg-arrow dep"], [arrowCrit, "dg-arrow crit"]].map(([id, cls]) => (
          <marker key={id} id={id} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" className={cls} />
          </marker>
        ))}
      </defs>
      <g className="dg-areas">
        {scene.areas.map((a) => (
          <path key={a.id} d={a.d} className={`dg-area tone-${a.tone}${a.node ? " link" : ""}${a.node && a.node === selected ? " sel" : ""}`}
            fillOpacity={a.heat} onClick={() => activate(a.node)}>
            {a.title && <title>{a.title}</title>}
          </path>
        ))}
      </g>
      <g className="dg-lines">
        {scene.lines.map((l) => (
          <path key={l.id} d={l.d} className={`dg-line k-${l.kind}`} markerEnd={l.arrow ? `url(#${markerOf(l.kind)})` : undefined} />
        ))}
      </g>
      <g className="dg-boxes">
        {scene.boxes.map((b) => {
          const path = shapePath(b.shape, b.w, b.h);
          const rx = b.shape === "pill" || b.shape === "circle" ? Math.min(b.w, b.h) / 2 : b.shape === "round" ? 10 : 4;
          const cls = `dg-box tone-${b.tone}${b.node ? " link" : ""}${b.critical ? " crit" : b.key ? " key" : ""}${b.node && b.node === selected ? " sel" : ""}`;
          const lh = 14, n = b.lines.length;
          const y0 = b.top ? 15 : b.h / 2 - ((n - 1) * lh) / 2 + 4;
          const shape = path ? <path d={path} className="dg-shape" fillOpacity={b.heat} />
            : b.shape === "circle" && b.w === b.h ? <circle cx={b.w / 2} cy={b.h / 2} r={b.w / 2} className="dg-shape" fillOpacity={b.heat} />
              : <rect width={b.w} height={b.h} rx={rx} className="dg-shape" fillOpacity={b.heat} />;
          return (
            <g key={b.id} className={cls} transform={`translate(${b.x},${b.y})`}
              {...(b.node ? {
                tabIndex: 0, role: "button", "aria-label": b.title ?? b.lines.join(" "),
                onClick: () => activate(b.node),
                onKeyDown: (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); activate(b.node); } },
              } : {})}>
              {b.title && <title>{b.title}</title>}
              {shape}
              {b.lines.map((line, i) => (
                <text key={i} x={b.w / 2} y={y0 + i * lh} textAnchor="middle" className={i === 0 ? "dg-t1" : "dg-t2"}>{line}</text>
              ))}
            </g>
          );
        })}
      </g>
      <g className="dg-labels">
        {scene.labels.map((l) => (
          <text key={l.id} x={l.x} y={l.y} textAnchor={l.anchor ?? "start"} fontSize={l.size ?? 12}
            className={`dg-label${l.bold ? " b" : ""}${l.muted ? " m" : ""}`}
            transform={l.rotate ? `rotate(${l.rotate} ${l.x} ${l.y - 4})` : undefined}>{l.text}</text>
        ))}
      </g>
    </svg>
  );
}

// --- Export --------------------------------------------------------------------------------

const INLINE = ["fill", "fill-opacity", "stroke", "stroke-width", "stroke-dasharray", "opacity", "font-size", "font-weight", "font-family"] as const;

/**
 * Copie autonome du dessin : les couleurs du thème (variables CSS) sont recopiées sur chaque
 * élément, pour que le fichier s'affiche pareil ailleurs, et un fond est posé dessous.
 */
function standalone(svg: SVGSVGElement): { xml: string; w: number; h: number } {
  const copy = svg.cloneNode(true) as SVGSVGElement;
  const src = svg.querySelectorAll("*"), dst = copy.querySelectorAll("*");
  // Les couleurs calculées peuvent sortir en color(srgb …) : on les ramène en #rrggbb ou rgba(),
  // que tous les logiciels de dessin comprennent.
  const ctx = document.createElement("canvas").getContext("2d");
  const color = (v: string) => {
    if (!ctx || v === "none" || v.startsWith("url(")) return v;
    ctx.fillStyle = "#000";
    ctx.fillStyle = v;
    return String(ctx.fillStyle);
  };
  src.forEach((el, i) => {
    const cs = getComputedStyle(el);
    const out = dst[i] as SVGElement;
    for (const p of INLINE) {
      const v = cs.getPropertyValue(p);
      if (v) out.setAttribute(p, p === "fill" || p === "stroke" ? color(v) : v);
    }
    out.removeAttribute("class");
    out.removeAttribute("tabindex");
  });
  const [, , vw, vh] = (svg.getAttribute("viewBox") ?? "0 0 800 600").split(" ").map(Number);
  copy.setAttribute("width", String(vw));
  copy.setAttribute("height", String(vh));
  copy.removeAttribute("class");
  const bg = document.createElementNS("http://www.w3.org/2000/svg", "rect");
  bg.setAttribute("width", "100%");
  bg.setAttribute("height", "100%");
  bg.setAttribute("fill", getComputedStyle(svg.closest(".card") ?? document.body).backgroundColor || "#ffffff");
  copy.insertBefore(bg, copy.firstChild);
  return { xml: new XMLSerializer().serializeToString(copy), w: vw, h: vh };
}

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 2000);
}

async function saveSvg(svg: SVGSVGElement, name: string) {
  const { xml } = standalone(svg);
  download(new Blob([`<?xml version="1.0" encoding="UTF-8"?>\n${xml}`], { type: "image/svg+xml" }), `${name}.svg`);
}

async function savePng(svg: SVGSVGElement, name: string) {
  const { xml, w, h } = standalone(svg);
  const img = new Image();
  // data: est autorisé pour les images par la CSP, blob: ne l'est pas.
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(xml)}`;
  await img.decode();
  const k = Math.min(2, 8000 / Math.max(w, h));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(w * k);
  canvas.height = Math.round(h * k);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.scale(k, k);
  ctx.drawImage(img, 0, 0, w, h);
  canvas.toBlob((b) => { if (b) download(b, `${name}.png`); }, "image/png");
}
