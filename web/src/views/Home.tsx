// Accueil : une page qui répond à « où en suis-je ? » dès la connexion.
//
// En haut, la date et une salutation, avec ce qui a été bouclé sur la semaine (ou le mois).
// En dessous, des widgets que chacun choisit, range et élargit : mes tâches, mes interventions,
// mon équipe (membres de mes équipes et de mes interventions, avec leur fiche), les prochaines fenêtres d'intervention, un bloc-notes.
// La disposition reste dans le navigateur, propre à chaque compte.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useMemo, useState } from "react";
import { api, ApiError, type HomePerson, KIND_LABEL, type Me, type MyTask, type PlanNode, type Project } from "../api";
import { focusNode } from "../components/CommandPalette";
import { Icon, type IconName } from "../components/Icon";
import { Swatch } from "../components/ColorPicker";
import { initials } from "../components/ModeSwitch";
import { Popover, usePop } from "../components/Popover";
import { fmtDate, fmtDateTime, t } from "../i18n";
import { mapActions } from "../mapActions";
import {
  DEFAULT_WIDGETS, greetingOf, type HomePeriod, type HomeTab, homeTabOf, isWidgetSlots, moveWidget, periodBounds, recentFirst,
  type WidgetId, type WidgetSlot, WIDGETS,
} from "../workViews";
import { useStored } from "./work/shared";

const WIDGET_INFO: Record<WidgetId, { label: string; tip: string; icon: IconName }> = {
  taches: { label: "Mes tâches", tip: "Ce qui vous est confié : à venir, en retard, terminé", icon: "mytasks" },
  interventions: { label: "Interventions", tip: "Vos interventions, les dernières ouvertes en premier", icon: "list" },
  personnes: { label: "Mon équipe", tip: "Vos équipes et ceux avec qui vous travaillez : qui a du retard, qui avance, qui a des échéances. Un clic ouvre la fiche.", icon: "people" },
  echeances: { label: "Prochaines fenêtres", tip: "Les interventions à venir, par date de début de fenêtre", icon: "calendar" },
  notes: { label: "Bloc-notes", tip: "Des notes pour vous seul, gardées par ce navigateur", icon: "note" },
};
const TAB_LABEL: Record<HomeTab, string> = { a_venir: "À venir", en_retard: "En retard", terminees: "Terminées" };
const isPeriod = (v: unknown): v is HomePeriod => v === "semaine" || v === "mois";
const isIds = (v: unknown): v is string[] => Array.isArray(v) && v.every((x) => typeof x === "string");
const isText = (v: unknown): v is string => typeof v === "string" && v.length <= 20_000;
export const RECENTS_KEY = "mm.recents";

/** Garde l'intervention ouverte en tête des récentes (dix au plus). */
export function rememberProject(id: string) {
  try {
    const raw = localStorage.getItem(RECENTS_KEY);
    const cur: unknown = raw ? JSON.parse(raw) : [];
    const list = isIds(cur) ? cur : [];
    localStorage.setItem(RECENTS_KEY, JSON.stringify([id, ...list.filter((x) => x !== id)].slice(0, 10)));
  } catch { /* stockage refusé : pas de récentes */ }
}

