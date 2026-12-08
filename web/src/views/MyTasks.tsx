// Mes tâches : tout ce qui m'est confié, toutes interventions confondues, rangé par date.
// C'est une lecture des cartes, pas une copie : changer un statut ici le change sur la carte,
// avec une étape d'annulation dans l'historique de l'intervention concernée.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type MyTask, type PlanNode, type Status } from "../api";
import { ChecklistBlock, ChecklistChip, ChecklistProvider, ChecklistSwitch, useChecklistDisplay } from "../components/ChecklistBlock";
import { focusNode } from "../components/CommandPalette";
import { StatusButton } from "../components/StatusButton";
import { Swatch } from "../components/ColorPicker";
import { historyFor, typing } from "../history";
import { fmtDateTime, t } from "../i18n";
import { mapActions } from "../mapActions";
import { newlyCleared } from "../pasteList";
import { type Bucket, BUCKETS, bucketOf } from "../workViews";
import { Due } from "./work/shared";
import { AcceptanceBadge } from "../components/Acceptance";

const TITLE: Record<Bucket, string> = {
  retard: "En retard",
  aujourdhui: "Aujourd'hui",
  semaine: "Cette semaine",
  plus_tard: "Plus tard",
  sans_date: "Sans date",
  termine: "Terminées",
};

