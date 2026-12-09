// Annotations posées sur la carte : dessins gardés tels quels et bulles de texte (idées).
// Elles vivent dans le repère de la carte (elles suivent le zoom et le déplacement) et ne
// gênent pas la carte : seuls leurs traits et leurs bulles réagissent au clic.
import { useQuery } from "@tanstack/react-query";
import { useViewport, ViewportPortal } from "@xyflow/react";
import { type PointerEvent as RPointerEvent, useRef, useState } from "react";
import { type Annotation, api } from "../../api";
import { Icon } from "../../components/Icon";
import { t } from "../../i18n";
import type { MapActions } from "../../mapActions";

function inkPath(p: number[]): string {
  if (p.length < 2) return "";
  let d = `M${p[0]} ${p[1]}`;
  for (let i = 2; i + 1 < p.length; i += 2) d += `L${p[i]} ${p[i + 1]}`;
  return p.length === 2 ? d + "l0.01 0" : d;
}

export function useAnnotations(projectId: string, live: number | false) {
  return useQuery({ queryKey: ["annotations", projectId], queryFn: () => api.annotations(projectId), refetchInterval: live });
}

export function MapAnnotations({ list, canEdit, actions, onError, hidden }: {
  list: Annotation[]; canEdit: boolean; actions: MapActions; onError: (e: Error) => void; hidden: boolean;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const [drag, setDrag] = useState<{ id: string; dx: number; dy: number } | null>(null);
  const start = useRef<{ x: number; y: number; id: string } | null>(null);
  const { zoom } = useViewport();
  if (hidden || !list.length) return null;

  function down(e: RPointerEvent, a: Annotation) {
    e.stopPropagation();
    setSelected(a.id);
    if (!canEdit) return;
    (e.currentTarget as Element).setPointerCapture(e.pointerId);
    start.current = { x: e.clientX, y: e.clientY, id: a.id };
  }
  function move(e: RPointerEvent) {
    const s = start.current;
    if (!s) return;
    setDrag({ id: s.id, dx: (e.clientX - s.x) / zoom, dy: (e.clientY - s.y) / zoom });
  }
  function up(a: Annotation) {
    const d = drag;
    start.current = null;
    setDrag(null);
    if (d && d.id === a.id && Math.hypot(d.dx, d.dy) * zoom > 3) {
      actions.patchAnnotation(a, { x: Math.round(a.x + d.dx), y: Math.round(a.y + d.dy) }).catch(onError);
    }
  }
  function editNote(a: Annotation) {
    const text = prompt(t("Texte de la bulle"), a.data.text ?? "");
    if (text !== null && text.trim() && text !== a.data.text) actions.patchAnnotation(a, { text: text.trim() }).catch(onError);
  }

  return (
    <ViewportPortal>
      <div className="annos">
        {list.map((a) => {
          const off = drag?.id === a.id ? drag : { dx: 0, dy: 0 };
          const pos = (el: HTMLDivElement | null) => {
            if (!el) return;
            el.style.transform = `translate(${a.x + off.dx}px, ${a.y + off.dy}px)`;
            el.style.width = `${a.w}px`;
            el.style.height = `${a.h}px`;
            if (a.color) el.style.setProperty("--anno", a.color);
          };
          const on = selected === a.id;
          return (
            <div key={a.id} ref={pos} className={`anno ${a.kind}${on ? " on" : ""}${canEdit ? " editable" : ""}`}
              onPointerMove={move} onPointerUp={() => up(a)} onPointerCancel={() => up(a)}>
              {a.kind === "ink" ? (
                <svg className="anno-ink" width={a.w} height={a.h} viewBox={`0 0 ${a.w} ${a.h}`} aria-label={t("Dessin à main levée")} role="img">
                  {(a.data.strokes ?? []).map((s, i) => (
                    <path key={i} d={inkPath(s.p)} stroke={s.c ?? "currentColor"} strokeWidth={s.w ?? 2} fill="none"
                      strokeLinecap="round" strokeLinejoin="round" onPointerDown={(e) => down(e, a)} />
                  ))}
                </svg>
              ) : (
                <div className={`anno-note ${a.data.shape ?? "bubble"}`} onPointerDown={(e) => down(e, a)}
                  onDoubleClick={() => canEdit && editNote(a)} title={canEdit ? t("Double-clic pour modifier, glisser pour déplacer") : undefined}>
                  {a.data.text}
                </div>
              )}
              {on && canEdit && (
                <div className="anno-tools" onPointerDown={(e) => e.stopPropagation()}>
                  {a.kind === "note" && (
                    <button className="btn ghost small tb" onClick={() => editNote(a)} aria-label={t("Modifier la bulle")} title={t("Modifier la bulle")}>
                      <Icon name="edit" />
                    </button>
                  )}
                  <button className="btn ghost small tb" onClick={() => { setSelected(null); actions.removeAnnotation(a).catch(onError); }}
                    aria-label={t("Supprimer l'annotation")} title={t("Supprimer l'annotation (Ctrl+Z pour la remettre)")}>
                    <Icon name="trash" />
                  </button>
                  <button className="btn ghost small tb" onClick={() => setSelected(null)} aria-label={t("Fermer")} title={t("Fermer")}>×</button>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </ViewportPortal>
  );
}
