// Équipes : chaque équipe a ses managers, ses membres (comptes ou intervenants sans connexion),
// ses interventions et les tâches qu'on lui confie. Une équipe travaille seule sur ses propres
// interventions, ou avec d'autres quand on l'associe à leurs interventions.
//
// La fiche d'un membre (PersonCard) s'ouvre depuis l'équipe ou depuis l'accueil.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useMemo, useState } from "react";
import {
  api, ApiError, KIND_LABEL, type Me, type PersonProfile, ROLE_LABEL, STATUS_LABEL, type TaskRow, TEAM_ROLE_LABEL,
  type TeamDetail, type TeamRole, type TeamSummary,
} from "../api";
import { focusNode } from "../components/CommandPalette";
import { Icon } from "../components/Icon";
import { AvailabilityEditor } from "../components/Availability";
import { initials } from "../components/ModeSwitch";
import { fmtDate, fmtDateTime, t } from "../i18n";
import { BUCKETS, groupTasks, loadLevel, matchTeam, TEAM_COLORS, type TaskBucket, teamColor } from "../teamsView";
import { useStored } from "./work/shared";

const isId = (v: unknown): v is string => typeof v === "string" && v.length <= 64;
const BUCKET_LABEL: Record<TaskBucket, string> = {
  en_retard: "En retard", en_cours: "En cours", a_venir: "À venir", terminees: "Terminées",
};
const LEVEL_LABEL = { libre: "Disponible", normal: "Charge normale", charge: "Bien chargé", retard: "En retard" };
const errText = (e: unknown) => e instanceof ApiError ? (e.problems[0] ?? e.message) : (e as Error).message;

export function Teams({ me, personId, onPerson, onOpen }: {
  me: Me; personId: string | null; onPerson: (id: string | null) => void; onOpen: (projectId: string) => void;
}) {
  const [chosen, setChosen] = useStored<string>(`mm.equipes.choisie.${me.id}`, "", isId);
  const teams = useQuery({ queryKey: ["teams"], queryFn: api.teams });
  const [query, setQuery] = useState("");
  const [onlyMine, setOnlyMine] = useStored<boolean>("mm.equipes.miennes", true, (v): v is boolean => typeof v === "boolean");
  const all = teams.data ?? [];
  const mine = all.filter((x) => x.my_role);
  const list = all.filter((x) => (!onlyMine || x.my_role || (me.is_admin && !mine.length)) && matchTeam(x, query));
  const current = all.find((x) => x.id === chosen) ?? mine[0] ?? null;

  if (personId) {
    return <PersonCard id={personId} meId={me.id} onBack={() => onPerson(null)} onOpen={onOpen}
      onTeam={(id) => { setChosen(id); onPerson(null); }} />;
  }

  return (
    <section className="teamspage">
      <aside className="card teamlist" aria-label={t("Équipes")}>
        <div className="tlhead">
          <h2>{t("Équipes")}</h2>
          <span className="note small">{t("{n} équipe(s)", { n: all.length })}</span>
        </div>
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t("Chercher une équipe ou un manager")}
          aria-label={t("Chercher une équipe ou un manager")} />
        <div className="seg" role="group" aria-label={t("Équipes affichées")}>
          <button type="button" className={onlyMine ? "on" : undefined} aria-pressed={onlyMine} onClick={() => setOnlyMine(true)}>{t("Mes équipes")}</button>
          <button type="button" className={!onlyMine ? "on" : undefined} aria-pressed={!onlyMine} onClick={() => setOnlyMine(false)}>{t("Toutes")}</button>
        </div>
        {teams.isPending && <p className="note">{t("Chargement…")}</p>}
        {teams.error && <p className="err small">{errText(teams.error)}</p>}
        {!teams.isPending && list.length === 0 && (
          <p className="wempty">{all.length ? t("Aucune équipe ne correspond.") : t("Pas encore d'équipe. Créez la première ci-dessous : vous en serez le manager.")}</p>
        )}
        <ul className="tlitems">
          {list.map((x) => (
            <li key={x.id}>
              <button type="button" className={`tlitem${current?.id === x.id ? " on" : ""}`} aria-current={current?.id === x.id ? "true" : undefined}
                onClick={() => setChosen(x.id)}>
                <span className="teambadge" style={{ background: teamColor(x.name, x.color) }} aria-hidden="true">{initials(x.name)}</span>
                <span className="tlname">{x.name}
                  <small>{t("{n} membre(s)", { n: x.members })} · {t("{n} intervention(s)", { n: x.projects })}</small>
                </span>
                {x.my_role && <span className={`tag${x.my_role === "manager" ? " mgr" : ""}`}>{t(TEAM_ROLE_LABEL[x.my_role])}</span>}
              </button>
            </li>
          ))}
        </ul>
        <NewTeam onCreated={(x) => { setChosen(x.id); setOnlyMine(true); }} />
      </aside>
      <div className="teammain">
        <MyInvitations onJoined={(id) => { setChosen(id); setOnlyMine(true); }} />
        {current ? <TeamPanel key={current.id} summary={current} me={me} onPerson={onPerson} onOpen={onOpen} onGone={() => setChosen("")} />
          : <div className="card empty"><p>{t("Choisissez une équipe à gauche, ou créez la vôtre.")}</p></div>}
      </div>
    </section>
  );
}

