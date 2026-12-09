// Calque de dessin à main levée posé sur la carte.
//
// Stylet, doigt ou souris : chaque trait est enregistré en coordonnées de la carte. Quelques
// instants après le dernier trait, le dessin est analysé (dans un travailleur, hors de la page) :
// formes, flèches, tableaux, arborescences et écriture apparaissent en pointillés sur le dessin,
// et l'aperçu à droite propose ce qui sera créé, modifiable avant d'appliquer. Appliquer fait
// une seule étape Ctrl+Z.
//
// Gestes : deux doigts déplacent et zooment, la molette zoome, Espace (maintenu) ou la main
// déplacent la vue ; un zigzag serré sur des traits les efface (rature). Quand un stylet est
// utilisé, le doigt ne dessine plus (paume posée sur l'écran).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useReactFlow, useViewport } from "@xyflow/react";
import { type PointerEvent as RPointerEvent, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, type InkSampleData, type PlanNode } from "../../api";
import { Icon } from "../../components/Icon";
import { lang, t } from "../../i18n";
import { analyze as analyzeNow, type Analysis, splitText, type Tile } from "../../ink/analyze";
import { readWithBrowser, browserRecognizer, renderDrawing, renderPng } from "../../ink/engines";
import { fromDrawing } from "../../ink/external";
import { type Box, center, type Pt, type Stroke } from "../../ink/geometry";
import { builtinTemplates, groupLines, textHeight, userTemplates, type WordGuess } from "../../ink/handwriting";
import { lexicon, wordsOf } from "../../ink/lexicon";
import { type Draft, type DraftItem, draftFrom, inkAnnotation, mergeSamples, samplesFromCorrection, samplesToStrokes, toSketchInput } from "../../ink/proposal";
import { scratchTargets } from "../../ink/analyze";
import type { Done, Job } from "../../ink/worker";
import type { MapActions } from "../../mapActions";
import { InkTraining } from "./InkTraining";

// "" : l'encre du thème (foncée en clair, claire en sombre), gardée comme telle sur la carte.
const COLORS = ["", "#e11d48", "#2563eb", "#059669", "#d97706"];
const WIDTHS = [2, 3.5, 6];
const PAUSE_MS = 750;
type Tool = "pen" | "eraser" | "pan";
type Engine = "local" | "browser" | "server" | "server-full" | "personal" | "personal-full";
const sigOf = (list: readonly Stroke[]) => list.map((s) => s.id).join(",");

let strokeSeq = 0;
const newId = () => `k${Date.now().toString(36)}${(++strokeSeq).toString(36)}`;

const KIND_COLOR: Record<string, string> = { phase: "#7c3aed", tache: "#2563eb", jalon: "#d97706", note: "#059669", tableau: "#0891b2", dessin: "#64748b" };

function pathOf(pts: readonly Pt[]): string {
  if (!pts.length) return "";
  if (pts.length === 1) return `M${pts[0].x} ${pts[0].y}l0.01 0`;
  return `M${pts[0].x} ${pts[0].y}` + pts.slice(1).map((p) => `L${p.x} ${p.y}`).join("");
}

/** Travailleur d'analyse, créé une fois ; null si le navigateur le refuse (on analyse alors ici). */
let worker: Worker | null | undefined;
function getWorker(): Worker | null {
  if (worker !== undefined) return worker;
  try {
    worker = new Worker(new URL("../../ink/worker.ts", import.meta.url), { type: "module" });
  } catch {
    worker = null;
  }
  return worker;
}