export function Home({ me, projects, onOpen, onNew, onPerson }: {
  me: Me; projects: Project[]; onOpen: (projectId: string) => void; onNew: () => void; onPerson: (userId: string) => void;
}) {
  const [slots, setSlots] = useStored<WidgetSlot[]>(`mm.accueil.${me.id}`, DEFAULT_WIDGETS, isWidgetSlots);
  const [period, setPeriod] = useStored<HomePeriod>("mm.accueil.periode", "semaine", isPeriod);
  const now = new Date();
  const bounds = useMemo(() => periodBounds(period), [period]); // eslint-disable-line react-hooks/exhaustive-deps
  const stats = useQuery({
    queryKey: ["home", period, bounds.start.getTime()],
    queryFn: () => api.homeStats(bounds.start, bounds.end),
    refetchInterval: 60_000,
  });
  const [addAt, toggleAdd, closeAdd] = usePop();
  const first = me.display_name.trim().split(/\s+/)[0] || me.display_name;
  const show = new Set(slots.map((s) => s.id));
  const toggleWidget = (id: WidgetId) =>
    setSlots(show.has(id) ? slots.filter((s) => s.id !== id) : [...slots, { id, wide: false }]);
  const people = stats.data?.people ?? [];

  const body: Record<WidgetId, ReactNode> = {
    taches: <TasksWidget me={me} projects={projects} onOpen={onOpen} />,
    interventions: <ProjectsWidget projects={projects} onOpen={onOpen} onNew={onNew} />,
    personnes: <PeopleWidget period={period} onPeriod={setPeriod} people={people} loading={stats.isPending} error={stats.error?.message} onPerson={onPerson} />,
    echeances: <WindowsWidget projects={projects} onOpen={onOpen} />,
    notes: <NotesWidget userId={me.id} />,
  };

  return (
    <section className="home">
      <header className="homehead">
        <div>
          <p className="homedate">{fmtDate(now, { weekday: "long", day: "numeric", month: "long" })}</p>
          <h2 className="hello">{t("{hello}, {name}", { hello: t(greetingOf(now)), name: first })}</h2>
        </div>
        <div className="homestats" role="group" aria-label={t("Votre activité")}>
          <select className="periodsel" value={period} aria-label={t("Période")} onChange={(e) => setPeriod(e.target.value as HomePeriod)}>
            <option value="semaine">{t("Ma semaine")}</option>
            <option value="mois">{t("Mon mois")}</option>
          </select>
          <span className="hstat"><Icon name="check" size={14} />{t("{n} tâche(s) terminée(s)", { n: stats.data?.completed_by_me ?? 0 })}</span>
          <span className="hstat"><Icon name="people" size={14} />{t("{n} membre(s) d'équipe", { n: people.length })}</span>
          <button type="button" className="btn ghost small" onClick={toggleAdd} aria-haspopup="dialog" aria-expanded={!!addAt}>
            <Icon name="widgets" /><span>{t("Widgets")}</span>
          </button>
          {addAt && (
            <Popover anchor={addAt} onClose={closeAdd} label={t("Widgets de l'accueil")} align="end">
              <div className="menu">
                <p className="mh">{t("Widgets affichés")}</p>
                {WIDGETS.map((id) => (
                  <label key={id} className="mcheck" title={t(WIDGET_INFO[id].tip)}>
                    <input type="checkbox" checked={show.has(id)} onChange={() => toggleWidget(id)} />
                    <Icon name={WIDGET_INFO[id].icon} /><span>{t(WIDGET_INFO[id].label)}</span>
                  </label>
                ))}
                <hr />
                <button type="button" onClick={() => { setSlots(DEFAULT_WIDGETS); closeAdd(); }}>{t("Disposition d'origine")}</button>
              </div>
            </Popover>
          )}
        </div>
      </header>
      {slots.length === 0 && (
        <div className="card empty"><p>{t("Aucun widget affiché. Le bouton Widgets, en haut à droite, en ajoute.")}</p></div>
      )}
      <div className="widgets">
        {slots.map((s, i) => (
          <Widget key={s.id} slot={s} first={i === 0} last={i === slots.length - 1}
            onWide={() => setSlots(slots.map((x) => (x.id === s.id ? { ...x, wide: !x.wide } : x)))}
            onMove={(by) => setSlots(moveWidget(slots, s.id, by))}
            onRemove={() => setSlots(slots.filter((x) => x.id !== s.id))}>
            {body[s.id]}
          </Widget>
        ))}
      </div>
    </section>
  );
}

function Widget({ slot, first, last, onWide, onMove, onRemove, children }: {
  slot: WidgetSlot; first: boolean; last: boolean; onWide: () => void; onMove: (by: -1 | 1) => void; onRemove: () => void; children: ReactNode;
}) {
  const [at, toggle, close] = usePop();
  const info = WIDGET_INFO[slot.id];
  return (
    <article className={`card widget w-${slot.id}${slot.wide ? " wide" : ""}`} aria-labelledby={`wt-${slot.id}`}>
      <header className="wtop">
        <h3 id={`wt-${slot.id}`}>{t(info.label)}</h3>
        <button type="button" className="ghosticon" onClick={toggle} aria-haspopup="dialog" aria-expanded={!!at}
          aria-label={t("Options du widget « {name} »", { name: t(info.label) })} title={t("Options du widget")}>
          <Icon name="dots" />
        </button>
        {at && (
          <Popover anchor={at} onClose={close} label={t("Options du widget « {name} »", { name: t(info.label) })} align="end">
            <div className="menu">
              <button type="button" onClick={() => { onWide(); close(); }}>{slot.wide ? t("Demi-largeur") : t("Pleine largeur")}</button>
              <button type="button" disabled={first} onClick={() => { onMove(-1); close(); }}>{t("Monter")}</button>
              <button type="button" disabled={last} onClick={() => { onMove(1); close(); }}>{t("Descendre")}</button>
              <hr />
              <button type="button" onClick={() => { onRemove(); close(); }}>{t("Retirer de l'accueil")}</button>
            </div>
          </Popover>
        )}
      </header>
      {children}
    </article>
  );
}