function ColorPick({ value, onChange }: { value: string | null; onChange: (c: string) => void }) {
  return (
    <div className="colorpick" role="radiogroup" aria-label={t("Couleur")}>
      {TEAM_COLORS.map((c) => (
        <button key={c} type="button" role="radio" aria-checked={value === c} aria-label={c} className={value === c ? "on" : undefined}
          style={{ background: c }} onClick={() => onChange(c)} />
      ))}
    </div>
  );
}

function NewTeam({ onCreated }: { onCreated: (x: TeamSummary) => void }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [color, setColor] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: api.createTeam,
    onSuccess: (x) => { void qc.invalidateQueries({ queryKey: ["teams"] }); setOpen(false); setColor(null); onCreated(x); },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    create.mutate({ name: String(f.get("name")).trim(), description: String(f.get("description") || "").trim() || null, color });
  }
  if (!open) {
    return <button type="button" className="addlink sec" onClick={() => setOpen(true)}><Icon name="plus" /> {t("Nouvelle équipe")}</button>;
  }
  return (
    <form className="subform" onSubmit={submit}>
      <strong>{t("Nouvelle équipe")}</strong>
      <label>{t("Nom")}<input name="name" required minLength={2} maxLength={120} autoFocus placeholder={t("Réseau Lyon, Support N2, Prestataire X…")} /></label>
      <label>{t("Description (facultatif)")}<textarea name="description" rows={2} maxLength={2000} /></label>
      <ColorPick value={color} onChange={setColor} />
      <p className="note small">{t("Vous en serez le manager. Vous ajouterez ensuite ses membres et ses interventions.")}</p>
      {create.error && <p className="err small" role="alert">{errText(create.error)}</p>}
      <div className="row">
        <button className="btn sm" disabled={create.isPending}>{t("Créer l'équipe")}</button>
        <button type="button" className="btn ghost sm" onClick={() => setOpen(false)}>{t("Annuler")}</button>
      </div>
    </form>
  );
}