export function MyTasks({ onOpen }: { onOpen: (projectId: string) => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["my-tasks"], queryFn: api.myTasks, refetchInterval: 30_000 });
  const [showDone, setShowDone] = useState(false);
  const [message, setMessage] = useState("");
  // Dernière intervention touchée ici : Ctrl+Z annule dans son historique.
  const [last, setLast] = useState<string | null>(null);
  const checklists = useChecklistDisplay("mes-taches");
  // Check-list finie ici : la tâche s'illumine un instant, comme sur la carte.
  const [cleared, setCleared] = useState<Set<string>>(new Set());
  const lastDone = useRef<Map<string, boolean> | null>(null);
  useEffect(() => {
    if (!q.data) return;
    const { now, ids } = newlyCleared(lastDone.current, q.data.map((x) => ({ id: x.id, checklist: x.checklist ?? [] })));
    lastDone.current = now;
    if (!ids.length) return;
    setCleared((c) => new Set([...c, ...ids]));
    const timer = window.setTimeout(() => setCleared((c) => { const next = new Set(c); ids.forEach((id) => next.delete(id)); return next; }), 2600);
    return () => window.clearTimeout(timer);
  }, [q.data]);

  const groups = useMemo(() => {
    const now = new Date();
    const out = new Map<Bucket, MyTask[]>(BUCKETS.map((b) => [b, []]));
    for (const task of q.data ?? []) out.get(bucketOf(task, now))!.push(task);
    return out;
  }, [q.data]);

  async function setStatus(task: MyTask, status: Status) {
    try {
      // La tâche porte de quoi construire l'étape d'annulation (version, titre, statut d'avant).
      await mapActions(task.project_id, qc).patch(task as unknown as PlanNode, { status });
      setLast(task.project_id);
      setMessage("");
    } catch (e) {
      setMessage(e instanceof ApiError && e.status === 409 ? t("La tâche a été modifiée entre-temps, la liste est rechargée.") : (e as Error).message);
    } finally {
      void qc.invalidateQueries({ queryKey: ["my-tasks"] });
    }
  }
  /** Cocher un point : affiché tout de suite, puis enregistré avec son étape Ctrl+Z. */
  async function check(nodeId: string, itemId: string, done: boolean) {
    const task = q.data?.find((x) => x.id === nodeId);
    const item = task?.checklist?.find((c) => c.id === itemId);
    if (!task || !item || item.is_done === done) return;
    qc.setQueryData<MyTask[]>(["my-tasks"], (all) => all?.map((x) => (x.id !== nodeId ? x
      : { ...x, items_done: x.items_done + (done ? 1 : -1), checklist: x.checklist?.map((c) => (c.id === itemId ? { ...c, is_done: done } : c)) })));
    try {
      await mapActions(task.project_id, qc).toggleItem({ ...task, checklist: task.checklist ?? [] } as unknown as PlanNode, item, done);
      setLast(task.project_id);
      setMessage("");
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      void qc.invalidateQueries({ queryKey: ["my-tasks"] });
    }
  }
  async function undo() {
    if (!last) return;
    const err = await historyFor(last).undo();
    setMessage(err ?? "");
    void qc.invalidateQueries({ queryKey: ["my-tasks"] });
  }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || typing(e.target) || e.key.toLowerCase() !== "z" || !last) return;
      e.preventDefault();
      void undo();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }); // eslint-disable-line react-hooks/exhaustive-deps

  if (q.isPending) return <p>{t("Chargement…")}</p>;
  if (q.error) return <p className="err">{q.error.message}</p>;
  const open = (q.data ?? []).filter((x) => x.status !== "termine").length;

  return (
    <ChecklistProvider value={{ onCheck: (n, i, d) => void check(n, i, d), cleared }}>
    <section className="mytasks stackv">
      <div className="row">
        <h2 className="spacer">{t("Mes tâches")}</h2>
        <span className="note">{t("{n} à faire", { n: open })}</span>
        <ChecklistSwitch display={checklists} />
        <label className="fcheck"><input type="checkbox" checked={showDone} onChange={(e) => setShowDone(e.target.checked)} /> <span>{t("Afficher les terminées")}</span></label>
      </div>
      <p className="note">{t("Les tâches où vous êtes affecté, dans toutes vos interventions. Cliquez un titre pour l'ouvrir sur sa carte.")}</p>
      {message && <p className="err" role="alert">{message}</p>}
      {last && historyFor(last).canUndo && (
        <p className="note small">{t("Ctrl+Z annule votre dernier changement.")} <button className="link small" onClick={() => void undo()}>{t("Annuler")}</button></p>
      )}
      {(q.data ?? []).length === 0 && (
        <div className="card empty"><p>{t("Rien ne vous est confié pour l'instant. Un chef de projet vous affecte une tâche en glissant votre nom dessus sur la carte.")}</p></div>
      )}
      {BUCKETS.filter((b) => b !== "termine" || showDone).map((b) => {
        const list = groups.get(b)!;
        if (!list.length) return null;
        return (
          <div key={b} className={`card mybucket b-${b}`}>
            <h3>{t(TITLE[b])} <span className="count">{list.length}</span></h3>
            <ul>
              {list.map((task) => (
                <li key={task.id} className={`mytask s-${task.status}${task.color ? " tinted-li" : ""}`}
                  style={task.color ? { ["--c" as string]: task.color } : undefined}>
                  <StatusButton status={task.status} title={task.title} canStatus={task.can_status} onPick={(s) => void setStatus(task, s)} />
                  <div className="mtmain">
                    <button type="button" className="rowtitle" onClick={() => { onOpen(task.project_id); focusNode(task.id); }}
                      title={t("Ouvrir « {title} » sur la carte de {code}", { title: task.title, code: task.project_code })}>
                      <Swatch color={task.color} />
                      {task.kind === "jalon" && <span className="mk">◆ </span>}
                      {task.is_key_point && <span className="mk key">★ </span>}
                      {task.title}
                    </button>
                    <span className="mtpath"><Swatch color={task.project_color} size={8} /><b>{task.project_code}</b>{task.path.length > 0 && ` · ${task.path.join(" › ")}`}</span>
                  </div>
                  <AcceptanceBadge acc={task.acceptance} compact />
                  {task.is_lead && <span className="leadtag" title={t("Vous êtes responsable de cette tâche")}>{t("★ responsable")}</span>}
                  {task.checklist?.length ? <ChecklistChip node={{ ...task, checklist: task.checklist }} display={checklists} />
                    : task.items_total > 0 && <span className="pts" title={t("Check-list")}>☑ {task.items_done}/{task.items_total}</span>}
                  <Due node={task}>{task.start_at && <span className="note small">{t("début {date}", { date: fmtDateTime(task.start_at, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) })}</span>}</Due>
                  {!!task.checklist?.length && checklists.shown(task.id) && (
                    <div className="mtchecks"><ChecklistBlock node={{ ...task, checklist: task.checklist }} canCheck={task.can_status} /></div>
                  )}
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </section>
    </ChecklistProvider>
  );
}