function Tabs<T extends string>({ value, onChange, items, label }: { value: T; onChange: (v: T) => void; items: [T, string][]; label: string }) {
  return (
    <div className="wtabs" role="tablist" aria-label={label}>
      {items.map(([id, text]) => (
        <button key={id} type="button" role="tab" aria-selected={value === id} className={value === id ? "on" : undefined} onClick={() => onChange(id)}>
          {text}
        </button>
      ))}
    </div>
  );
}

/** Mes tâches : à venir, en retard, terminées, avec une saisie rapide. */
function TasksWidget({ me, projects, onOpen }: { me: Me; projects: Project[]; onOpen: (id: string) => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["my-tasks"], queryFn: api.myTasks, refetchInterval: 30_000 });
  const [tab, setTab] = useState<HomeTab>("a_venir");
  const [creating, setCreating] = useState(false);
  const [message, setMessage] = useState("");
  const [more, setMore] = useState(false);
  const groups = useMemo(() => {
    const out: Record<HomeTab, MyTask[]> = { a_venir: [], en_retard: [], terminees: [] };
    for (const task of q.data ?? []) out[homeTabOf(task)].push(task);
    // Terminées : les plus récentes d'abord.
    out.terminees.sort((a, b) => Date.parse(b.finished_at ?? "") - Date.parse(a.finished_at ?? "") || 0);
    return out;
  }, [q.data]);
  const list = groups[tab];
  const shown = more ? list : list.slice(0, 8);

  async function toggle(task: MyTask) {
    try {
      await mapActions(task.project_id, qc).patch(task as unknown as PlanNode, { status: task.status === "termine" ? "a_faire" : "termine" });
      setMessage("");
    } catch (e) {
      setMessage(e instanceof ApiError && e.status === 409 ? t("La tâche a été modifiée entre-temps, la liste est rechargée.") : (e as Error).message);
    } finally {
      void qc.invalidateQueries({ queryKey: ["my-tasks"] });
      void qc.invalidateQueries({ queryKey: ["home"] });
    }
  }

  return (
    <>
      <Tabs label={t("Mes tâches")} value={tab} onChange={(v) => { setTab(v); setMore(false); }}
        items={(Object.keys(TAB_LABEL) as HomeTab[]).map((k) => [k, k === "en_retard" && groups.en_retard.length
          ? t("{label} ({n})", { label: t(TAB_LABEL[k]), n: groups.en_retard.length }) : t(TAB_LABEL[k])])} />
      {message && <p className="err small" role="alert">{message}</p>}
      {tab !== "terminees" && (creating
        ? <QuickTask me={me} projects={projects.filter((p) => p.can_edit)} onDone={() => setCreating(false)} />
        : <button type="button" className="addlink sec wadd" onClick={() => setCreating(true)} disabled={!projects.some((p) => p.can_edit)}
          title={projects.some((p) => p.can_edit) ? undefined : t("Il faut pouvoir modifier une intervention pour y créer une tâche")}>
          <Icon name="plus" /> {t("Créer une tâche")}
        </button>)}
      {q.isPending && <p className="note">{t("Chargement…")}</p>}
      {!q.isPending && list.length === 0 && (
        <p className="wempty">{tab === "en_retard" ? t("Rien en retard. Bravo !") : tab === "terminees" ? t("Aucune tâche terminée pour l'instant.") : t("Rien à venir pour vous.")}</p>
      )}
      <ul className="wlist">
        {shown.map((task) => (
          <li key={task.id} className={`wtask s-${task.status}`}>
            <button type="button" className={`roundcheck${task.status === "termine" ? " on" : ""}`} disabled={!task.can_status}
              aria-pressed={task.status === "termine"} onClick={() => void toggle(task)}
              aria-label={task.status === "termine" ? t("Rouvrir « {title} »", { title: task.title }) : t("Marquer « {title} » terminée", { title: task.title })}>
              <Icon name="check" size={12} />
            </button>
            <button type="button" className="rowtitle" onClick={() => { onOpen(task.project_id); focusNode(task.id); }}
              title={t("Ouvrir « {title} » sur la carte de {code}", { title: task.title, code: task.project_code })}>
              <Swatch color={task.color} />
              {task.title}
            </button>
            <span className="ptag" title={task.project_title}><Swatch color={task.project_color} size={8} />{task.project_code}</span>
            {task.status === "termine"
              ? task.finished_at && <span className="wdate">{fmtDate(task.finished_at, { day: "numeric", month: "short" })}</span>
              : task.due_at && <span className={`wdate${tab === "en_retard" ? " late" : ""}`}>{fmtDateTime(task.due_at, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</span>}
          </li>
        ))}
      </ul>
      {list.length > 8 && <button type="button" className="link small wmore" onClick={() => setMore((v) => !v)}>{more ? t("Afficher moins") : t("Afficher plus")}</button>}
    </>
  );
}

/** Saisie rapide d'une tâche depuis l'accueil : intervention, phase, nom. Elle vous est confiée. */
function QuickTask({ me, projects, onDone }: { me: Me; projects: Project[]; onDone: () => void }) {
  const qc = useQueryClient();
  const [pid, setPid] = useState(() => {
    try { const r: unknown = JSON.parse(localStorage.getItem(RECENTS_KEY) ?? "[]"); if (isIds(r)) return r.find((id) => projects.some((p) => p.id === id)) ?? projects[0]?.id ?? ""; } catch { /* rien */ }
    return projects[0]?.id ?? "";
  });
  const nodes = useQuery({ queryKey: ["nodes", pid], queryFn: () => api.nodes(pid), enabled: !!pid });
  const parents = (nodes.data ?? []).filter((n) => n.kind === "phase" || !n.parent_id);
  const [parent, setParent] = useState("");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const target = parents.find((n) => n.id === parent)?.id ?? parents[0]?.id ?? null;
  async function submit(e: FormEvent) {
    e.preventDefault();
    const v = title.trim();
    if (!v || !pid) return;
    setBusy(true);
    try {
      const actions = mapActions(pid, qc);
      const n = await actions.create({ parent_id: target, kind: target ? "tache" : "phase", title: v });
      await actions.assign(n, me.id, me.display_name);
      setTitle("");
      setErr("");
      void qc.invalidateQueries({ queryKey: ["my-tasks"] });
    } catch (e2) {
      setErr(e2 instanceof ApiError ? (e2.problems[0] ?? e2.message) : (e2 as Error).message);
    } finally { setBusy(false); }
  }
  return (
    <form className="quicktask" onSubmit={submit}>
      <input autoFocus value={title} maxLength={200} disabled={busy} placeholder={t("Nom de la tâche, puis Entrée")} aria-label={t("Nom de la tâche")}
        onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") onDone(); }} />
      <div className="qrow">
        <select value={pid} aria-label={t("Intervention")} onChange={(e) => { setPid(e.target.value); setParent(""); }}>
          {projects.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.title}</option>)}
        </select>
        <select value={target ?? ""} aria-label={t("Phase")} disabled={!parents.length} onChange={(e) => setParent(e.target.value)}>
          {parents.length === 0 && <option value="">{t("Nouvelle phase")}</option>}
          {parents.map((n) => <option key={n.id} value={n.id}>{n.title}</option>)}
        </select>
        <button className="btn small" disabled={busy || !title.trim()}>{t("Créer")}</button>
        <button type="button" className="link small" onClick={onDone}>{t("Fermer")}</button>
      </div>
      {err && <p className="err small" role="alert">{err}</p>}
    </form>
  );
}

