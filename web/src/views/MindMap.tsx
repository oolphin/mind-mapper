import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Background, BaseEdge, type Connection, Controls, type Edge, type EdgeProps, Handle, MarkerType, type NodeChangeset,
  type Node, type NodeProps, Position, ReactFlow, ReactFlowProvider, useInternalNode, useInternalNodes, useNodesState, useReactFlow,
} from "@xyflow/react";
import { type DragEvent, type MouseEvent as ReactMouseEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Dependency, type DragMode, MAP_MOVE, type Person, type PlanNode, STATUS_LABEL, type Status } from "../api";
import { followersOf, Octopus, tentaclePath, type Vec, waves } from "../octopus";
import { onFocusNode } from "../components/CommandPalette";
import { initials } from "../components/ModeSwitch";
import { Icon } from "../components/Icon";
import { ProgressRing } from "../components/ProgressRing";
import { Popover } from "../components/Popover";
import { StatusMenu } from "../components/StatusMenu";
import { UndoToast } from "../components/UndoToast";
import { type History, type Step, typing, useHistory } from "../history";
import { useMapActions } from "../mapActions";
import { MapTrash } from "./MapTrash";
import { NodePanel } from "./NodePanel";
import { type Focus, NOBODY, PeopleTodo } from "./PeopleTodo";
import { computeProgress, overall, type Progress, workByPerson } from "../progress";
import { Workspace } from "./Workspace";
import { fmtDateTime, t } from "../i18n";
import { fmtDuration } from "../duration";
import { curve, facingSides, fanPath, type Rect, sharedBend } from "../edgeRoute";
import { placeAll } from "../layout";
import { newlyCleared } from "../pasteList";
import { ChecklistProvider } from "../components/ChecklistBlock";
import { AcceptanceBadge } from "../components/Acceptance";
import { tints, type Tint } from "../colors";
import { ACCEPTANCE_LABEL } from "../acceptance";
import { ExportMenu, ExportScopeProvider } from "../components/ExportMenu";
import type { ExportScope } from "../exportScope";
import { type Fact, readOpen, tileFacts, toggleOpen } from "../tileInfo";
import { type Filter, isWorkView, NO_FILTER, type WorkView } from "../workViews";
import { BoardView } from "./work/BoardView";
import { AcceptanceView } from "./work/AcceptanceView";
import { CalendarView } from "./work/CalendarView";
import { DiagramView } from "./work/DiagramView";
import { ListView } from "./work/ListView";
import { LoadView } from "./work/LoadView";
import { TreeView } from "./work/TreeView";
import { FilterBar, useStored, ViewSwitch } from "./work/shared";
import { DrawLayer } from "./draw/DrawLayer";
import { MapAnnotations, useAnnotations } from "./draw/MapAnnotations";

const W = 220, WIDE = 300, H = 62;
const PERSON = "application/x-mind-mapper-person";
const NONE: PlanNode[] = [];
const NO_DEPS: Dependency[] = [];
/** Relecture de la carte en tâche de fond : l'avancement saisi par les autres apparaît seul. */
const LIVE_MS = 15_000;
const CRIT_KEY = "mm.carte.critique";
/** Tuiles agrandies, gardées par intervention dans ce navigateur. */
const OPEN_KEY = (projectId: string) => `mm.carte.ouvertes.${projectId}`;

type Who = { id: string; name: string; lead: boolean };
type CardData = {
  node: PlanNode; prog: Progress; kids: number; who: Who[]; waiting: string[]; critical: boolean;
  canEdit: boolean; canStatus: boolean; open: boolean; dropTarget: boolean; look: "" | "dim" | "trail" | "focus"; celebrate: boolean;
  /** Check-list qui vient d'être entièrement cochée : la comète traverse la tuile. */
  cleared: boolean;
  /** Couleur de repérage affichée (la sienne ou celle d'un parent), vide s'il n'y en a pas. */
  tint: Tint | null;
  /** Nombre de commentaires de la tâche (pastille), 0 s'il n'y en a pas. */
  comments?: number;
  onStatus: (nodeId: string, status: Status) => void;
  onToggle: (nodeId: string) => void;
  onCheck: (nodeId: string, itemId: string, done: boolean) => void;
  onAssign: (nodeId: string, personId: string) => void;
  onUnassign: (nodeId: string, personId: string) => void;
};
type Card = Node<CardData>;

/**
 * Avancement d'une phase en pourcentage, ou null si elle n'a rien en dessous ni check-list.
 * Même calcul que l'anneau des tuiles (web/src/progress.ts).
 */
export function phasePercent(n: PlanNode, all: PlanNode[], byId = computeProgress(all)): number | null {
  if (!n.checklist.length && !all.some((k) => k.parent_id === n.id)) return null;
  return byId.get(n.id)?.pct ?? null;
}
/**
 * Hauteur estimée d'une tuile, pour la disposition automatique avant que le navigateur l'ait
 * mesurée : repliée, une ligne d'infos et une personne par ligne ; agrandie, une ligne par
 * information et deux personnes par ligne. Relevé sur styles.css (.node).
 */
function tileHeight(open: boolean, facts: number, people: number, checks = 0, table = false): number {
  // Agrandie, la liste défile au-delà d'une quinzaine de lignes (voir .scroll dans styles.css).
  const rows = open ? Math.min(checks, 14) : Math.min(checks, TILE_CHECKS + 1);
  const list = checks ? 8 + (table ? 20 : 0) + 21 * rows : 0;
  if (open) return Math.round(55 + facts * 18.5 + (people ? 20 * Math.ceil(people / 2) : 0) + list);
  return 62 + people * 23 + list;
}
/** Points de check-list montrés sur une tuile repliée ; les autres apparaissent en l'agrandissant. */
const TILE_CHECKS = 4;
/** Largeur d'une tuile : plus large quand sa check-list est un tableau à plusieurs colonnes. */
function tileWidth(n: PlanNode, open: boolean): number {
  const cols = n.checklist.length ? n.checklist_columns?.length ?? 0 : 0;
  if (cols > 1) return open ? Math.min(640, 300 + 110 * (cols - 1)) : Math.min(420, WIDE + 60 * (cols - 1));
  return open ? WIDE : W;
}

/** Une ligne de la tuile agrandie, traduite : intitulé et valeur. */
function factRow(f: Fact): [string, string] {
  switch (f.key) {
    case "status": return [t("Statut"), STATUS_LABEL[f.status]];
    case "progress": return [t("Avancement"), t("{pct} %", { pct: f.pct })];
    case "acceptance": return [t("Recette"), t(ACCEPTANCE_LABEL[f.state]) + (f.open ? ` · ${t("{n} réserve(s) à lever", { n: f.open })}` : "")];
    case "subtasks": return [t("Sous-tâches"), t("{done}/{total} terminées", { done: f.done, total: f.total })];
    case "points": return [t("Check-list"), t("{done}/{total} points cochés", { done: f.done, total: f.total })];
    case "blocked": return [t("Bloquées"), t("{n} sous-tâche(s) bloquée(s)", { n: f.n })];
    case "waiting": return [t("Attend"), f.list.join(", ")];
    case "due": return [t("Échéance"), f.late ? t("{date} (en retard)", { date: fmtDateTime(f.at, { dateStyle: "short", timeStyle: "short" }) })
      : fmtDateTime(f.at, { dateStyle: "short", timeStyle: "short" })];
    case "start": return [t("Début"), fmtDateTime(f.at, { dateStyle: "short", timeStyle: "short" })];
    case "duration": return [t("Durée prévue"), fmtDuration(f.min)];
    case "critical": return [t("Chemin critique"), t("si elle glisse, toute l'intervention finit plus tard")];
    case "key_point": return [t("Point clé"), t("oui")];
    case "no_return": return [t("Point de non-retour"), t("pas de retour arrière une fois commencée")];
    case "rollback": return [t("Retour arrière"), [f.text, f.min ? fmtDuration(f.min) : ""].filter(Boolean).join(" · ")];
    case "weight": return [t("Poids"), f.weight === 0 ? t("0 (ne compte pas dans le parent)") : String(f.weight)];
    case "nobody": return [t("Intervenants"), t("personne n'est affecté")];
  }
}