function TeamPanel({ summary, me, onPerson, onOpen, onGone }: {
  summary: TeamSummary; me: Me; onPerson: (id: string) => void; onOpen: (projectId: string) => void; onGone: () => void;
}) {
  const qc = useQueryClient();
  const member = !!summary.my_role || me.is_admin;
  const detail = useQuery({ queryKey: ["team", summary.id], queryFn: () => api.team(summary.id), enabled: member, refetchInterval: 60_000 });
  const [message, setMessage] = useState("");
  const [editing, setEditing] = useState(false);
  const refresh = (d?: TeamDetail | null) => {
    if (d) qc.setQueryData(["team", summary.id], d);
    void qc.invalidateQueries({ queryKey: ["teams"] });
    void qc.invalidateQueries({ queryKey: ["projects"] });
    void qc.invalidateQueries({ queryKey: ["home"] });
    setMessage("");
  };
  const onError = (e: Error) => setMessage(errText(e));
  const setRole = useMutation({ mutationFn: ({ id, role }: { id: string; role: TeamRole }) => api.setTeamMember(summary.id, id, role), onSuccess: refresh, onError });
  const remove = useMutation({
    mutationFn: (id: string) => api.removeTeamMember(summary.id, id),
    onSuccess: (d, id) => { refresh(d); if (id === me.id && !me.is_admin) onGone(); },
    onError,
  });
  const drop = useMutation({
    mutationFn: (name: string) => api.deleteTeam(summary.id, name),
    onSuccess: () => { refresh(); onGone(); }, onError,
  });
  const color = teamColor(summary.name, summary.color);

  function confirmDrop() {
    const name = window.prompt(t("Supprimer l'équipe « {name} » ? Ses interventions et ses tâches restent ; ses membres perdent seulement l'accès qu'ils tenaient de l'équipe.\n\nSaisissez le nom de l'équipe pour confirmer :", { name: summary.name }));
    if (name !== null) drop.mutate(name.trim());
  }

  return (
    <div className="stackv">
      <header className="card teamhead" style={{ ["--team" as string]: color }}>
        <span className="teambadge big" style={{ background: color }} aria-hidden="true">{initials(summary.name)}</span>
        <div className="grow">
          <h2>{summary.name}</h2>
          {summary.description && <p className="note">{summary.description}</p>}
          <p className="note small">
            {summary.managers.length ? t("Manager : {names}", { names: summary.managers.join(", ") }) : t("Pas encore de manager")}
          </p>
        </div>
        {summary.can_manage && (
          <div className="row">
            <button type="button" className="btn ghost sm" onClick={() => setEditing((v) => !v)}>{t("Modifier")}</button>
            <button type="button" className="btn ghost sm danger-ghost iconly" aria-label={t("Supprimer l'équipe")} title={t("Supprimer l'équipe")}
              onClick={confirmDrop} disabled={drop.isPending}><Icon name="trash" /></button>
          </div>
        )}
      </header>
      {editing && <EditTeam summary={summary} onDone={() => { setEditing(false); refresh(); }} />}
      {message && <p className="err" role="alert">{message}</p>}
      {!member && (
        <div className="card empty">
          <p>{t("Vous ne faites pas partie de cette équipe : seuls ses membres voient son travail. Demandez à un de ses managers de vous ajouter.")}</p>
        </div>
      )}
      {member && detail.isPending && <p className="note">{t("Chargement…")}</p>}
      {member && detail.error && <p className="err">{errText(detail.error)}</p>}
      {detail.data && (
        <>
          <div className="card stackv">
            <div className="tsec"><h3>{t("Membres")}</h3><span className="seccount">{detail.data.member_list.length}</span></div>
            <ul className="wlist people teammembers">
              {detail.data.member_list.map((m) => {
                const level = loadLevel(m);
                return (
                  <li key={m.user_id}>
                    <span className={`avatar${m.has_login ? "" : " ext"}`} aria-hidden="true">{initials(m.display_name)}</span>
                    <button type="button" className="rowtitle pname" onClick={() => onPerson(m.user_id)}
                      title={t("Ouvrir la fiche de {name}", { name: m.display_name })}>
                      {m.display_name}
                      {!m.has_login && <small className="note"> · {t("intervenant sans connexion")}</small>}
                    </button>
                    <span className={`loadtag l-${level}`} title={t("{a} en retard, {b} en cours, {c} à venir dans les interventions de l'équipe", { a: m.overdue, b: m.in_progress, c: m.upcoming })}>
                      {t(LEVEL_LABEL[level])}
                    </span>
                    <span className="pcount">{t("{n} en cours", { n: m.in_progress })}</span>
                    <span className="pcount">{t("{n} à venir", { n: m.upcoming })}</span>
                    {summary.can_manage ? (
                      <select aria-label={t("Rôle de {name} dans l'équipe", { name: m.display_name })} value={m.role}
                        onChange={(e) => setRole.mutate({ id: m.user_id, role: e.target.value as TeamRole })}>
                        <option value="membre">{t("Membre")}</option>
                        <option value="manager" disabled={!m.has_login}>{t("Manager")}</option>
                      </select>
                    ) : <span className={`tag${m.role === "manager" ? " mgr" : ""}`}>{t(TEAM_ROLE_LABEL[m.role])}</span>}
                    {(summary.can_manage || m.user_id === me.id) && (
                      <button type="button" className="linkish" onClick={() => remove.mutate(m.user_id)}>
                        {m.user_id === me.id ? t("Quitter") : t("Retirer")}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
            {summary.can_manage && <PendingInvitations detail={detail.data} onDone={refresh} />}
            {summary.can_manage && <AddTeamMember detail={detail.data} onDone={refresh} />}
          </div>
          <TeamProjects detail={detail.data} onOpen={onOpen} />
          <div className="card stackv">
            <div className="tsec"><h3>{t("Tâches confiées à l'équipe")}</h3><span className="seccount">{detail.data.tasks.length}</span></div>
            <p className="note small">{t("Une tâche se confie à une équipe depuis son panneau de détail, sur la carte. Utile pour partager le travail entre équipes.")}</p>
            <TaskList tasks={detail.data.tasks} onOpen={onOpen} empty={t("Aucune tâche confiée à l'équipe pour l'instant.")} />
          </div>
        </>
      )}
    </div>
  );
}

function EditTeam({ summary, onDone }: { summary: TeamSummary; onDone: () => void }) {
  const [color, setColor] = useState<string | null>(summary.color);
  const save = useMutation({ mutationFn: (body: { name: string; description: string | null; color: string | null }) => api.updateTeam(summary.id, body), onSuccess: onDone });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    save.mutate({ name: String(f.get("name")).trim(), description: String(f.get("description") || "").trim() || null, color });
  }
  return (
    <form className="card subform" onSubmit={submit}>
      <label>{t("Nom")}<input name="name" required minLength={2} maxLength={120} defaultValue={summary.name} /></label>
      <label>{t("Description (facultatif)")}<textarea name="description" rows={2} maxLength={2000} defaultValue={summary.description ?? ""} /></label>
      <ColorPick value={color} onChange={setColor} />
      {save.error && <p className="err small" role="alert">{errText(save.error)}</p>}
      <div className="row"><button className="btn sm" disabled={save.isPending}>{t("Enregistrer")}</button></div>
    </form>
  );
}

/** Invitations envoyées par l'équipe, en attente de réponse (vues des managers). */
function PendingInvitations({ detail, onDone }: { detail: TeamDetail; onDone: (d?: TeamDetail | null) => void }) {
  const drop = useMutation({ mutationFn: (userId: string) => api.dropTeamInvitation(detail.id, userId), onSuccess: () => onDone() });
  const list = detail.invitations ?? [];
  if (!list.length) return null;
  return (
    <div className="stackv">
      <h4>{t("Invitations en attente")}</h4>
      <ul className="plain">
        {list.map((i) => (
          <li key={i.user_id} className="row">
            <span>{i.display_name}</span>
            <span className="tag">{t(TEAM_ROLE_LABEL[i.role as TeamRole] ?? i.role)}</span>
            <span className="note small">{t("invité le {date}", { date: fmtDate(i.created_at) })}</span>
            <button type="button" className="linkish" onClick={() => drop.mutate(i.user_id)} disabled={drop.isPending}>{t("Retirer")}</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Invitations reçues : la personne décide elle-même d'entrer dans une équipe. */
function MyInvitations({ onJoined }: { onJoined: (teamId: string) => void }) {
  const qc = useQueryClient();
  const invites = useQuery({ queryKey: ["team-invitations"], queryFn: api.myTeamInvitations });
  const done = () => { void qc.invalidateQueries({ queryKey: ["team-invitations"] }); void qc.invalidateQueries({ queryKey: ["teams"] }); };
  const accept = useMutation({ mutationFn: (teamId: string) => api.acceptTeamInvitation(teamId), onSuccess: (_d, teamId) => { done(); onJoined(teamId); } });
  const decline = useMutation({ mutationFn: (i: { team: string; user: string }) => api.dropTeamInvitation(i.team, i.user), onSuccess: done });
  const list = invites.data ?? [];
  if (!list.length) return null;
  return (
    <div className="card stackv" role="region" aria-label={t("Invitations reçues")}>
      <h3>{t("Invitations reçues")}</h3>
      <p className="note small">{t("Le manager d'une équipe voit vos temps et vos absences, et peut les saisir pour vous. Acceptez seulement les équipes où vous travaillez.")}</p>
      <ul className="plain">
        {list.map((i) => (
          <li key={i.team_id} className="row">
            <strong>{i.team_name}</strong>
            <span className="note small">{i.invited_by ? t("de {name}", { name: i.invited_by }) : ""} · {t(TEAM_ROLE_LABEL[i.role as TeamRole] ?? i.role)}</span>
            <button type="button" className="btn sm" onClick={() => accept.mutate(i.team_id)} disabled={accept.isPending}>{t("Accepter")}</button>
            <button type="button" className="btn ghost sm" onClick={() => decline.mutate({ team: i.team_id, user: i.user_id })} disabled={decline.isPending}>{t("Refuser")}</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function AddTeamMember({ detail, onDone }: { detail: TeamDetail; onDone: (d?: TeamDetail | null) => void }) {
  const qc = useQueryClient();
  const people = useQuery({ queryKey: ["directory"], queryFn: api.directory });
  const [mode, setMode] = useState<"compte" | "nouveau">("compte");
  const [err, setErr] = useState("");
  const inside = new Set([...detail.member_list.map((m) => m.user_id), ...(detail.invitations ?? []).map((i) => i.user_id)]);
  const candidates = (people.data ?? []).filter((p) => !inside.has(p.id) && p.display_name !== "Compte supprimé");
  const add = useMutation({
    mutationFn: ({ id, role }: { id: string; role: TeamRole }) => api.setTeamMember(detail.id, id, role),
    onSuccess: (d) => { setErr(""); onDone(d); }, onError: (e: Error) => setErr(errText(e)),
  });
  const create = useMutation({
    mutationFn: (body: { display_name: string; email: string | null }) => api.createTeamPerson(detail.id, body),
    onSuccess: () => { setErr(""); void qc.invalidateQueries({ queryKey: ["directory"] }); void qc.invalidateQueries({ queryKey: ["team", detail.id] }); onDone(); },
    onError: (e: Error) => setErr(errText(e)),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    if (mode === "compte") {
      const id = String(f.get("user") || "");
      if (id) add.mutate({ id, role: f.get("role") as TeamRole });
    } else {
      const email = String(f.get("email") || "").trim();
      create.mutate({ display_name: String(f.get("name")).trim(), email: email || null });
    }
    e.currentTarget.reset();
  }
  return (
    <form className="addform teamadd" onSubmit={submit}>
      <div className="seg" role="group" aria-label={t("Ajouter")}>
        <button type="button" className={mode === "compte" ? "on" : undefined} aria-pressed={mode === "compte"} onClick={() => setMode("compte")}>{t("Une personne existante")}</button>
        <button type="button" className={mode === "nouveau" ? "on" : undefined} aria-pressed={mode === "nouveau"} onClick={() => setMode("nouveau")}>{t("Un nouvel intervenant")}</button>
      </div>
      {mode === "compte" ? (
        <>
          <label>{t("Compte ou intervenant")}
            <select name="user" defaultValue="" required>
              <option value="" disabled>{t("Choisir…")}</option>
              {candidates.map((p) => <option key={p.id} value={p.id}>{p.display_name}{p.has_login ? (p.email ? ` · ${p.email}` : "") : t(" (intervenant)")}</option>)}
            </select>
          </label>
          <label>{t("Rôle")}
            <select name="role" defaultValue="membre">
              <option value="membre">{t("Membre")}</option>
              <option value="manager">{t("Manager")}</option>
            </select>
          </label>
          <button className="btn sm" disabled={add.isPending || !candidates.length}>{t("Ajouter")}</button>
        </>
      ) : (
        <>
          <label>{t("Nom")}<input name="name" required minLength={2} maxLength={120} placeholder={t("Prénom Nom ou société")} /></label>
          <label>{t("E-mail (facultatif)")}<input name="email" type="email" /></label>
          <button className="btn sm" disabled={create.isPending}>{t("Créer et ajouter")}</button>
        </>
      )}
      <p className="note small">{mode === "compte"
        ? t("Un membre a accès aux interventions de l'équipe. Un manager gère l'équipe et pilote ses interventions. Une personne qui se connecte reçoit une invitation et rejoint l'équipe quand elle l'accepte.")
        : t("Sans accès à l'application : il pourra être affecté aux tâches. Un administrateur peut lui ouvrir un accès plus tard.")}</p>
      {err && <p className="err small" role="alert">{err}</p>}
    </form>
  );
}

function TeamProjects({ detail, onOpen }: { detail: TeamDetail; onOpen: (id: string) => void }) {
  return (
    <div className="card stackv">
      <div className="tsec"><h3>{t("Interventions de l'équipe")}</h3><span className="seccount">{detail.project_list.length}</span></div>
      <p className="note small">{t("Une équipe propriétaire porte l'intervention : ses managers la pilotent. Une équipe associée y travaille avec le rôle choisi. On rattache une équipe depuis l'onglet Membres de l'intervention, ou en créant l'intervention pour l'équipe.")}</p>
      {detail.project_list.length === 0 ? <p className="wempty">{t("Aucune intervention pour l'instant.")}</p> : (
        <ul className="wlist">
          {detail.project_list.map((p) => (
            <li key={p.id}>
              <span className={`dot s-${p.status}`} aria-hidden="true" />
              <button type="button" className="rowtitle" disabled={!p.can_open} onClick={() => onOpen(p.id)}
                title={p.can_open ? t("Ouvrir la carte de {code}", { code: p.code }) : t("Vous n'avez pas accès à cette intervention")}>
                {p.title}
              </button>
              <span className="ptag">{p.code}</span>
              <span className="tag">{p.owner ? t("Propriétaire") : t("Associée")}</span>
              <span className="note small">{ROLE_LABEL[p.role]}</span>
              {p.window_start && <span className="wdate">{fmtDate(p.window_start, { day: "numeric", month: "short" })}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function TaskList({ tasks, onOpen, empty }: { tasks: TaskRow[]; onOpen: (projectId: string) => void; empty: string }) {
  const groups = useMemo(() => groupTasks(tasks), [tasks]);
  const [tab, setTab] = useState<TaskBucket>(() => BUCKETS.find((b) => groups[b].length && b !== "terminees") ?? "a_venir");
  const list = groups[tab];
  if (!tasks.length) return <p className="wempty">{empty}</p>;
  return (
    <>
      <div className="wtabs" role="tablist" aria-label={t("Tâches")}>
        {BUCKETS.map((b) => (
          <button key={b} type="button" role="tab" aria-selected={tab === b} className={tab === b ? "on" : undefined} onClick={() => setTab(b)}>
            {t("{label} ({n})", { label: t(BUCKET_LABEL[b]), n: groups[b].length })}
          </button>
        ))}
      </div>
      {list.length === 0 && <p className="wempty">{t("Rien ici.")}</p>}
      <ul className="wlist">
        {list.map((task) => (
          <li key={task.id} className={`wtask s-${task.status}`}>
            <span className={`dot s-${task.status}`} title={STATUS_LABEL[task.status]} aria-hidden="true" />
            <button type="button" className="rowtitle" disabled={!task.can_open}
              onClick={() => { onOpen(task.project_id); focusNode(task.id); }}
              title={task.can_open ? t("Ouvrir « {title} » sur la carte de {code}", { title: task.title, code: task.project_code })
                : t("Vous n'avez pas accès à cette intervention")}>
              {task.title}{task.is_lead && <span className="leadtag"> ★</span>}
            </button>
            <span className="ptag" title={task.project_title}>{task.project_code}</span>
            {task.status === "termine"
              ? task.finished_at && <span className="wdate">{fmtDate(task.finished_at, { day: "numeric", month: "short" })}</span>
              : task.due_at && <span className={`wdate${tab === "en_retard" ? " late" : ""}`}>{fmtDateTime(task.due_at, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</span>}
          </li>
        ))}
      </ul>
    </>
  );
}

/** Fiche d'un membre : ses équipes, ses interventions et ses tâches, selon le lien qu'on a avec lui. */
export function PersonCard({ id, meId, onBack, onOpen, onTeam }: {
  id: string; meId: string; onBack: () => void; onOpen: (projectId: string) => void; onTeam: (teamId: string) => void;
}) {
  const q = useQuery({ queryKey: ["person", id], queryFn: () => api.person(id), retry: false });
  return (
    <section className="stackv personcard">
      <div className="row"><button type="button" className="btn ghost sm" onClick={onBack}>← {t("Retour aux équipes")}</button></div>
      {q.isPending && <p className="note">{t("Chargement…")}</p>}
      {q.error && (
        <div className="card empty">
          <p>{q.error instanceof ApiError && q.error.status === 404
            ? t("Cette fiche ne vous est pas accessible : il faut être son manager, travailler dans la même équipe ou sur une même intervention.")
            : errText(q.error)}</p>
        </div>
      )}
      {q.data && <PersonBody p={q.data} self={q.data.id === meId} onOpen={onOpen} onTeam={onTeam} />}
    </section>
  );
}

function PersonBody({ p, self, onOpen, onTeam }: { p: PersonProfile; self: boolean; onOpen: (id: string) => void; onTeam: (id: string) => void }) {
  const late = p.tasks.filter((x) => x.status !== "termine" && x.due_at && Date.parse(x.due_at) < Date.now()).length;
  const open = p.tasks.filter((x) => x.status !== "termine").length;
  return (
    <>
      <header className="card teamhead">
        <span className={`avatar big${p.has_login ? "" : " ext"}`} aria-hidden="true">{initials(p.display_name)}</span>
        <div className="grow">
          <h2>{p.display_name}</h2>
          <p className="note small">
            {p.has_login ? t("Compte de l'application") : t("Intervenant sans connexion")}
            {p.email && <> · <span className="mono">{p.email}</span></>}
          </p>
          <p className="note small">
            {self ? t("Votre propre fiche.")
              : p.access === "full" ? t("Vous voyez tout son travail : vous êtes son manager ou administrateur.")
                : t("Vous voyez son travail dans les interventions auxquelles vous avez accès.")}
          </p>
        </div>
        <div className="pkpis">
          <span className="pkpi"><b>{p.projects.length}</b>{t("intervention(s)")}</span>
          <span className="pkpi"><b>{open}</b>{t("tâche(s) ouvertes")}</span>
          <span className={`pkpi${late ? " late" : ""}`}><b>{late}</b>{t("en retard")}</span>
        </div>
      </header>
      <AvailabilityEditor personId={p.id} />
      <div className="card stackv">
        <div className="tsec"><h3>{t("Équipes")}</h3><span className="seccount">{p.teams.length}</span></div>
        {p.teams.length === 0 ? <p className="wempty">{t("Dans aucune équipe.")}</p> : (
          <div className="teamchips">
            {p.teams.map((x) => (
              <button key={x.id} type="button" className="teamchip" onClick={() => onTeam(x.id)} title={t("Ouvrir l'équipe")}>
                <span className="teamdot" style={{ background: teamColor(x.name, x.color) }} aria-hidden="true" />
                {x.name}<small>{t(TEAM_ROLE_LABEL[x.role])}</small>
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="card stackv">
        <div className="tsec"><h3>{t("Interventions")}</h3><span className="seccount">{p.projects.length}</span></div>
        {p.projects.length === 0 ? <p className="wempty">{t("Aucune intervention visible.")}</p> : (
          <ul className="wlist">
            {p.projects.map((x) => (
              <li key={x.id}>
                <span className={`dot s-${x.status}`} aria-hidden="true" />
                <button type="button" className="rowtitle" disabled={!x.can_open} onClick={() => onOpen(x.id)}
                  title={x.can_open ? t("Ouvrir la carte de {code}", { code: x.code }) : t("Vous n'avez pas accès à cette intervention")}>
                  {x.title}<small className="note"> · {KIND_LABEL[x.kind] ?? x.kind}</small>
                </button>
                <span className="ptag">{x.code}</span>
                <span className="note small">{x.role ? ROLE_LABEL[x.role] : t("Affecté à des tâches")}</span>
                <span className="pcount">{t("{done}/{total} terminée(s)", { done: x.done, total: x.tasks })}</span>
                {x.overdue > 0 && <span className="pcount late">{t("{n} en retard", { n: x.overdue })}</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="card stackv">
        <div className="tsec"><h3>{t("Tâches")}</h3><span className="seccount">{p.tasks.length}</span></div>
        <TaskList tasks={p.tasks} onOpen={onOpen} empty={t("Aucune tâche affectée.")} />
      </div>
    </>
  );
}