function ProjectsWidget({ projects, onOpen, onNew }: { projects: Project[]; onOpen: (id: string) => void; onNew: () => void }) {
  const [more, setMore] = useState(false);
  const recents = (() => { try { const r: unknown = JSON.parse(localStorage.getItem(RECENTS_KEY) ?? "[]"); return isIds(r) ? r : []; } catch { return []; } })();
  const list = recentFirst(projects, recents);
  const shown = more ? list : list.slice(0, 7);
  return (
    <>
      <div className="ptiles">
        <button type="button" className="ptile new" onClick={onNew}>
          <span className="pico dashed" aria-hidden="true"><Icon name="plus" size={20} /></span>
          <span className="pname">{t("Nouveau projet / intervention")}</span>
        </button>
        {shown.map((p) => (
          <button key={p.id} type="button" className="ptile" onClick={() => onOpen(p.id)} title={p.title}>
            <span className={`pico k-${p.kind} s-${p.status}${p.color ? " tinted" : ""}`} aria-hidden="true"
              style={p.color ? { ["--c" as string]: p.color } : undefined}><Icon name="list" size={20} /></span>
            <span className="pname">{p.title}<small>{p.code} · {KIND_LABEL[p.kind] ?? p.kind}</small></span>
          </button>
        ))}
      </div>
      {list.length > 7 && <button type="button" className="link small wmore" onClick={() => setMore((v) => !v)}>{more ? t("Afficher moins") : t("Afficher plus")}</button>}
    </>
  );
}