export function DrawLayer({ projectId, nodes, actions, onClose, onMessage, onDone, panelEl }: {
  projectId: string;
  /** Panneau de détail à droite de la carte : l'aperçu s'y affiche, sans cacher le dessin. */
  panelEl?: HTMLElement | null;
  nodes: PlanNode[];
  actions: MapActions;
  onClose: () => void;
  onMessage: (m: string) => void;
  onDone: (m: string) => void;
}) {
  const flow = useReactFlow();
  const vp = useViewport();
  const qc = useQueryClient();
  const layer = useRef<HTMLDivElement>(null);
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const [current, setCurrentState] = useState<Stroke | null>(null);
  // Le trait en cours vit dans une référence : les évènements arrivent plus vite que l'affichage,
  // et un point posé (le point d'un i) ne doit jamais se perdre.
  const live = useRef<Stroke | null>(null);
  const setCurrent = (s: Stroke | null) => { live.current = s; setCurrentState(s); };
  const [tool, setTool] = useState<Tool>("pen");
  const [color, setColor] = useState(COLORS[0]);
  const [width, setWidth] = useState(WIDTHS[1]);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const [training, setTraining] = useState(false);
  const [engine, setEngine] = useState<Engine>(() => (localStorage.getItem("mm.dessin.moteur") as Engine) || "local");
  const [learn, setLearn] = useState(() => localStorage.getItem("mm.dessin.apprendre") !== "0");
  const [browserOk, setBrowserOk] = useState(false);
  const [space, setSpace] = useState(false);
  const [folded, setFolded] = useState(false);
  const penSeen = useRef(false);
  const zoomAtDraw = useRef(vp.zoom);
  const samples = useQuery({ queryKey: ["ink-samples"], queryFn: api.inkSamples, staleTime: 60_000 });
  const engineState = useQuery({ queryKey: ["ink-engine"], queryFn: api.inkEngineState, staleTime: 60_000 });
  const usable = (e: Engine) => e === "local" || (e === "browser" && browserOk)
    || (e.startsWith("server") && !!engineState.data?.enabled) || (e.startsWith("personal") && !!engineState.data?.personal);
  const active: Engine = usable(engine) ? engine : "local";
  const lng = lang();

  useEffect(() => { void browserRecognizer(lng).then((r) => setBrowserOk(!!r)); }, [lng]);
  useEffect(() => { localStorage.setItem("mm.dessin.moteur", engine); }, [engine]);
  useEffect(() => { localStorage.setItem("mm.dessin.apprendre", learn ? "1" : "0"); }, [learn]);

  const sampleList = useMemo(() => samples.data?.samples ?? [], [samples.data]);
  const words = useMemo(() => {
    const texts: string[] = [];
    for (const n of nodes) { texts.push(n.title); for (const c of n.checklist) texts.push(c.label); }
    return texts;
  }, [nodes]);
  const tiles = useCallback((): Tile[] => flow.getNodes().map((n) => ({
    id: n.id,
    box: { x: n.position.x, y: n.position.y, w: n.measured?.width ?? n.width ?? 220, h: n.measured?.height ?? n.height ?? 62 },
    title: (n.data as { node?: PlanNode }).node?.title ?? "",
  })), [flow]);

  // En développement, le dessin en cours est visible depuis la console (outils de test).
  if (import.meta.env.DEV) (window as unknown as { __mmDraw?: unknown }).__mmDraw = { strokes, zoom: zoomAtDraw.current };

  // --- Analyse, quelques instants après le dernier trait -------------------------------------
  const jobId = useRef(0);
  const localRead = useRef<Analysis | null>(null);
  const fromService = useRef(false);
  const draftRef = useRef<Draft | null>(null);
  draftRef.current = draft;
  useEffect(() => {
    if (!strokes.length) { setAnalysis(null); setDraft(null); return; }
    const id = ++jobId.current;
    const timer = window.setTimeout(() => {
      const job: Job = {
        id, strokes, zoom: zoomAtDraw.current, tiles: tiles(),
        samples: samplesToStrokes(sampleList) as Job["samples"], words,
      };
      const done = (a: Analysis) => {
        if (id !== jobId.current) return;
        // Le service a déjà lu exactement ces traits : sa lecture reste affichée.
        localRead.current = a;
        if (engineRef.current.endsWith("-full") && fullRead.current === `${engineRef.current}:${sigOf(strokes)}`) { setBusy(false); return; }
        fromService.current = false;
        setAnalysis(a);
        setDraft(draftFrom(a, draftRef.current ?? undefined));
        setBusy(false);
      };
      setBusy(true);
      if (import.meta.env.DEV) (window as unknown as { __mmJob?: Job }).__mmJob = job;
      const w = getWorker();
      if (w) {
        const listen = (e: MessageEvent<Done>) => { if (e.data.id === id) { w.removeEventListener("message", listen); done(e.data.analysis); } };
        w.addEventListener("message", listen);
        w.postMessage(job);
      } else {
        const templates = [...userTemplates(job.samples), ...builtinTemplates()];
        done(analyzeNow({ strokes, zoom: job.zoom, tiles: job.tiles, templates, lexicon: lexicon(wordsOf(words)) }));
      }
    }, PAUSE_MS);
    return () => window.clearTimeout(timer);
  }, [strokes, sampleList, words, tiles]);

  // --- Relecture par un autre moteur (navigateur ou renforcé) -------------------------------
  const refined = useRef(new Set<string>());
  useEffect(() => {
    if (!analysis || !draft || active === "local" || active.endsWith("-full")) return;
    const byId = new Map(strokes.map((s) => [s.id, s]));
    let stop = false;
    (async () => {
      for (const it of draft.items) {
        const key = `${active}:${it.key}`;
        if (stop || it.edited || refined.current.has(key) || it.kind === "tableau") continue;
        const text = it.source.textStrokes.map((id) => byId.get(id)).filter((s): s is Stroke => !!s);
        if (!text.length) continue;
        refined.current.add(key);
        try {
          let lines: string[] | null = null;
          if (active === "browser") lines = await readWithBrowser(groupLines(text), lng);
          else {
            const png = renderPng(text, textHeight(text));
            if (png) lines = (await api.readInk(projectId, png, active === "personal" ? "personal" : "server")).lines;
          }
          if (!lines || stop) continue;
          const { title, checklist } = splitText(lines);
          setDraft((d) => d && {
            ...d,
            items: d.items.map((x) => (x.key === it.key && !x.edited ? { ...x, title, checklist: checklist.join("\n"), confidence: 0.9 } : x)),
          });
        } catch (e) {
          onMessage(e instanceof Error ? e.message : String(e));
          break;
        }
      }
    })();
    return () => { stop = true; };
  }, [analysis, active]);

  // --- Tout le dessin lu par un service extérieur (installation ou compte personnel) ---------
  const fullRead = useRef("");
  const engineRef = useRef(active);
  engineRef.current = active;
  // Retour à une lecture locale : l'analyse intégrée revient à l'écran.
  useEffect(() => {
    if (active.endsWith("-full") || !fromService.current || !localRead.current) return;
    fromService.current = false;
    setAnalysis(localRead.current);
    setDraft(draftFrom(localRead.current, draftRef.current ?? undefined));
  }, [active]);
  useEffect(() => {
    if (!active.endsWith("-full") || !strokes.length || !analysis) return;
    const sig = `${active}:${sigOf(strokes)}`;
    if (fullRead.current === sig) return;
    const frame = renderDrawing(strokes);
    if (!frame) return;
    fullRead.current = sig;
    const snapshot = strokes;
    let stop = false;
    setBusy(true);
    api.readInk(projectId, frame.png, active.startsWith("personal") ? "personal" : "server", "drawing")
      .then((r) => {
        if (stop || !r.drawing) return;
        const a = fromDrawing(r.drawing, frame.frame, snapshot);
        fromService.current = true;
        setAnalysis(a);
        setDraft(draftFrom(a, draftRef.current ?? undefined));
      })
      .catch((e: unknown) => {
        fullRead.current = "";
        if (!stop) onMessage(t("Le service n'a pas pu lire le dessin : {e}. L'analyse intégrée reste affichée.", { e: e instanceof Error ? e.message : String(e) }));
      })
      .finally(() => { if (!stop) setBusy(false); });
    return () => { stop = true; };
  }, [analysis, active]);

  // --- Saisie des traits ---------------------------------------------------------------------
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const pinch = useRef<{ d: number; mid: { x: number; y: number }; vp: { x: number; y: number; zoom: number } } | null>(null);
  const panFrom = useRef<{ x: number; y: number; vp: { x: number; y: number; zoom: number } } | null>(null);
  const toFlow = (e: { clientX: number; clientY: number }) => flow.screenToFlowPosition({ x: e.clientX, y: e.clientY });

  function eraseAt(p: Pt) {
    const r = 10 / vp.zoom;
    setStrokes((list) => {
      const keep = list.filter((s) => !s.pts.some((q) => Math.hypot(q.x - p.x, q.y - p.y) < r + (s.width ?? 2) / 2));
      return keep.length === list.length ? list : keep;
    });
  }

  function down(e: RPointerEvent<HTMLDivElement>) {
    if (e.pointerType === "pen") penSeen.current = true;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    e.currentTarget.setPointerCapture(e.pointerId);
    const touches = [...pointers.current.values()];
    if (e.pointerType === "touch" && touches.length === 2) {
      // Deux doigts : on abandonne le trait commencé et on passe au déplacement / zoom.
      setCurrent(null);
      const [a, b] = touches;
      pinch.current = { d: Math.hypot(a.x - b.x, a.y - b.y), mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, vp: flow.getViewport() };
      return;
    }
    const panning = tool === "pan" || space || e.button === 1 || (e.pointerType === "touch" && penSeen.current);
    if (panning) { panFrom.current = { x: e.clientX, y: e.clientY, vp: flow.getViewport() }; return; }
    if (e.button !== 0 && e.pointerType === "mouse") return;
    const p = toFlow(e);
    if (tool === "eraser" || e.button === 5) { eraseAt(p); return; }
    zoomAtDraw.current = vp.zoom;
    setCurrent({ id: newId(), pts: [{ ...p, t: e.timeStamp }], ...(color ? { color } : {}), width: width / vp.zoom });
  }

  function move(e: RPointerEvent<HTMLDivElement>) {
    if (!pointers.current.has(e.pointerId)) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch.current && pointers.current.size >= 2) {
      const [a, b] = [...pointers.current.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y), mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      const s0 = pinch.current;
      const zoom = Math.min(2.5, Math.max(0.15, s0.vp.zoom * (d / Math.max(s0.d, 1))));
      const rect = layer.current!.getBoundingClientRect();
      const fx = (s0.mid.x - rect.left - s0.vp.x) / s0.vp.zoom, fy = (s0.mid.y - rect.top - s0.vp.y) / s0.vp.zoom;
      flow.setViewport({ zoom, x: mid.x - rect.left - fx * zoom, y: mid.y - rect.top - fy * zoom });
      return;
    }
    if (panFrom.current) {
      const f = panFrom.current;
      flow.setViewport({ zoom: f.vp.zoom, x: f.vp.x + e.clientX - f.x, y: f.vp.y + e.clientY - f.y });
      return;
    }
    if (tool === "eraser" && (e.buttons & 1)) { eraseAt(toFlow(e)); return; }
    const c = live.current;
    if (!c) return;
    const events = typeof e.nativeEvent.getCoalescedEvents === "function" ? e.nativeEvent.getCoalescedEvents() : [];
    const list = (events.length ? events : [e.nativeEvent]).map((ev) => ({ ...toFlow(ev), t: ev.timeStamp }));
    setCurrent({ ...c, pts: c.pts.concat(list) });
  }

  function up(e: RPointerEvent<HTMLDivElement>) {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size < 2) pinch.current = null;
    if (!pointers.current.size) panFrom.current = null;
    const done = live.current;
    if (!done) return;
    setCurrent(null);
    if (done.pts.length < 1) return;
    setStrokes((list) => {
      const gone = scratchTargets(done, list, vp.zoom);
      if (gone.length) {
        onMessage(t("Rature : {n} trait(s) effacé(s).", { n: gone.length }));
        return list.filter((s) => !gone.includes(s.id));
      }
      return [...list, done];
    });
  }

  // Molette : zoom autour du curseur (écouteur non passif pour pouvoir bloquer le défilement).
  useEffect(() => {
    const el = layer.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const v = flow.getViewport();
      const rect = el.getBoundingClientRect();
      if (!e.ctrlKey && Math.abs(e.deltaX) > Math.abs(e.deltaY)) { flow.setViewport({ ...v, x: v.x - e.deltaX }); return; }
      const zoom = Math.min(2.5, Math.max(0.15, v.zoom * Math.exp(-e.deltaY * 0.0015)));
      const fx = (e.clientX - rect.left - v.x) / v.zoom, fy = (e.clientY - rect.top - v.y) / v.zoom;
      flow.setViewport({ zoom, x: e.clientX - rect.left - fx * zoom, y: e.clientY - rect.top - fy * zoom });
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [flow]);

  // Clavier : Ctrl+Z retire le dernier trait tant que le dessin n'est pas appliqué, Échap ferme.
  const apply = useRef<() => void>(() => undefined);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inField = !!target && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
      if (e.key === " " && !inField) { setSpace(e.type === "keydown"); if (e.type === "keydown") e.preventDefault(); return; }
      if (e.type !== "keydown" || inField) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey && strokes.length) {
        e.preventDefault();
        e.stopImmediatePropagation();
        setStrokes((l) => l.slice(0, -1));
      } else if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        apply.current();
      } else if (e.key === "Escape" && !training) {
        if (!strokes.length || confirm(t("Fermer le dessin ? Les traits non appliqués seront perdus."))) onClose();
      }
    };
    window.addEventListener("keydown", key, true);
    window.addEventListener("keyup", key, true);
    return () => { window.removeEventListener("keydown", key, true); window.removeEventListener("keyup", key, true); };
  }, [strokes.length, onClose, training]);

  // --- Corrections et apprentissage ------------------------------------------------------------
  const strokeMap = useMemo(() => new Map(strokes.map((s) => [s.id, s])), [strokes]);
  async function remember(added: InkSampleData[]) {
    if (!learn || !added.length) return;
    try {
      const next = mergeSamples(sampleList, added);
      const r = await api.saveInkSamples(next);
      qc.setQueryData(["ink-samples"], r);
    } catch (e) {
      onMessage(e instanceof Error ? e.message : String(e));
    }
  }
  function edit(key: string, changes: Partial<DraftItem>) {
    setDraft((d) => d && { ...d, items: d.items.map((i) => (i.key === key ? { ...i, ...changes, edited: true } : i)) });
  }
  /**
   * Titre retapé par l'utilisateur : un mot corrigé de même longueur que le mot tracé, avec une
   * ou deux lettres changées, sert de modèle. Un titre réécrit autrement n'apprend rien (ce
   * n'est plus une correction de lecture).
   */
  function learnFromTitle(it: DraftItem, typed: string) {
    if (!it.edited) return;
    const traced = it.source.lines.flatMap((l) => l.words);
    const newWords = typed.trim().split(/\s+/);
    if (!traced.length || newWords.length !== traced.length) return;
    const close = (a: string, b: string) => a.length === b.length && [...a].filter((c, i) => c !== b[i]).length <= 2;
    const added = traced.flatMap((w, i) => (w.text === newWords[i] || !close(w.text, newWords[i]) ? [] : samplesFromCorrection(w, newWords[i], strokeMap)));
    void remember(added);
  }
  function pickWord(it: DraftItem, w: WordGuess, value: string) {
    const title = it.title.replace(w.text, value);
    edit(it.key, { title });
    void remember(samplesFromCorrection(w, value, strokeMap));
  }

  // --- Application -------------------------------------------------------------------------------
  const labels = { table: t("Tableau"), untitled: t("Sans titre"), column: (n: number) => t("Colonne {n}", { n }) };
  async function applyDraft() {
    if (!draft || !analysis) return;
    const input = toSketchInput(draft, { strokes, leftover: analysis.leftover, labels });
    if (!input.nodes.length && !input.annotations.length && !input.dependencies.length) { onMessage(t("Rien à appliquer.")); return; }
    setBusy(true);
    try {
      await actions.applySketch(input, t("mettre au propre le dessin ({n} élément(s))", { n: input.nodes.length + input.annotations.length }));
      setStrokes([]); setDraft(null); setAnalysis(null); refined.current.clear();
      onDone(t("Dessin mis au propre : {n} tâche(s), {d} dépendance(s), {a} annotation(s). Ctrl+Z pour revenir en arrière.", {
        n: input.nodes.length, d: input.dependencies.length, a: input.annotations.length,
      }));
    } catch (e) {
      onMessage(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  apply.current = () => void applyDraft();
  async function keepOnly() {
    if (!strokes.length) return;
    try {
      await actions.addAnnotation(inkAnnotation(strokes), t("garder un dessin"));
      setStrokes([]); setDraft(null); setAnalysis(null);
      onDone(t("Dessin gardé tel quel sur la carte."));
    } catch (e) {
      onMessage(e instanceof Error ? e.message : String(e));
    }
  }

  // --- Affichage ---------------------------------------------------------------------------------
  const z = vp.zoom;
  const nodeItems = draft?.items.filter((i) => i.include && i.kind !== "note" && i.kind !== "dessin") ?? [];
  // Les traits qui touchent un dessin gardé tel quel ne relient rien : inutile de les lister.
  const drawn = new Set(draft?.items.filter((i) => i.kind === "dessin").map((i) => i.id) ?? []);
  const visibleLinks = draft?.links.filter((l) => l.kind !== "parent" && !drawn.has(l.from) && !drawn.has(l.to)) ?? [];
  const itemBox = (ref: string): Box | null => {
    if (ref.startsWith("tile:")) return tiles().find((x) => x.id === ref.slice(5))?.box ?? null;
    return draft?.items.find((i) => i.id === ref)?.box ?? null;
  };
  const titleOf = (ref: string) => {
    if (ref.startsWith("tile:")) return nodes.find((n) => n.id === ref.slice(5))?.title ?? t("tuile");
    const it = draft?.items.find((i) => i.id === ref);
    return it?.title || (it?.kind === "tableau" ? t("Tableau") : t("Sans titre"));
  };
  const cursor = tool === "pan" || space ? "grab" : tool === "eraser" ? "cell" : "crosshair";
  const all = current ? [...strokes, current] : strokes;
  return (
    <>
      <div ref={layer} className={`drawlayer cur-${cursor}`} role="application" aria-label={t("Zone de dessin")}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onContextMenu={(e) => e.preventDefault()}>
        <svg className="drawsvg" aria-hidden="true">
          <g transform={`translate(${vp.x} ${vp.y}) scale(${z})`}>
            {all.map((s) => (
              <path key={s.id} d={pathOf(s.pts)} stroke={s.color || "currentColor"} strokeWidth={s.width ?? 2} fill="none" strokeLinecap="round" strokeLinejoin="round" />
            ))}
            {draft && draft.links.filter((l) => l.include && l.kind !== "none").map((l) => {
              const a = itemBox(l.from), b = itemBox(l.to);
              if (!a || !b) return null;
              const p = center(a), q = center(b);
              return <line key={l.key} className={`ghostlink ${l.kind}`} x1={p.x} y1={p.y} x2={q.x} y2={q.y} strokeWidth={2 / z} />;
            })}
            {draft && draft.items.filter((i) => i.include).map((i) => (
              <g key={i.key} className={`ghost${hover === i.key ? " on" : ""}`}>
                <rect x={i.box.x - 6 / z} y={i.box.y - 6 / z} width={i.box.w + 12 / z} height={i.box.h + 12 / z}
                  rx={i.kind === "note" ? 16 / z : 6 / z} stroke={KIND_COLOR[i.kind]} strokeWidth={1.5 / z} strokeDasharray={`${6 / z} ${4 / z}`} fill="none" />
                <text x={i.box.x - 6 / z} y={i.box.y - 10 / z} fontSize={12 / z} fill={KIND_COLOR[i.kind]}>
                  {i.kind === "dessin" && i.source.figure === "pyramide" ? t("Pyramide") : kindLabel(i.kind)}{i.title ? ` · ${i.title}` : ""}
                </text>
              </g>
            ))}
          </g>
        </svg>
      </div>
      <div className="drawbar card" role="toolbar" aria-label={t("Outils de dessin")}>
        <button className={`btn ghost small tb${tool === "pen" ? " on" : ""}`} aria-pressed={tool === "pen"} onClick={() => setTool("pen")}
          title={t("Stylo : dessinez formes, flèches, tableaux, écrivez du texte")} aria-label={t("Stylo")}><Icon name="pen" /></button>
        <button className={`btn ghost small tb${tool === "eraser" ? " on" : ""}`} aria-pressed={tool === "eraser"} onClick={() => setTool("eraser")}
          title={t("Gomme : effacez les traits touchés. Un zigzag serré au stylo efface aussi.")} aria-label={t("Gomme")}><Icon name="eraser" /></button>
        <button className={`btn ghost small tb${tool === "pan" ? " on" : ""}`} aria-pressed={tool === "pan"} onClick={() => setTool("pan")}
          title={t("Déplacer la vue (ou maintenez Espace, ou deux doigts)")} aria-label={t("Déplacer la vue")}><Icon name="hand" /></button>
        <span className="tsep" aria-hidden="true" />
        {COLORS.map((c) => (
          <button key={c || "ink"} className={`swatch${color === c ? " on" : ""}${c ? "" : " ink"}`} data-color={c} aria-pressed={color === c}
            aria-label={c ? t("Couleur {c}", { c }) : t("Encre du thème")}
            ref={(el) => { if (el && c) el.style.setProperty("--sw", c); }} onClick={() => { setColor(c); setTool("pen"); }} />
        ))}
        <select className="drawwidth" aria-label={t("Épaisseur")} value={width} onChange={(e) => setWidth(Number(e.target.value))}>
          {WIDTHS.map((w, i) => <option key={w} value={w}>{[t("Fin"), t("Moyen"), t("Épais")][i]}</option>)}
        </select>
        <span className="tsep" aria-hidden="true" />
        <button className="btn ghost small tb" disabled={!strokes.length} onClick={() => setStrokes((l) => l.slice(0, -1))}
          title={t("Retirer le dernier trait (Ctrl+Z)")} aria-label={t("Retirer le dernier trait")}><Icon name="undo" /></button>
        <button className="btn ghost small tb" disabled={!strokes.length} onClick={() => { if (confirm(t("Effacer tout le dessin en cours ?"))) setStrokes([]); }}
          title={t("Effacer tout le dessin en cours")} aria-label={t("Effacer tout le dessin en cours")}><Icon name="trash" /></button>
        <button className="btn ghost small tb" onClick={() => setTraining(true)}
          title={t("Apprendre mon écriture : tracez quelques lettres pour une lecture plus sûre")} aria-label={t("Apprendre mon écriture")}>
          <Icon name="learn" /><span className="lbl">{t("Apprendre")}</span>
        </button>
        <button className="btn ghost small tb" onClick={() => { if (!strokes.length || confirm(t("Fermer le dessin ? Les traits non appliqués seront perdus."))) onClose(); }}
          title={t("Fermer le dessin (Échap)")} aria-label={t("Fermer le dessin")}><Icon name="collapse" /><span className="lbl">{t("Fermer")}</span></button>
      </div>
      {strokes.length > 0 && !panelEl && folded && (
        <button className="btn drawunfold" onClick={() => setFolded(false)} aria-expanded={false}>
          <Icon name="magic" /> {busy ? t("Lecture du dessin…") : t("Mise au propre ({n})", { n: draft?.items.length ?? 0 })}
        </button>
      )}
      {strokes.length > 0 && (panelEl || !folded) && side(panelEl,
        <>
          <div className="row between">
            <strong><Icon name="magic" /> {t("Mise au propre")}</strong>
            <span className="note small" role="status">{busy ? t("Lecture du dessin…") : draft ? t("{n} élément(s) reconnu(s)", { n: draft.items.length }) : ""}</span>
            {!panelEl && <button className="btn ghost small tb" onClick={() => setFolded(true)} aria-expanded={true}
              aria-label={t("Réduire l'aperçu pour dessiner dessous")} title={t("Réduire l'aperçu pour dessiner dessous")}><Icon name="caret" /></button>}
          </div>
          <label className="row small">
            {t("Lecture par")}
            <select value={usable(engine) ? engine : "local"} onChange={(e) => { refined.current.clear(); fullRead.current = ""; setEngine(e.target.value as Engine); }}>
              <option value="local">{t("le moteur intégré (hors ligne)")}</option>
              {browserOk && <option value="browser">{t("le navigateur, pour l'écriture (sur l'appareil)")}</option>}
              {engineState.data?.enabled && <option value="server">{t("le moteur de l'installation, pour l'écriture")}</option>}
              {engineState.data?.enabled && <option value="server-full">{t("le moteur de l'installation, pour tout le dessin")}</option>}
              {engineState.data?.personal && <option value="personal">{t("mon service, pour l'écriture")}</option>}
              {engineState.data?.personal && <option value="personal-full">{t("mon service, pour tout le dessin")}</option>}
            </select>
          </label>
          {engineState.data?.personal_allowed && !engineState.data.personal && (
            <p className="note small">{t("Besoin d'une lecture plus forte ? Branchez votre propre service (OpenAI, Claude, Gemini, Mistral…) dans Mon compte, rubrique « Mon service de reconnaissance ».")}</p>
          )}
          {draft?.items.map((it) => (
            <div key={it.key} className={`drawitem${it.include ? "" : " off"}`} onMouseEnter={() => setHover(it.key)} onMouseLeave={() => setHover(null)}>
              <div className="row">
                <input type="checkbox" checked={it.include} aria-label={t("Garder cet élément")} onChange={(e) => edit(it.key, { include: e.target.checked })} />
                <select value={it.kind} aria-label={t("Devient")} onChange={(e) => edit(it.key, { kind: e.target.value as DraftItem["kind"] })}>
                  {it.kind === "tableau" ? <option value="tableau">{t("Tâche avec tableau")}</option> : null}
                  <option value="phase">{t("Phase")}</option>
                  <option value="tache">{t("Tâche")}</option>
                  <option value="jalon">{t("Jalon")}</option>
                  <option value="note">{t("Bulle (idée, note)")}</option>
                  <option value="dessin">{t("Dessin gardé tel quel")}</option>
                </select>
                {it.confidence < 0.5 && <span className="inkwarn" title={t("Écriture peu sûre : vérifiez le texte")}>{t("à vérifier")}</span>}
              </div>
              {it.kind === "dessin" ? (
                <p className="note small">{figureText(it)}</p>
              ) : <>
              <input className="drawtitle" value={it.title} placeholder={it.kind === "tableau" ? t("Titre du tableau") : t("Titre")}
                aria-label={t("Titre")} onChange={(e) => edit(it.key, { title: e.target.value })}
                onBlur={(e) => { if (e.target.value !== it.source.title) learnFromTitle(it, e.target.value); }} />
              {it.source.lines.flatMap((l) => l.words).filter((w) => w.confidence < 0.6 && w.alternatives.length > 0 && it.title.includes(w.text)).map((w, k) => (
                <label key={k} className="row small altword">
                  {t("« {w} » ou", { w: w.text })}
                  <select value="" onChange={(e) => e.target.value && pickWord(it, w, e.target.value)} aria-label={t("Autres lectures de « {w} »", { w: w.text })}>
                    <option value="">…</option>
                    {w.alternatives.map((a) => <option key={a} value={a}>{a}</option>)}
                  </select>
                </label>
              ))}
              {it.kind === "tableau" && it.rows ? (
                <TableEdit rows={it.rows} header={!!it.header} onChange={(rows, header) => edit(it.key, { rows, header })} />
              ) : (
                <textarea rows={Math.min(6, Math.max(1, it.checklist.split("\n").length))} value={it.checklist}
                  placeholder={t("Check-list : un point par ligne (facultatif)")} aria-label={t("Check-list")}
                  onChange={(e) => edit(it.key, { checklist: e.target.value })} />
              )}
              {it.kind !== "note" && (
                <label className="row small">
                  {t("Rattachée à")}
                  <select value={it.parent ?? ""} onChange={(e) => edit(it.key, { parent: e.target.value || null })}>
                    <option value="">{t("rien (racine de la carte)")}</option>
                    {it.parent?.startsWith("tile:") && <option value={it.parent}>{titleOf(it.parent)}</option>}
                    {nodeItems.filter((o) => o.key !== it.key).map((o) => <option key={o.key} value={o.id}>{titleOf(o.id)}</option>)}
                  </select>
                </label>
              )}
              </>}
            </div>
          ))}
          {draft && visibleLinks.length > 0 && (
            <div className="stackv small">
              <strong>{t("Liens")}</strong>
              {visibleLinks.map((l) => (
                <label key={l.key} className="row">
                  <span className="grow">{t("« {a} » avant « {b} »", { a: titleOf(l.from), b: titleOf(l.to) })}</span>
                  <select value={l.include ? l.kind : "none"} onChange={(e) => {
                    const kind = e.target.value as typeof l.kind;
                    setDraft((d) => d && { ...d, links: d.links.map((x) => (x.key === l.key ? { ...x, kind: kind === "none" ? x.kind : kind, include: kind !== "none" } : x)) });
                  }}>
                    <option value="dep">{t("Dépendance")}</option>
                    <option value="none">{t("Ignorer")}</option>
                  </select>
                </label>
              ))}
            </div>
          )}
          {draft && (
            <fieldset className="stackv small">
              <legend>{t("Le dessin à la main")}</legend>
              {(["none", "leftover", "all"] as const).map((k) => (
                <label key={k} className="row">
                  <input type="radio" name="keepink" checked={draft.keep === k} onChange={() => setDraft({ ...draft, keep: k })} />
                  {k === "none" ? t("Ne rien garder") : k === "leftover" ? t("Garder les traits non reconnus ({n})", { n: analysis?.leftover.length ?? 0 })
                    : t("Garder tout le dessin en annotation")}
                </label>
              ))}
            </fieldset>
          )}
          <label className="row small">
            <input type="checkbox" checked={learn} onChange={(e) => setLearn(e.target.checked)} />
            {t("Apprendre de mes corrections")}
          </label>
          <div className="row wrap">
            <button className="btn" disabled={busy || !draft} onClick={() => void applyDraft()} title={t("Ctrl+Entrée")}>
              {t("Appliquer à la carte")}
            </button>
            <button className="btn ghost" disabled={busy} onClick={() => void keepOnly()}>{t("Garder seulement le dessin")}</button>
          </div>
        </>,
        busy,
      )}
      {!strokes.length && panelEl && createPortal(<p className="note">{t("L'aperçu de ce qui sera créé apparaîtra ici dès les premiers traits.")}</p>, panelEl)}
      {!strokes.length && (
        <p className="drawhint" role="status">
          {t("Dessinez votre plan : un cadre devient une tâche, une bulle une idée, un losange un jalon, un trait relie, une flèche dit « avant », une grille devient un tableau. Écrivez dedans, en lettres détachées.")}
        </p>
      )}
      {training && <InkTraining samples={sampleList} onClose={() => setTraining(false)}
        onSave={async (next) => { const r = await api.saveInkSamples(next); qc.setQueryData(["ink-samples"], r); }} />}
    </>
  );
}

/** Aperçu : dans le panneau de détail s'il est affiché, sinon flottant sur la carte. */
function side(panelEl: HTMLElement | null | undefined, content: ReactNode, busy: boolean) {
  const box = <div className={`stackv${panelEl ? " drawside-in" : " drawpanel card"}`} aria-label={t("Ce qui sera créé")} aria-busy={busy} role="region">{content}</div>;
  return panelEl ? createPortal(box, panelEl) : box;
}

/** Ce qu'on a reconnu dans un croquis gardé tel quel. */
function figureText(it: DraftItem): string {
  const f = it.source.figure;
  const what = f === "pyramide" ? t("Pyramide de {n} étages", { n: it.source.levels ?? 2 }) : f === "triangle" ? t("Triangle") : t("Croquis");
  return t("{what} : gardé tel quel sur la carte. Choisissez un autre type pour en faire une tâche.", { what });
}

function kindLabel(k: string): string {
  return ({ phase: t("Phase"), tache: t("Tâche"), jalon: t("Jalon"), note: t("Bulle"), tableau: t("Tableau"), dessin: t("Dessin") } as Record<string, string>)[k] ?? k;
}

/** Tableau reconnu, modifiable case par case. */
function TableEdit({ rows, header, onChange }: { rows: string[][]; header: boolean; onChange: (rows: string[][], header: boolean) => void }) {
  const set = (r: number, c: number, v: string) => onChange(rows.map((row, i) => (i === r ? row.map((x, j) => (j === c ? v : x)) : row)), header);
  return (
    <div className="stackv small">
      <div className="drawtable" role="table">
        {rows.map((row, r) => (
          <div key={r} role="row" className={`row${header && r === 0 ? " head" : ""}`}>
            {row.map((cell, c) => (
              <input key={c} role="cell" value={cell} aria-label={t("Ligne {r}, colonne {c}", { r: r + 1, c: c + 1 })} onChange={(e) => set(r, c, e.target.value)} />
            ))}
          </div>
        ))}
      </div>
      <div className="row">
        <label className="row"><input type="checkbox" checked={header} onChange={(e) => onChange(rows, e.target.checked)} />{t("1re ligne = en-têtes")}</label>
        <button className="link" onClick={() => onChange([...rows, rows[0].map(() => "")], header)}>{t("+ ligne")}</button>
        <button className="link" onClick={() => onChange(rows.map((r) => [...r, ""]), header)}>{t("+ colonne")}</button>
      </div>
    </div>
  );
}