function TaskCard({ data, selected }: NodeProps<Card>) {
  const { node, prog, kids, who, waiting, critical, canEdit, canStatus, open, dropTarget, look, celebrate, cleared, tint, comments = 0, onStatus, onToggle, onCheck, onAssign, onUnassign } = data;
  const checks = open ? node.checklist : node.checklist.slice(0, TILE_CHECKS);
  const hidden = node.checklist.length - checks.length;
  const cols = node.checklist_columns?.length ? node.checklist_columns : null;
  const [over, setOver] = useState(false);
  const [menuAt, setMenuAt] = useState<HTMLElement | null>(null);
  const closeMenu = useCallback(() => setMenuAt(null), []);
  const master = kids > 0;
  const below = prog.tasksTotal - 1, belowDone = prog.tasksDone - (node.status === "termine" ? 1 : 0);
  // Ligne d'infos sur une seule ligne : le détail complet reste en info-bulle, ou dans la tuile agrandie.
  const meta = [
    STATUS_LABEL[node.status],
    master ? t("{done}/{total} sous-tâches", { done: belowDone, total: below }) : "",
    prog.itemsTotal ? t("{done}/{total} points cochés", { done: prog.itemsDone, total: prog.itemsTotal }) : "",
    prog.blockedBelow ? t("{n} sous-tâche(s) bloquée(s)", { n: prog.blockedBelow }) : "",
    waiting.length ? t("Attend : {list}", { list: waiting.join(", ") }) : "",
  ].filter(Boolean).join(" · ");
  const facts = useMemo(
    () => (open ? tileFacts(node, prog, { kids, waiting, critical, people: who }) : []),
    [open, node, prog, kids, waiting, critical, who],
  );
  const accept = (e: DragEvent) => {
    if (!canEdit || !e.dataTransfer.types.includes(PERSON)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "link";
    setOver(true);
  };
  /** Ouvre (ou referme) le menu de statut sous l'élément cliqué, sans sélectionner la tuile. */
  const menu = (e: ReactMouseEvent<HTMLElement>) => {
    e.stopPropagation();
    const el = e.currentTarget;
    setMenuAt((cur) => (cur === el ? null : el));
  };
  const menuTip = t("Changer le statut (actuellement « {status} »)", { status: STATUS_LABEL[node.status] });
  const statusText = (label: string) => canStatus
    ? <button className="nodrag stlabel" aria-haspopup="menu" aria-expanded={menuAt !== null} title={menuTip} onClick={menu}>{label}</button>
    : label;
  return (
    <div
      className={`node k-${node.kind} s-${node.status}${node.is_key_point ? " key" : ""}${node.is_no_return ? " pnr" : ""}${critical ? " crit" : ""}${selected ? " sel" : ""}${over || dropTarget ? " drop" : ""}${look ? ` ${look}` : ""}${master ? " master" : ""}${celebrate || cleared ? " celebrate" : ""}${cleared ? " cleared" : ""}${open ? " open" : ""}${tint ? (tint.own ? " tinted" : " tinted inh") : ""}`}
      style={tint ? { width: tileWidth(node, open), ["--c" as string]: tint.color } : { width: tileWidth(node, open) }}
      onDragOver={accept} onDragEnter={accept} onDragLeave={() => setOver(false)}
      onDrop={(e) => { setOver(false); const id = e.dataTransfer.getData(PERSON); if (id) { e.preventDefault(); onAssign(node.id, id); } }}
    >
      <Handle type="target" position={Position.Left} isConnectable={canEdit} />
      <div className="head">
        <div className="t">
          {canStatus ? (
            <button className={`nodrag stdot dot s-${node.status}`} aria-haspopup="menu" aria-expanded={menuAt !== null}
              aria-label={menuTip} title={menuTip} onClick={menu} />
          ) : <i className={`dot s-${node.status}`} aria-label={STATUS_LABEL[node.status]} />}
          <span title={node.title}>{node.title}</span>
          <AcceptanceBadge acc={node.acceptance} iconOnly />
          {comments > 0 && (
            <span className="ccount" title={t("{n} commentaire(s)", { n: comments })} aria-label={t("{n} commentaire(s)", { n: comments })}>
              <Icon name="comment" size={11} />{comments}
            </span>
          )}
        </div>
        <ProgressRing pct={prog.pct} state={prog.state} size={master ? 36 : 30}
          label={t("{title} : {pct} % d'avancement", { title: node.title, pct: prog.pct })} />
      </div>
      {open ? (
        <dl className="tilefacts">
          {facts.map((f) => {
            const [label, value] = factRow(f);
            return (
              <div key={f.key} className={`tf f-${f.key}${"hot" in f && f.hot ? " hot" : ""}`}>
                <dt>{label}</dt>
                <dd>{f.key === "status" ? statusText(value) : value}</dd>
              </div>
            );
          })}
        </dl>
      ) : (
        <div className="m" title={meta}>
          {node.kind === "jalon" ? "◆ " : ""}
          {master ? t("{done}/{total} sous-tâches", { done: belowDone, total: below })
            : prog.itemsTotal > 0 ? t("{done}/{total} points", { done: prog.itemsDone, total: prog.itemsTotal }) : statusText(STATUS_LABEL[node.status])}
          {prog.blockedBelow > 0 && <span className="block-tag">{t(" · ⚠ {n}", { n: prog.blockedBelow })}</span>}
          {node.is_no_return && <span className="pnr-tag" title={t("Une fois cette tâche commencée, on ne peut plus revenir en arrière.")}>{t(" · ⛔ point de non-retour")}</span>}
          {node.rollback_plan && <span className="rb-tag" title={t("Retour arrière : {text}", { text: node.rollback_plan })}>{t(" · ↩ retour prévu")}</span>}
          {critical && <span className="crit-tag" title={t("Sur le chemin critique : si elle glisse, toute l'intervention finit plus tard.")}>{t(" · critique")}</span>}
          {waiting.length > 0 && <span className="wait-tag" title={t("Attend : {list}", { list: waiting.join(", ") })}>{t(" · ⏳ attend {n}", { n: waiting.length })}</span>}
        </div>
      )}
      {node.checklist.length > 0 && cols && (
        <div className={`ttable nodrag nowheel${open ? " scroll" : ""}`}>
          <table aria-label={t("Check-list de « {title} »", { title: node.title })}>
            <thead>
              <tr>
                <th scope="col" title={t("{done}/{total} cochés", { done: prog.itemsDone, total: prog.itemsTotal })}>✓</th>
                {cols.map((h, k) => <th key={k} scope="col" title={h}>{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {checks.map((c) => (
                <tr key={c.id} className={c.is_done ? "done" : undefined}
                  onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
                  <td>
                    <input type="checkbox" checked={c.is_done} disabled={!canStatus}
                      aria-label={t("{label} : traité", { label: c.label })}
                      onChange={(e) => onCheck(node.id, c.id, e.target.checked)} />
                  </td>
                  {cols.map((_, k) => {
                    const v = c.cells ? (c.cells[k] ?? "") : k === 0 ? c.label : "";
                    return <td key={k} title={v}>{v}{k === 0 && c.is_blocking && <em className="blk" title={t("bloquant")}>!</em>}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          {hidden > 0 && (
            <button className="nodrag more" onClick={(e) => { e.stopPropagation(); onToggle(node.id); }}>
              {t("+ {n} autre(s)…", { n: hidden })}
            </button>
          )}
        </div>
      )}
      {node.checklist.length > 0 && !cols && (
        <ul className={`tchecks nodrag nowheel${open ? " scroll" : ""}`} aria-label={t("Check-list de « {title} »", { title: node.title })}>
          {checks.map((c) => (
            <li key={c.id} className={c.is_done ? "done" : undefined}>
              <label title={c.label} onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
                <input type="checkbox" checked={c.is_done} disabled={!canStatus}
                  onChange={(e) => onCheck(node.id, c.id, e.target.checked)} />
                <span>{c.label}</span>
                {c.is_blocking && <em className="blk" title={t("bloquant")}>!</em>}
              </label>
            </li>
          ))}
          {hidden > 0 && (
            <li className="more">
              <button className="nodrag" onClick={(e) => { e.stopPropagation(); onToggle(node.id); }}>
                {t("+ {n} autre(s)…", { n: hidden })}
              </button>
            </li>
          )}
        </ul>
      )}
      {who.length > 0 && (
        <div className="whos">
          {who.map((p) => (
            <span key={p.id} className={`who${p.lead ? " lead" : ""}`} title={p.lead ? t("{name} (responsable)", { name: p.name }) : p.name}>
              {p.lead && "★ "}{p.name}
              {canEdit && (
                <button className="nodrag x" aria-label={t("Retirer {name}", { name: p.name })}
                  onClick={(e) => { e.stopPropagation(); onUnassign(node.id, p.id); }}>×</button>
              )}
            </span>
          ))}
        </div>
      )}
      <button className="nodrag grow" aria-expanded={open}
        aria-label={open ? t("Replier « {title} »", { title: node.title }) : t("Afficher toutes les informations de « {title} »", { title: node.title })}
        title={open ? t("Replier la tuile") : t("Agrandir la tuile pour tout voir (double-clic aussi)")}
        onClick={(e) => { e.stopPropagation(); onToggle(node.id); }}>{open ? "▴" : "▾"}</button>
      <div className={`bar r-${prog.state}`}><b style={{ width: `${prog.pct}%` }} /></div>
      {(celebrate || cleared) && (
        <span className="burst" aria-hidden="true">{Array.from({ length: 10 }, (_, i) => <i key={i} />)}</span>
      )}
      {cleared && (
        <span className="comet" aria-hidden="true">
          <svg viewBox="0 0 48 48"><circle cx="24" cy="24" r="21" /><path d="M14 25l7 7 14-15" /></svg>
          <i />
        </span>
      )}
      <Handle type="source" position={Position.Right} isConnectable={canEdit} />
      {menuAt && <StatusMenu anchor={menuAt} current={node.status} title={node.title} onClose={closeMenu}
        onPick={(s) => onStatus(node.id, s)} />}
    </div>
  );
}

const nodeTypes = { card: TaskCard };

/** Cadre d'une tuile sur la carte, ou null tant qu'elle n'est pas mesurée. */
function rectOf(n: ReturnType<typeof useInternalNode>): Rect | null {
  if (!n) return null;
  const { x, y } = n.internals.positionAbsolute;
  return { x, y, w: n.measured.width ?? W, h: n.measured.height ?? H };
}

/**
 * Lien parent → sous-tâche. Au repos, un éventail de courbes : toutes les sous-tâches du parent
 * partent du même point et se courbent sur la même distance, sans croisements (web/src/edgeRoute.ts).
 * Pendant un déplacement en bloc, il ondule comme un tentacule autour du même tracé.
 */
function TentacleEdge({ id, source, target, sourceX, sourceY, targetX, targetY, markerEnd, interactionWidth, data, style }: EdgeProps) {
  const w = waves.get(target);
  const a = rectOf(useInternalNode(source)), b = rectOf(useInternalNode(target));
  // Pli commun de la fratrie, relu à chaque mouvement d'une tuile (glisser compris).
  const kids = useInternalNodes((data as { siblings?: string[] } | undefined)?.siblings ?? NO_IDS);
  const bend = a ? sharedBend(a.x + a.w, kids.map((k) => k.internals.positionAbsolute.x - HANDLE)) : null;
  // Sous-tâche posée à gauche de son parent : une courbe entre les côtés en vis-à-vis.
  const aside = () => {
    if (!a || !b) return curve({ x: sourceX, y: sourceY, side: "right" }, { x: targetX, y: targetY, side: "left" }).path;
    const s = facingSides(a, b);
    return curve(s.from, s.to).path;
  };
  const path = w && w.amp > 0.05 ? tentaclePath(sourceX, sourceY, targetX, targetY, w, bend)
    : fanPath(sourceX, sourceY, targetX, targetY, bend) ?? aside();
  return <BaseEdge id={id} path={path} markerEnd={markerEnd} interactionWidth={interactionWidth} className={w ? "tentacle" : "fan"} style={style} />;
}
const NO_IDS: string[] = [];
/** Les poignées dépassent un peu des tuiles : le pli se mesure entre poignées. */
const HANDLE = 9;

/**
 * Lien de dépendance (pointillés) : une courbe entre les côtés des deux tuiles qui se font face,
 * pour ne plus faire le tour de la tuile quand celle qui doit finir avant est en dessous ou à droite.
 */
function DependencyEdge({ id, source, target, sourceX, sourceY, targetX, targetY, markerEnd, interactionWidth, label }: EdgeProps) {
  const a = rectOf(useInternalNode(source)), b = rectOf(useInternalNode(target));
  const { path, mid } = a && b ? (() => { const s = facingSides(a, b); return curve(s.from, s.to); })()
    : curve({ x: sourceX, y: sourceY, side: "right" }, { x: targetX, y: targetY, side: "left" });
  return <BaseEdge id={id} path={path} markerEnd={markerEnd} interactionWidth={interactionWidth}
    label={label} labelX={mid.x} labelY={mid.y} labelBgPadding={[4, 2]} labelBgBorderRadius={4} />;
}

const edgeTypes = { tentacle: TentacleEdge, dependency: DependencyEdge };

/** Pas d'animation pour qui l'a coupée dans son système, dans le thème ou dans la personnalisation. */
function calm(): boolean {
  if (!MAP_MOVE.animation) return true;
  if (typeof document !== "undefined" && document.documentElement.dataset.motion === "off") return true;
  return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function descendantsOf(id: string, all: PlanNode[]): Set<string> {
  const out = new Set<string>([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const n of all) if (n.parent_id && out.has(n.parent_id) && !out.has(n.id)) { out.add(n.id); grew = true; }
  }
  return out;
}

const errorText = (e: Error) =>
  e instanceof ApiError && e.status === 403 ? t("Votre rôle ne permet pas de modifier la carte.")
    : e instanceof ApiError && e.status === 409 ? t("La carte a été modifiée entre-temps, elle est rechargée.") : e.message;

function Map_({ projectId, canEdit, canCheck = false, onChrono }: { projectId: string; canEdit: boolean; canCheck?: boolean; onChrono?: () => void }) {
  // Vue choisie (carte, liste, tableau, calendrier) : toutes lisent les mêmes tâches.
  const [view, setView] = useStored<WorkView>("mm.vue", "carte", isWorkView);
  const [filter, setFilter] = useState<Filter>(NO_FILTER);
  // Ce que la vue affichée exporte (tâches filtrées, colonnes) ; la carte exporte tout.
  const [exportScope, setExportScope] = useState<ExportScope | null>(null);
  useEffect(() => setFilter(NO_FILTER), [projectId]);
  // Le statut se change avec le droit de suivre l'avancement : le technicien le peut, le lecteur non.
  const canStatus = canEdit || canCheck;
  const qc = useQueryClient();
  const flow = useReactFlow<Card>();
  // Pas de relecture pendant un glisser : la tuile ne doit pas sauter sous la souris.
  const dragging = useRef(false);
  const live = () => (dragging.current ? false : LIVE_MS);
  const { data = NONE, isPending, error } = useQuery({ queryKey: ["nodes", projectId], queryFn: () => api.nodes(projectId), refetchInterval: live });
  const deps = useQuery({ queryKey: ["deps", projectId], queryFn: () => api.dependencies(projectId), refetchInterval: live });
  const directory = useQuery({ queryKey: ["directory"], queryFn: api.directory });
  const commentCounts = useQuery({ queryKey: ["comment-counts", projectId], queryFn: () => api.commentCounts(projectId), refetchInterval: live });
  // Chemin critique de la chronologie, surligné sur les tuiles si on le demande.
  const [showCrit, setShowCrit] = useState(() => localStorage.getItem(CRIT_KEY) !== "0");
  // Liens de dépendance (pointillés « avant ») : affichés par défaut, masquables quand la carte est chargée.
  const [showDeps, setShowDeps] = useState(() => localStorage.getItem("mm.carte.dependances") !== "0");
  useEffect(() => { try { localStorage.setItem("mm.carte.dependances", showDeps ? "1" : "0"); } catch { /* choix pour la visite */ } }, [showDeps]);
  useEffect(() => { localStorage.setItem(CRIT_KEY, showCrit ? "1" : "0"); }, [showCrit]);
  const sched = useQuery({ queryKey: ["schedule", projectId, false], queryFn: () => api.schedule(projectId), enabled: showCrit });
  const critical = useMemo(
    () => {
      const items = showCrit ? sched.data?.items ?? [] : [];
      const parents = new Set(items.map((i) => i.parent_id));
      return new Set(items.filter((i) => i.critical && !parents.has(i.id)).map((i) => i.id));
    },
    [sched.data, showCrit],
  );
  const [selected, setSelected] = useState<string | null>(null);
  const [pendingLink, setPendingLink] = useState<{ source: string; target: string } | null>(null);
  const [hoverTarget, setHoverTarget] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [focus, setFocus] = useState<Focus>(null);
  const [todoOpen, setTodoOpen] = useState(false);
  // Petite fenêtre ouverte depuis la barre d'outils : personnes à glisser ou aide.
  // Elle passe par Popover, qui la garde entière à l'écran même quand le bouton touche un bord.
  const [pop, setPop] = useState<"people" | "help" | null>(null);
  const peopleBtn = useRef<HTMLButtonElement>(null), helpBtn = useRef<HTMLButtonElement>(null);
  const closePop = useCallback(() => setPop(null), []);
  // Phases qui viennent d'atteindre 100 % : petite fête sur la tuile et message lu par les lecteurs d'écran.
  const [party, setParty] = useState<Set<string>>(new Set());
  const [cheer, setCheer] = useState("");
  const lastPct = useRef<Map<string, number | null> | null>(null);
  useEffect(() => {
    if (isPending) return;
    const now = new Map(data.filter((n) => n.kind === "phase").map((n) => [n.id, phasePercent(n, data, prog)]));
    const before = lastPct.current;
    lastPct.current = now;
    if (!before) return; // premier affichage : on ne fête pas ce qui était déjà fini
    const reached = data.filter((n) => n.kind === "phase" && now.get(n.id) === 100 && before.has(n.id) && before.get(n.id) !== 100);
    if (!reached.length) return;
    setParty((p) => new Set([...p, ...reached.map((n) => n.id)]));
    setCheer(reached.length === 1 ? t("Phase « {title} » terminée à 100 %. Bravo !", { title: reached[0].title })
      : t("{n} phases terminées à 100 %. Bravo !", { n: reached.length }));
    const ids = reached.map((n) => n.id);
    const timer = window.setTimeout(() => {
      setParty((p) => { const next = new Set(p); ids.forEach((id) => next.delete(id)); return next; });
      setCheer("");
    }, 3200);
    return () => window.clearTimeout(timer);
  }, [data, isPending]);
  useEffect(() => { lastPct.current = null; }, [projectId]);
  // Check-list d'une tâche entièrement cochée (depuis la tuile, le panneau ou un collègue) : la comète passe.
  const [cleared, setCleared] = useState<Set<string>>(new Set());
  const lastDone = useRef<Map<string, boolean> | null>(null);
  useEffect(() => {
    if (isPending) return;
    const { now, ids } = newlyCleared(lastDone.current, data);
    lastDone.current = now;
    if (!ids.length) return;
    setCleared((c) => new Set([...c, ...ids]));
    const first = data.find((n) => n.id === ids[0]);
    setCheer(ids.length === 1 ? t("Check-list de « {title} » terminée. Bravo !", { title: first?.title ?? "" })
      : t("{n} check-lists terminées. Bravo !", { n: ids.length }));
    const timer = window.setTimeout(() => {
      setCleared((c) => { const next = new Set(c); ids.forEach((id) => next.delete(id)); return next; });
      setCheer("");
    }, 2600);
    return () => window.clearTimeout(timer);
  }, [data, isPending]);
  useEffect(() => { lastDone.current = null; }, [projectId]);
  const reload = useCallback(() => {
    qc.invalidateQueries({ queryKey: ["nodes", projectId] });
    qc.invalidateQueries({ queryKey: ["deps", projectId] });
  }, [qc, projectId]);
  const fail = useCallback((e: Error) => { setMessage(errorText(e)); reload(); }, [reload]);
  const depList = deps.data ?? NO_DEPS;
  const byId = useMemo(() => new Map(data.map((n) => [n.id, n])), [data]);
  const nameOf = (id: string) => directory.data?.find((p) => p.id === id)?.display_name ?? "?";
  const prog = useMemo(() => computeProgress(data), [data]);
  const tinted = useMemo(() => tints(data), [data]);
  const total = useMemo(() => overall(data, prog), [data, prog]);
  const work = useMemo(() => workByPerson(data, prog), [data, prog]);

  /**
   * Filtre par personne : ses tâches ressortent, leurs tâches maîtres restent lisibles
   * pour garder le contexte, le reste s'efface.
   */
  const looks = useMemo(() => {
    const out = new Map<string, CardData["look"]>();
    if (!focus) return out;
    const kids = new Set(data.map((n) => n.parent_id));
    const hit = (n: PlanNode) => focus === NOBODY
      ? !n.assignees.length && !kids.has(n.id) && n.status !== "termine"
      : n.assignees.some((a) => a.user_id === focus);
    for (const n of data) out.set(n.id, "dim");
    for (const n of data.filter(hit)) {
      out.set(n.id, "focus");
      for (let p = n.parent_id ? byId.get(n.parent_id) : undefined; p; p = p.parent_id ? byId.get(p.parent_id) : undefined) {
        if (out.get(p.id) === "dim") out.set(p.id, "trail");
      }
    }
    return out;
  }, [focus, data, byId]);

  const actions = useMapActions(projectId);
  const history = useHistory(projectId);
  const [notice, setNotice] = useState<{ message: string; step: Step } | null>(null);
  const [trashOpen, setTrashOpen] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [drawPanel, setDrawPanel] = useState<HTMLElement | null>(null);
  const annotations = useAnnotations(projectId, LIVE_MS);
  const annoList = annotations.data ?? [];
  useEffect(() => history.onNotice(setNotice), [history]);
  const closeNotice = useCallback(() => setNotice(null), []);
  const run = useCallback(async (how: "undo" | "redo") => {
    const err = await (how === "undo" ? history.undo() : history.redo());
    setMessage(err ?? "");
  }, [history]);
  // Ctrl+Z / Cmd+Z annule, Ctrl+Y ou Ctrl+Maj+Z rétablit. Dans un champ de saisie, le navigateur garde la main.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || typing(e.target)) return;
      const k = e.key.toLowerCase();
      if (k === "z" && !e.shiftKey) { e.preventDefault(); void run("undo"); }
      else if (k === "y" || (k === "z" && e.shiftKey)) { e.preventDefault(); void run("redo"); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [run]);

  const ok = () => setMessage("");
  const assign = useMutation({
    mutationFn: ({ nodeId, personId }: { nodeId: string; personId: string }) => {
      const n = byId.get(nodeId);
      if (!n) return Promise.resolve();
      return actions.assign(n, personId, nameOf(personId));
    },
    onSuccess: ok, onError: fail,
  });
  const unassign = useMutation({
    mutationFn: ({ nodeId, personId }: { nodeId: string; personId: string }) => {
      const n = byId.get(nodeId);
      if (!n) return Promise.resolve();
      return actions.unassign(n, personId, nameOf(personId));
    },
    onSuccess: ok, onError: fail,
  });
  // Référence stable : la fonction est passée aux tuiles sans les recalculer à chaque rendu.
  const assignRef = useRef(assign.mutate);
  assignRef.current = assign.mutate;
  const onAssign = useCallback((nodeId: string, personId: string) => assignRef.current({ nodeId, personId }), []);
  const unassignRef = useRef(unassign.mutate);
  unassignRef.current = unassign.mutate;
  const onUnassign = useCallback((nodeId: string, personId: string) => unassignRef.current({ nodeId, personId }), []);
  // Statut choisi depuis la tuile : même circuit que le panneau, donc une étape d'annulation par changement.
  const setStatus = useMutation({
    mutationFn: async ({ nodeId, status }: { nodeId: string; status: Status }) => {
      const n = byId.get(nodeId);
      if (n && n.status !== status) await actions.patch(n, { status });
    },
    onSuccess: ok, onError: fail,
  });
  const statusRef = useRef(setStatus.mutate);
  statusRef.current = setStatus.mutate;
  const onStatus = useCallback((nodeId: string, status: Status) => statusRef.current({ nodeId, status }), []);
  // Case cochée sur la tuile : affichée tout de suite, enregistrée ensuite (une étape Ctrl+Z).
  const check = useMutation({
    mutationFn: async ({ nodeId, itemId, done }: { nodeId: string; itemId: string; done: boolean }) => {
      const n = byId.get(nodeId), item = n?.checklist.find((c) => c.id === itemId);
      if (!n || !item || item.is_done === done) return;
      qc.setQueryData<PlanNode[]>(["nodes", projectId], (all) => all?.map((x) => (x.id !== nodeId ? x
        : { ...x, checklist: x.checklist.map((c) => (c.id === itemId ? { ...c, is_done: done } : c)) })));
      await actions.toggleItem(n, item, done);
    },
    onSuccess: ok, onError: fail,
  });
  const checkRef = useRef(check.mutate);
  checkRef.current = check.mutate;
  const onCheck = useCallback((nodeId: string, itemId: string, done: boolean) => checkRef.current({ nodeId, itemId, done }), []);
  // Les mêmes coches dans les vues en lignes (Arbre, Liste, Tableau, Charge).
  const listActions = useMemo(() => ({ onCheck: canStatus ? onCheck : undefined, cleared }), [canStatus, onCheck, cleared]);
  const [sizes, setSizes] = useState<Map<string, number>>(() => new Map());
  // Tuiles agrandies : toutes les informations visibles, gardées d'une visite à l'autre.
  const [opened, setOpened] = useState<Set<string>>(() => readOpen(localStorage.getItem(OPEN_KEY(projectId))));
  useEffect(() => { setOpened(readOpen(localStorage.getItem(OPEN_KEY(projectId)))); }, [projectId]);
  const saveOpen = useCallback((next: Set<string>) => {
    try { localStorage.setItem(OPEN_KEY(projectId), JSON.stringify([...next])); } catch { /* stockage refusé : tant pis */ }
    return next;
  }, [projectId]);
  const idsRef = useRef<string[]>([]);
  idsRef.current = data.map((n) => n.id);
  const onToggle = useCallback((id: string) => setOpened((o) => saveOpen(toggleOpen(o, id, idsRef.current))), [saveOpen]);
  const allOpen = data.length > 0 && data.every((n) => opened.has(n.id));
  const move = useMutation({
    mutationFn: ({ id, parent }: { id: string; parent: string | null }) => {
      const n = byId.get(id);
      if (!n) return Promise.resolve();
      return actions.move(n, parent, data);
    },
    onSuccess: ok, onError: fail,
  });
  const savePos = useMutation({
    mutationFn: ({ positions, label }: { positions: { id: string; x: number | null; y: number | null }[]; label?: string }) =>
      actions.place(positions, data, label),
    onError: fail,
  });
  const resetPos = useMutation({ mutationFn: () => actions.resetLayout(data), onSuccess: ok, onError: fail });
  const addDep = useMutation({
    mutationFn: (d: Dependency) => actions.addDependency(d, data),
    onSuccess: ok, onError: fail,
  });
  const removeDep = useMutation({ mutationFn: (d: Dependency) => actions.removeDependency(d, data), onSuccess: ok, onError: fail });
  const addPhase = useMutation({
    mutationFn: () => actions.create({ parent_id: null, kind: "phase", title: t("Nouvelle phase") }),
    onSuccess: (n) => { ok(); setSelected(n.id); }, onError: fail,
  });

  // Tuiles et liens calculés depuis les données ; la position suit la souris pendant un glisser.
  const graph = useMemo(() => {
    const names = new Map((directory.data ?? []).map((p: Person) => [p.id, p.display_name]));
    const waiting = new Map<string, string[]>();
    for (const d of depList) {
      const before = byId.get(d.depends_on_id);
      if (before && before.status !== "termine") waiting.set(d.node_id, [...(waiting.get(d.node_id) ?? []), before.title]);
    }
    const kidCount = new Map<string, number>();
    for (const n of data) if (n.parent_id) kidCount.set(n.parent_id, (kidCount.get(n.parent_id) ?? 0) + 1);
    // Disposition automatique à la taille réelle des tuiles : une tuile agrandie ne recouvre plus ses voisines.
    const heightOf = (n: PlanNode) => {
      const open = opened.has(n.id), kids = kidCount.get(n.id) ?? 0;
      const facts = open ? tileFacts(n, prog.get(n.id)!, { kids, waiting: waiting.get(n.id) ?? [], critical: critical.has(n.id), people: n.assignees.map((a) => ({ name: a.user_id, lead: a.is_lead })) }).length : 0;
      return sizes.get(n.id) ?? tileHeight(open, facts, n.assignees.length, n.checklist.length, !!n.checklist_columns?.length);
    };
    const pos = placeAll(data, heightOf, (n) => tileWidth(n, opened.has(n.id)));
    const nodes: Card[] = data.map((n) => ({
      id: n.id, type: "card", position: pos.get(n.id) ?? { x: 0, y: 0 }, draggable: canEdit,
      // Une tuile agrandie passe devant ses voisines, qu'elle peut recouvrir.
      zIndex: opened.has(n.id) ? 10 : undefined,
      data: {
        node: n, prog: prog.get(n.id)!, kids: kidCount.get(n.id) ?? 0, look: looks.get(n.id) ?? "",
        who: n.assignees.map((a) => ({ id: a.user_id, name: names.get(a.user_id) ?? "?", lead: a.is_lead })),
        waiting: waiting.get(n.id) ?? [], critical: critical.has(n.id), canEdit, canStatus, open: opened.has(n.id), dropTarget: false, celebrate: party.has(n.id),
        cleared: cleared.has(n.id), tint: tinted.get(n.id) ?? null, comments: commentCounts.data?.[n.id] ?? 0, onStatus, onToggle, onCheck, onAssign, onUnassign,
      },
    }));
    // Avec le filtre par personne, un lien s'estompe dès qu'un de ses deux bouts est estompé.
    const faded = (a: string, b: string) => looks.get(a) === "dim" || looks.get(b) === "dim";
    const siblings = new Map<string, string[]>();
    for (const n of data) if (n.parent_id) siblings.set(n.parent_id, [...(siblings.get(n.parent_id) ?? []), n.id]);
    const edges: Edge[] = [
      ...data.filter((n) => n.parent_id).map((n) => ({
        id: `p:${n.parent_id}:${n.id}`, source: n.parent_id as string, target: n.id, type: "tentacle",
        data: { siblings: siblings.get(n.parent_id as string) },
        // Le lien prend la couleur de la branche qu'il ouvre.
        ...(tinted.get(n.id) ? { style: { ["--c" as string]: tinted.get(n.id)!.color } } : {}),
        className: [faded(n.parent_id as string, n.id) ? "dim" : "", tinted.get(n.id) ? "tinted" : ""].filter(Boolean).join(" ") || undefined,
      })),
      ...(showDeps ? depList : NO_DEPS).map((d) => ({
        id: `d:${d.depends_on_id}:${d.node_id}`, source: d.depends_on_id, target: d.node_id, type: "dependency",
        className: faded(d.depends_on_id, d.node_id) ? "dep dim" : "dep", animated: true, markerEnd: { type: MarkerType.ArrowClosed },
        label: t("avant"),
      })),
    ];
    return { nodes, edges };
  }, [data, depList, showDeps, directory.data, commentCounts.data, byId, canEdit, canStatus, opened, onStatus, onToggle, onCheck, onAssign, onUnassign, prog, looks, critical, party, cleared, sizes, tinted]);

  // Les tâches mises en avant par le filtre sont cadrées à l'écran.
  useEffect(() => {
    if (!focus) return;
    const ids = [...looks].filter(([, l]) => l === "focus").map(([id]) => ({ id }));
    if (ids.length) window.setTimeout(() => void flow.fitView({ nodes: ids, duration: 450, padding: 0.3, maxZoom: 1.2 }), 60);
  }, [focus]); // eslint-disable-line react-hooks/exhaustive-deps
  const pick = useCallback((id: string) => {
    setSelected(id);
    void flow.fitView({ nodes: [{ id }], duration: 450, padding: 0.6, maxZoom: 1.2 });
  }, [flow]);

  // Palette de commandes : « aller à une tâche » la sélectionne et centre la carte dessus.
  useEffect(() => onFocusNode((id) => {
    setSelected(id);
    // La carte peut être encore en train de s'afficher : quelques essais avant d'abandonner le centrage.
    let tries = 0;
    const center = () => {
      const n = flow.getNode(id);
      if (!n) { if (++tries < 10) window.setTimeout(center, 150); return; }
      const w = n.measured?.width ?? W, h = n.measured?.height ?? H;
      void flow.setCenter(n.position.x + w / 2, n.position.y + h / 2, { zoom: Math.max(flow.getZoom(), 1), duration: 400 });
    };
    center();
  }), [flow]);

  const [nodes, setNodes, onNodesChangeRaw] = useNodesState<Card>([]);
  // Hauteurs mesurées par le navigateur : la disposition automatique s'y ajuste, sans chevauchement.
  const measuredRef = useRef(new Map<string, number>());
  const sizeTimer = useRef(0);
  const onNodesChange = useCallback((changes: NodeChangeset<Card>) => {
    let changed = false;
    for (const c of changes.getByType("dimensions")) {
      if (!c.dimensions) continue;
      const h = Math.round(c.dimensions.height);
      if (Math.abs((measuredRef.current.get(c.id) ?? -99) - h) > 2) { measuredRef.current.set(c.id, h); changed = true; }
    }
    if (changed) {
      window.clearTimeout(sizeTimer.current);
      sizeTimer.current = window.setTimeout(() => {
        setSizes(new Map(measuredRef.current));
        // Premier affichage : la carte est recadrée une fois les tuiles à leur taille réelle
        // (polices chargées comprises), tant que l'utilisateur n'a pas bougé la vue lui-même.
        if (Date.now() < fitUntil.current) window.setTimeout(() => void flow.fitView({ padding: 0.06 }), 40);
      }, 30);
    }
    onNodesChangeRaw(changes);
  }, [onNodesChangeRaw, flow]);
  const fitUntil = useRef(Date.now() + 2500);
  useEffect(() => { fitUntil.current = Date.now() + 2500; measuredRef.current = new Map(); setSizes(new Map()); }, [projectId]);

  // --- Déplacement en bloc --------------------------------------------------------------------
  // Réglage de l'utilisateur, sinon celui de l'installation ; Alt inverse le temps d'un glisser.
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const dragMode: DragMode = me.data?.drag_mode ?? MAP_MOVE.drag;
  const saveMode = useMutation({
    mutationFn: (m: DragMode) => api.savePreferences({ drag_mode: m }),
    onSuccess: (u) => qc.setQueryData(["me"], u),
    onError: fail,
  });
  /** Tuiles saisies et départ de chacune, pour calculer le décalage pendant le glisser. */
  const grab = useRef<{ starts: Map<string, Vec>; block: boolean } | null>(null);
  const octopus = useMemo(() => new Octopus(
    (positions) => setNodes((prev) => prev.map((n) => {
      const p = positions.get(n.id);
      // Au-dessus des autres tuiles le temps du trajet, comme la tuile saisie
      return p ? { ...n, position: p, className: "suit", zIndex: 1000 } : n;
    })),
    () => setNodes((prev) => prev.map((n) => (n.className ? { ...n, className: undefined, zIndex: undefined } : n))),
  ), [setNodes]);
  useEffect(() => () => octopus.stop(), [octopus]);

  // Données relues pendant que la grappe finit de se poser : les sous-tâches gardent leur place animée.
  useEffect(() => {
    setNodes((prev) => {
      if (!octopus.running) return graph.nodes;
      const now = new Map(prev.map((n) => [n.id, n]));
      return graph.nodes.map((n) => (octopus.has(n.id) && now.get(n.id) ? { ...n, position: now.get(n.id)!.position, className: "suit", zIndex: 1000 } : n));
    });
  }, [graph.nodes, octopus, setNodes]);
  const shown = useMemo(
    () => nodes.map((n) => (n.id === hoverTarget ? { ...n, data: { ...n.data, dropTarget: true } } : n)),
    [nodes, hoverTarget],
  );

  /**
   * Tuile sous le centre de celle qu'on glisse, si on peut s'y rattacher (ni elle-même, ni une de
   * ses sous-tâches). Le centre, et pas un simple chevauchement, pour éviter les rattachements
   * involontaires quand on range la carte.
   */
  const targetUnder = useCallback((dragged: Card): string | null => {
    const forbidden = descendantsOf(dragged.id, data);
    const cx = dragged.position.x + (dragged.measured?.width ?? W) / 2;
    const cy = dragged.position.y + (dragged.measured?.height ?? H) / 2;
    const hit = flow.getNodes().find((n) => {
      if (forbidden.has(n.id)) return false;
      const w = n.measured?.width ?? W, h = n.measured?.height ?? H;
      return cx >= n.position.x && cx <= n.position.x + w && cy >= n.position.y && cy <= n.position.y + h;
    });
    return hit ? hit.id : null;
  }, [flow, data]);

  function onNodeDragStart(e: MouseEvent | TouchEvent, dragged: Card, moving: Card[]) {
    dragging.current = true;
    const list = moving.length ? moving : [dragged];
    const block = (dragMode === "bloc") !== ("altKey" in e && e.altKey);
    grab.current = { starts: new Map(list.map((n) => [n.id, { ...n.position }])), block };
    if (!block) return;
    const followers = followersOf(list.map((n) => n.id), new Map(data.map((n) => [n.id, n.parent_id])));
    const at = new Map(flow.getNodes().map((n) => [n.id, n.position]));
    octopus.start(
      [...followers].filter(([id]) => at.has(id)).map(([id, depth]) => ({ id, depth, start: { ...at.get(id)! } })),
      !calm(),
    );
  }

  function onNodeDrag(_: unknown, dragged: Card) {
    setHoverTarget(targetUnder(dragged));
    const start = grab.current?.starts.get(dragged.id);
    if (start && octopus.running) octopus.drag({ x: dragged.position.x - start.x, y: dragged.position.y - start.y });
  }

  function onNodeDragStop(_: unknown, dragged: Card, moved: Card[]) {
    dragging.current = false;
    setHoverTarget(null);
    const g = grab.current;
    grab.current = null;
    const target = moved.length <= 1 ? targetUnder(dragged) : null;
    if (target) octopus.stop(); // rattachement : la carte est relue, la grappe se replace avec son parent
    const followers = target ? new Map<string, Vec>() : octopus.running ? octopus.release() : new Map<string, Vec>();
    if (target) {
      const tg = byId.get(target), n = byId.get(dragged.id);
      if (n && tg && n.parent_id !== target) {
        move.mutate({ id: n.id, parent: target });
        return;
      }
      setNodes(graph.nodes); // déjà son parent : la tuile reprend sa place
      return;
    }
    const tiles = (moved.length ? moved : [dragged]).map((m) => ({ id: m.id, x: Math.round(m.position.x), y: Math.round(m.position.y) }));
    const byIdNow = new Map(flow.getNodes().map((n) => [n.id, n.position]));
    const extra: { id: string; x: number; y: number }[] = [];
    if (g?.block) {
      // Sous-tâches placées à la main : leur nouvelle place est enregistrée avec la tuile saisie.
      // Celles qui suivent déjà leur parent n'ont rien à enregistrer.
      for (const [id, p] of followers) {
        const n = byId.get(id);
        if (n && n.x !== null && n.y !== null) extra.push({ id, x: Math.round(p.x), y: Math.round(p.y) });
      }
    } else if (g) {
      // Tuile seule : les sous-tâches qui suivaient leur parent sont épinglées là où elles sont.
      const grabbed = followersOf(tiles.map((m) => m.id), new Map(data.map((n) => [n.id, n.parent_id])));
      for (const id of grabbed.keys()) {
        const n = byId.get(id), p = byIdNow.get(id);
        if (n && p && (n.x === null || n.y === null)) extra.push({ id, x: Math.round(p.x), y: Math.round(p.y) });
      }
    }
    const n = byId.get(dragged.id);
    const carried = g?.block ? followers.size : 0;
    const label = n && carried && tiles.length === 1
      ? t("déplacer {title} avec {n} sous-tâche(s)", { title: t("« {title} »", { title: n.title }), n: carried }) : undefined;
    savePos.mutate({ positions: [...tiles, ...extra], label });
  }

  function onConnect(c: Connection) {
    if (!c.source || !c.target || c.source === c.target) return;
    setPendingLink({ source: c.source, target: c.target });
  }

  function onEdgeClick(_: unknown, edge: Edge) {
    if (!canEdit) return;
    const s = byId.get(edge.source), tg = byId.get(edge.target);
    if (!s || !tg) return;
    if (edge.id.startsWith("d:")) {
      if (confirm(t("Supprimer la dépendance « {a} » avant « {b} » ?", { a: s.title, b: tg.title }))) {
        removeDep.mutate({ node_id: tg.id, depends_on_id: s.id });
      }
    } else if (confirm(t("Détacher « {a} » de « {b} » ? Elle passe à la racine de la carte, avec ses sous-tâches.", { a: tg.title, b: s.title }))) {
      move.mutate({ id: tg.id, parent: null });
    }
  }

  const people = (directory.data ?? []).filter((p) => p.display_name !== "Compte supprimé");

  if (isPending) return <p>{t("Chargement de la carte…")}</p>;
  if (error) return <p className="err">{t("Impossible de charger la carte : {error}", { error: error.message })}</p>;

  const hot = total.blocked > 0 || total.late > 0;
  const summary = [
    t("{done}/{total} tâches terminées", { done: total.tasksDone, total: total.tasksTotal }),
    total.itemsTotal > 0 ? t("{done}/{total} points cochés", { done: total.itemsDone, total: total.itemsTotal }) : "",
    total.blocked > 0 ? t("{n} bloquée(s)", { n: total.blocked }) : "",
    total.late > 0 ? t("{n} en retard", { n: total.late }) : "",
  ].filter(Boolean).join(" · ");
  const tip = (text: string, keys?: string) => (keys ? `${text} (${keys})` : text);
  const tools = (
    <div className="mapbar" role="toolbar" aria-label={t("Outils de la carte")}>
      <ViewSwitch view={view} onView={(v) => { setView(v); setTodoOpen(false); setPop(null); }} onChrono={onChrono} />
      <span className="tsep" aria-hidden="true" />
      {data.length > 0 && (
        <button className={`progchip${todoOpen ? " on" : ""}${hot ? " hot" : ""}`} aria-expanded={todoOpen}
          aria-label={`${t("Avancement de l'intervention : {pct} %", { pct: total.pct })}. ${summary}. ${t("À faire par intervenant")}`}
          title={t("Avancement de l'intervention : {pct} %. Cliquez pour voir ce qui reste à faire par intervenant.", { pct: total.pct })}
          onClick={() => { setTodoOpen((v) => !v); setTrashOpen(false); setPop(null); }}>
          <ProgressRing pct={total.pct} state={total.pct >= 100 ? "termine" : total.pct > 0 ? "en_cours" : "a_faire"} size={28}
            label={t("Avancement de l'intervention : {pct} %", { pct: total.pct })} />
          <span className="pc-txt">{summary}</span>
          <span className="pc-short">{t("{done}/{total}", { done: total.tasksDone, total: total.tasksTotal })}{total.blocked > 0 && <b>{t(" · ⚠ {n}", { n: total.blocked })}</b>}</span>
        </button>
      )}
      <span className="tsep" aria-hidden="true" />
      <UndoRedo history={history} onRun={run} />
      <span className="tsep" aria-hidden="true" />
      {view !== "carte" && view !== "arbre" && view !== "charge" && view !== "recette" && (
        <FilterBar filter={filter} onChange={setFilter} meId={me.data?.id}
          people={people.map((p) => ({ id: p.id, name: p.display_name }))} />
      )}
      {view === "carte" && <>
      <button className={`btn ghost small tb${showCrit ? " on" : ""}`} aria-pressed={showCrit} onClick={() => setShowCrit((v) => !v)}
        aria-label={t("Chemin critique")}
        title={t("Entourer les tâches qui fixent la fin de l'intervention (voir l'onglet Chronologie)")}>
        <Icon name="route" /><span className="lbl key">{t("Chemin critique")}</span>
      </button>
      {depList.length > 0 && (
        <button className={`btn ghost small tb${showDeps ? " on" : ""}`} aria-pressed={showDeps} onClick={() => setShowDeps((v) => !v)}
          aria-label={showDeps ? t("Masquer les dépendances") : t("Afficher les dépendances")}
          title={t("Afficher ou masquer les liens en pointillés « avant » entre tâches ({n})", { n: depList.length })}>
          <Icon name="links" /><span className="lbl">{t("Dépendances")}</span>
        </button>
      )}
      {data.length > 0 && (
        <button className={`btn ghost small tb${allOpen ? " on" : ""}`} aria-pressed={allOpen}
          aria-label={allOpen ? t("Replier les tuiles") : t("Agrandir les tuiles")}
          onClick={() => setOpened(saveOpen(allOpen ? new Set() : new Set(data.map((n) => n.id))))}
          title={`${allOpen ? t("Replier les tuiles") : t("Agrandir les tuiles")}. ${t("Chaque tuile s'agrandit aussi seule, avec sa flèche ou un double-clic")}`}>
          <Icon name={allOpen ? "collapse" : "expand"} /><span className="lbl">{allOpen ? t("Replier") : t("Agrandir")}</span>
        </button>
      )}
      {canEdit && data.length > 0 && (
        <>
          <button className={`btn ghost small tb${dragMode === "bloc" ? " on" : ""}`} aria-pressed={dragMode === "bloc"} disabled={saveMode.isPending}
            aria-label={dragMode === "bloc" ? t("Déplacer : avec les sous-tâches") : t("Déplacer : tuile seule")}
            onClick={() => saveMode.mutate(dragMode === "bloc" ? "tuile" : "bloc")}
            title={dragMode === "bloc"
              ? t("Une tâche déplacée emporte ses sous-tâches. Maintenez Alt pendant le glisser pour ne bouger que la tuile. Cliquez pour changer.")
              : t("Seule la tuile saisie bouge. Maintenez Alt pendant le glisser pour emporter ses sous-tâches. Cliquez pour changer.")}>
            <Icon name={dragMode === "bloc" ? "block" : "tile"} />
            <span className="lbl">{dragMode === "bloc" ? t("Avec sous-tâches") : t("Tuile seule")}</span>
          </button>
          <button className="btn ghost small tb" disabled={resetPos.isPending} aria-label={t("Réorganiser")}
            title={t("Replacer toutes les tuiles en arbre, sans croisement de liens")}
            onClick={() => { if (confirm(t("Replacer toutes les tuiles automatiquement ?"))) resetPos.mutate(); }}>
            <Icon name="tree" /><span className="lbl key">{t("Réorganiser")}</span>
          </button>
          <span className="popwrap">
            <button ref={peopleBtn} className={`btn ghost small tb${pop === "people" ? " on" : ""}`} aria-expanded={pop === "people"} aria-haspopup="dialog"
              aria-label={t("Affecter des personnes")} title={t("Intervenants à glisser sur une tâche pour les affecter")}
              onClick={() => setPop((v) => (v === "people" ? null : "people"))}>
              <Icon name="assign" /><span className="lbl">{t("Affecter")}</span>
            </button>
            {pop === "people" && peopleBtn.current && (
              <Popover anchor={peopleBtn.current} onClose={closePop} label={t("Intervenants à glisser sur une tâche")} className="pop">
                <p className="note small">{t("Glissez une ou plusieurs personnes sur une tâche pour les affecter.")}</p>
                <div className="pills">
                  {people.map((p) => (
                    <span key={p.id} className="pill" data-initials={initials(p.display_name)} draggable title={t("Glisser sur une tâche pour l'affecter à {name}", { name: p.display_name })}
                      onDragStart={(e) => { e.dataTransfer.setData(PERSON, p.id); e.dataTransfer.effectAllowed = "link"; }}>
                      {p.display_name}
                    </span>
                  ))}
                </div>
              </Popover>
            )}
          </span>
        </>
      )}
      {data.length > 0 && (
        <select className="focussel" aria-label={t("Mettre en avant")} title={t("Mettre en avant les tâches d'un intervenant")}
          value={focus ?? ""} onChange={(e) => setFocus(e.target.value || null)}>
          <option value="">{t("Toutes les tâches")}</option>
          {work.filter((w) => w.id).map((w) => (
            <option key={w.id} value={w.id!}>{t("{name} ({pct} %)", { name: nameOf(w.id!), pct: w.pct })}</option>
          ))}
          {work.some((w) => !w.id) && <option value={NOBODY}>{t("Tâches sans intervenant")}</option>}
        </select>
      )}
      </>}
      {view === "carte" && canEdit && (
        <button className={`btn ghost small tb${drawing ? " on" : ""}`} aria-pressed={drawing} aria-label={t("Dessiner")}
          title={t("Dessiner à main levée (souris, stylet ou doigt) : l'application reconnaît formes, flèches, tableaux et écriture, puis met au propre")}
          onClick={() => { setDrawing((v) => !v); setPop(null); setTodoOpen(false); setTrashOpen(false); }}>
          <Icon name="pen" /><span className="lbl key">{t("Dessiner")}</span>
        </button>
      )}
      <ExportMenu projectId={projectId} scope={view === "carte" || view === "recette" ? { view: "carte", filtered: false } : exportScope} onError={setMessage} />
      {canEdit && (
        <button className={`btn ghost small tb${trashOpen ? " on" : ""}`} aria-expanded={trashOpen} aria-label={t("Corbeille")}
          onClick={() => { setTrashOpen((v) => !v); setTodoOpen(false); setPop(null); }}
          title={t("Tâches supprimées, restaurables pendant le délai de conservation")}>
          <Icon name="trash" /><span className="lbl">{t("Corbeille")}</span>
        </button>
      )}
      <span className="popwrap">
        <button ref={helpBtn} className={`btn ghost small tb${pop === "help" ? " on" : ""}`} aria-expanded={pop === "help"} aria-haspopup="dialog"
          aria-label={t("Aide de la carte")} title={t("Aide de la carte")} onClick={() => setPop((v) => (v === "help" ? null : "help"))}>
          <Icon name="help" />
        </button>
        {pop === "help" && helpBtn.current && (
          <Popover anchor={helpBtn.current} onClose={closePop} label={t("Aide de la carte")} align="end" className="pop help">
            <ul>
              {canEdit && <li>{t("Glissez une tuile sur une autre pour l'y rattacher, tirez d'une poignée à l'autre pour relier, cliquez un lien pour le retirer.")}</li>}
              {canEdit && <li>{t("Glissez une ou plusieurs personnes sur une tâche pour les affecter.")}</li>}
              <li>{t("Double-clic sur une tuile pour l'agrandir ou la replier.")}</li>
              {canEdit && <li>{t("Dessiner : tracez cadres, bulles, flèches, grilles et écrivez ; l'aperçu propose les tâches à créer, Ctrl+Z annule.")}</li>}
              {canEdit && <li>{t("Alt pendant un glisser : inverse le mode de déplacement.")}</li>}
              <li>{tip(t("Annuler"), "Ctrl+Z")} · {tip(t("Rétablir"), "Ctrl+Y")} · {tip(t("Palette de commandes"), "Ctrl+K")}</li>
            </ul>
          </Popover>
        )}
      </span>
    </div>
  );
  const current = data.find((n) => n.id === selected) ?? null;
  const link = pendingLink && { s: byId.get(pendingLink.source), t: byId.get(pendingLink.target) };
  return (
    <Workspace tools={tools} map={view !== "carte" ? (
      <ChecklistProvider value={listActions}>
      <ExportScopeProvider onScope={setExportScope}>
      <div className="workwrap">
        <p className={`cheer${cheer ? " on" : ""}`} role="status" aria-live="polite">{cheer}</p>
        {message && <p className="err maperr" role="alert">{message} <button className="link" onClick={() => setMessage("")}>{t("OK")}</button></p>}
        {view === "arbre" && (
          <TreeView projectId={projectId} data={data} prog={prog} nameOf={nameOf} selected={selected} onSelect={setSelected} meId={me.data?.id}
            people={people.map((p) => ({ id: p.id, name: p.display_name }))} canEdit={canEdit} canStatus={canStatus}
            actions={{
              onStatus,
              onPatch: (id, changes) => { const n = byId.get(id); if (n) actions.patch(n, changes).then(ok, fail); },
              onMove: (id, to, label) => { const n = byId.get(id); if (n) actions.reorder(n, to, data, label).then(ok, fail); },
            }} />
        )}
        {view === "charge" && <LoadView projectId={projectId} data={data} nameOf={nameOf} selected={selected} onSelect={setSelected} canStatus={canStatus}
          onMove={canEdit ? (id, to, label) => { const n = byId.get(id); if (n) actions.reorder(n, to, data, label).then(ok, fail); } : undefined} />}
        {view === "liste" && (
          <ListView projectId={projectId} data={data} prog={prog} filter={filter} nameOf={nameOf} selected={selected} onSelect={setSelected}
            people={people.map((p) => ({ id: p.id, name: p.display_name }))} canEdit={canEdit} canStatus={canStatus}
            actions={{
              onStatus,
              onPatch: (id, changes) => { const n = byId.get(id); if (n) actions.patch(n, changes).then(ok, fail); },
              onAssign: (id, person, on) => {
                const n = byId.get(id);
                if (n) (on ? actions.assign(n, person, nameOf(person)) : actions.unassign(n, person, nameOf(person))).then(ok, fail);
              },
              onAdd: (parent, title, kind) => actions.create({ parent_id: parent, kind, title }).then(ok, fail),
              onMove: (id, to, label) => { const n = byId.get(id); if (n) actions.reorder(n, to, data, label).then(ok, fail); },
            }} />
        )}
        {view === "tableau" && (
          <BoardView projectId={projectId} data={data} prog={prog} filter={filter} nameOf={nameOf} people={people.map((p) => p.id)}
            selected={selected} onSelect={setSelected} canEdit={canEdit} canStatus={canStatus} onStatus={onStatus} onError={fail} />
        )}
        {view === "calendrier" && (
          <CalendarView projectId={projectId} data={data} filter={filter} selected={selected} onSelect={setSelected} canEdit={canEdit}
            onDate={(id, due) => { const n = byId.get(id); if (n) actions.patch(n, { due_at: due }).then(ok, fail); }} />
        )}
        {view === "recette" && <AcceptanceView projectId={projectId} data={data} selected={selected} onSelect={setSelected} />}
        {view === "diagramme" && (
          <DiagramView projectId={projectId} data={data} prog={prog} filter={filter} nameOf={nameOf} selected={selected} onSelect={setSelected}
            onView={setView} onChrono={onChrono} canEdit={canEdit} onError={fail} />
        )}
        {trashOpen && canEdit && <MapTrash projectId={projectId} actions={actions} onClose={() => setTrashOpen(false)} onMessage={setMessage} />}
        {notice && <UndoToast message={notice.message} onClose={closeNotice}
          onUndo={() => { if (history.nextUndo === notice.step) void run("undo"); }} />}
      </div>
      </ExportScopeProvider>
      </ChecklistProvider>
    ) : (
      <div className="card map">
        <p className={`cheer${cheer ? " on" : ""}`} role="status" aria-live="polite">{cheer}</p>
        {message && <p className="err maperr" role="alert">{message} <button className="link" onClick={() => setMessage("")}>{t("OK")}</button></p>}
        {data.length === 0 && !drawing && !annoList.length ? (
          <div className="empty">
            <p>{t("La carte est vide. Commencez par une première phase.")}</p>
            {canEdit && <div className="row wrap center">
              <button className="btn" onClick={() => addPhase.mutate()}>{t("Ajouter une phase")}</button>
              <button className="btn ghost" onClick={() => setDrawing(true)}><Icon name="pen" /> {t("Dessiner le plan à main levée")}</button>
            </div>}
          </div>
        ) : (
          <ReactFlow<Card>
            nodes={shown} edges={graph.edges} nodeTypes={nodeTypes} fitView minZoom={0.15} onNodesChange={onNodesChange}
            nodesDraggable={canEdit} nodesConnectable={canEdit} elementsSelectable deleteKeyCode={null}
            onNodeClick={(_, n) => setSelected(n.id)} onNodeDoubleClick={(_, n) => onToggle(n.id)} onPaneClick={() => setSelected(null)}
            onNodeDragStart={onNodeDragStart} onNodeDrag={onNodeDrag} onNodeDragStop={onNodeDragStop} edgeTypes={edgeTypes}
            onConnect={onConnect} onEdgeClick={onEdgeClick} onMoveStart={(e) => { if (e) fitUntil.current = 0; }}
            proOptions={{ hideAttribution: true }}>
            <Background gap={22} size={1.2} />
            <Controls showInteractive={false} />
            <MapAnnotations list={annoList} canEdit={canEdit && !drawing} actions={actions} onError={fail} hidden={false} />
          </ReactFlow>
        )}
        {drawing && canEdit && (
          <DrawLayer projectId={projectId} nodes={data} actions={actions} onClose={() => setDrawing(false)} panelEl={drawPanel}
            onMessage={setMessage} onDone={(m) => { setMessage(""); setCheer(m); window.setTimeout(() => setCheer(""), 6000); }} />
        )}
        {todoOpen && (
          <PeopleTodo work={work} nameOf={nameOf} focus={focus} onFocus={setFocus} onPick={pick} onClose={() => setTodoOpen(false)} />
        )}
        {trashOpen && canEdit && <MapTrash projectId={projectId} actions={actions} onClose={() => setTrashOpen(false)} onMessage={setMessage} />}
        {notice && <UndoToast message={notice.message} onClose={closeNotice}
          onUndo={() => { if (history.nextUndo === notice.step) void run("undo"); }} />}
        {link?.s && link.t && (
          <div className="linkdlg card stackv" role="dialog" aria-label={t("Type de lien")}>
            <strong>{t("Relier « {a} » à « {b} »", { a: link.s.title, b: link.t.title })}</strong>
            <button className="btn" onClick={() => { move.mutate({ id: link.t!.id, parent: link.s!.id }); setPendingLink(null); }}>
              {t("Rattacher : « {title} » devient une sous-tâche", { title: link.t.title })}
            </button>
            <button className="btn ghost" onClick={() => { addDep.mutate({ node_id: link.t!.id, depends_on_id: link.s!.id }); setPendingLink(null); }}>
              {t("Dépendance : « {title} » doit être finie avant", { title: link.s.title })}
            </button>
            <button className="link" onClick={() => setPendingLink(null)}>{t("Annuler")}</button>
          </div>
        )}
      </div>
    )} panel={
      drawing && view === "carte" ? <aside className="card panel drawside" ref={setDrawPanel} aria-label={t("Mise au propre")} />
      : current ? <NodePanel projectId={projectId} node={current} all={data} progress={prog.get(current.id)} onSelect={setSelected} canEdit={canEdit} canCheck={canCheck} onError={fail} />
        : <aside className="card panel"><p>{t("Sélectionnez un nœud pour voir son détail et sa check-list.")}</p>
          {canEdit && data.length > 0 && <button className="btn ghost" onClick={() => addPhase.mutate()}>{t("Ajouter une phase")}</button>}</aside>
    } />
  );
}

/** Boutons Annuler / Rétablir, avec l'action concernée en info-bulle. */
function UndoRedo({ history, onRun }: { history: History; onRun: (how: "undo" | "redo") => void }) {
  const u = history.nextUndo, r = history.nextRedo;
  return (
    <div className="undoredo" role="group" aria-label={t("Historique")}>
      <button className="btn ghost small tb" disabled={!history.canUndo} onClick={() => onRun("undo")}
        title={u ? t("Annuler : {label} (Ctrl+Z)", { label: u.label }) : t("Rien à annuler")}
        aria-label={u ? t("Annuler : {label}", { label: u.label }) : t("Rien à annuler")}>
        <Icon name="undo" />
      </button>
      <button className="btn ghost small tb" disabled={!history.canRedo} onClick={() => onRun("redo")}
        title={r ? t("Rétablir : {label} (Ctrl+Y)", { label: r.label }) : t("Rien à rétablir")}
        aria-label={r ? t("Rétablir : {label}", { label: r.label }) : t("Rien à rétablir")}>
        <Icon name="redo" />
      </button>
    </div>
  );
}

export function MindMap(props: { projectId: string; canEdit: boolean; canCheck?: boolean; onChrono?: () => void }) {
  return <ReactFlowProvider><Map_ {...props} /></ReactFlowProvider>;
}