function PeopleWidget({ period, onPeriod, people, loading, error, onPerson }: {
  period: HomePeriod; onPeriod: (p: HomePeriod) => void; people: HomePerson[];
  loading: boolean; error?: string; onPerson: (userId: string) => void;
}) {
  const [more, setMore] = useState(false);
  const shown = more ? people : people.slice(0, 6);
  return (
    <>
      <Tabs label={t("Période")} value={period} onChange={onPeriod} items={[["semaine", t("Cette semaine")], ["mois", t("Ce mois-ci")]]} />
      {loading && <p className="note">{t("Chargement…")}</p>}
      {error && <p className="err small">{error}</p>}
      {!loading && people.length === 0 && <p className="wempty">{t("Pas encore d'équipe ni de collègue sur vos interventions. L'onglet Équipes permet d'en créer une.")}</p>}
      <ul className="wlist people">
        {shown.map((p) => (
          <li key={p.user_id}>
            <span className={`avatar${p.has_login === false ? " ext" : ""}`} aria-hidden="true">{initials(p.display_name)}</span>
            <button type="button" className="rowtitle pname" onClick={() => onPerson(p.user_id)}
              title={p.has_login === false ? t("Ouvrir la fiche de {name} (intervenant sans connexion)", { name: p.display_name }) : t("Ouvrir la fiche de {name}", { name: p.display_name })}>
              <span className="pnm">{p.display_name}</span>
              {p.managed && <span className="tag mgr" title={t("Vous êtes manager d'une de ses équipes")}>{t("Mon équipe")}</span>}
            </button>
            <span className={`pcount${p.overdue ? " late" : ""}`}>{t("{n} en retard", { n: p.overdue })}</span>
            <span className="pcount">{t("{n} terminée(s)", { n: p.completed })}</span>
            <span className="pcount">{t("{n} à venir", { n: p.upcoming })}</span>
          </li>
        ))}
      </ul>
      {people.length > 6 && <button type="button" className="link small wmore" onClick={() => setMore((v) => !v)}>{more ? t("Afficher moins") : t("Afficher plus")}</button>}
    </>
  );
}

function WindowsWidget({ projects, onOpen }: { projects: Project[]; onOpen: (id: string) => void }) {
  const now = Date.now();
  const list = projects
    .filter((p) => p.window_start && Date.parse(p.window_start) >= now - 24 * 3600_000 && p.status !== "termine")
    .sort((a, b) => Date.parse(a.window_start!) - Date.parse(b.window_start!))
    .slice(0, 8);
  if (!list.length) return <p className="wempty">{t("Aucune fenêtre d'intervention à venir.")}</p>;
  return (
    <ul className="wlist">
      {list.map((p) => {
        const days = Math.ceil((Date.parse(p.window_start!) - now) / 86_400_000);
        return (
          <li key={p.id}>
            <span className="wday" aria-hidden="true">
              <b>{fmtDate(p.window_start!, { day: "numeric" })}</b>{fmtDate(p.window_start!, { month: "short" })}
            </span>
            <button type="button" className="rowtitle" onClick={() => onOpen(p.id)}><Swatch color={p.color} />{p.title}</button>
            <span className="ptag">{p.code}</span>
            <span className={`wdate${days <= 2 ? " soon" : ""}`}>
              {days <= 0 ? t("aujourd'hui") : days === 1 ? t("demain") : t("dans {n} jours", { n: days })}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function NotesWidget({ userId }: { userId: string }) {
  const [text, setText] = useStored<string>(`mm.accueil.notes.${userId}`, "", isText);
  return (
    <textarea className="wnotes" value={text} maxLength={20_000} aria-label={t("Bloc-notes")}
      placeholder={t("Notes rapides : numéros utiles, idées, rappels… Elles restent dans ce navigateur.")}
      onChange={(e) => setText(e.target.value)} />
  );
}
