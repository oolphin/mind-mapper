import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, applySettings, BRAND, KIND_LABEL, MODULES, type Project, TRASH } from "./api";
import { type Command, CommandPalette, openPalette } from "./components/CommandPalette";
import { ReauthDialog } from "./components/ReauthDialog";
import { BrandMark, initials, LangSwitch, ModeSwitch } from "./components/ModeSwitch";
import { Bell } from "./components/Bell";
import { ColorButton } from "./components/ColorPicker";
import { Icon } from "./components/Icon";
import { UndoToast } from "./components/UndoToast";
import { LANGS, setLang, t, useLang } from "./i18n";
import { MODE_LABEL, type ModePref, setModePref } from "./theme";
import { Changes } from "./views/Changes";
import { Customize } from "./views/Customize";
import { Deliverables } from "./views/Deliverables";
import { DayJ } from "./views/DayJ";
import { NotifyAdmin } from "./views/NotifyAdmin";
import { Logs } from "./views/Logs";
import { RadiusAdmin } from "./views/RadiusAdmin";
import { SsoAdmin } from "./views/SsoAdmin";
import { PortalAdmin } from "./views/PortalAdmin";
import { NotifySettings } from "./views/NotifySettings";
import { CalendarFeeds } from "./views/CalendarFeeds";
import { InkEnginePersonal } from "./views/draw/InkEngineAdmin";
import { FromDocument } from "./views/FromDocument";
import { ImportProject } from "./views/ImportProject";
import { Accounts } from "./views/Accounts";
import { Addressing } from "./views/Addressing";
import { ChangePassword } from "./views/ChangePassword";
import { FirstSteps } from "./views/FirstSteps";
import { Gantt } from "./views/Gantt";
import { Login } from "./views/Login";
import { Members } from "./views/Members";
import { MindMap } from "./views/MindMap";
import { NewProject } from "./views/NewProject";
import { Mfa } from "./views/Mfa";
import { MySessions } from "./views/MySessions";
import { MyPasskeys } from "./views/MyPasskeys";
import { Server } from "./views/Server";
import { Report } from "./views/Report";
import { TemplateLibrary, Templates } from "./views/Templates";
import { Trash } from "./views/Trash";
import { Time } from "./views/Time";
import { MyTasks } from "./views/MyTasks";
import { Home, rememberProject } from "./views/Home";
import { Teams } from "./views/Teams";
import { Costs } from "./views/Costs";
import { Portfolio } from "./views/Portfolio";

type Tab = "accueil" | "mestaches" | "temps" | "equipes" | "portefeuille" | "couts" | "carte" | "chrono" | "reip" | "changements" | "livrables" | "rapport" | "membres" | "nouveau" | "modeles" | "corbeille" | "comptes" | "perso" | "serveur" | "notifs" | "radius" | "sso" | "journaux" | "motdepasse";

/** Lien reçu par mail ou Teams : ?projet=<id> ouvre directement l'intervention. */
function linkedProject(): Project | null {
  const id = new URLSearchParams(location.search).get("projet");
  if (!id || !/^[0-9a-f-]{36}$/i.test(id)) return null;
  history.replaceState(null, "", location.pathname);
  return { id } as Project;
}

export function App() {
  const qc = useQueryClient();
  // Personnalisation (nom, logo, couleurs, libellés), lue avant tout le reste, même sans être connecté.
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.publicSettings, staleTime: 60_000 });
  useMemo(() => { if (settings.data) applySettings(settings.data); }, [settings.data]);
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const ready = me.isSuccess && !me.data.must_change_password && !me.data.mfa_required;
  // Le mode choisi sur un autre poste prend le pas sur celui gardé par ce navigateur.
  useEffect(() => { if (me.data?.theme_mode) setModePref(me.data.theme_mode); }, [me.data?.theme_mode]);
  // Même chose pour la langue enregistrée sur le compte.
  useEffect(() => { if (me.data?.lang) setLang(me.data.lang); }, [me.data?.lang]);
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects, enabled: ready });
  const [current, setCurrent] = useState<Project | null>(linkedProject);
  // Un lien vers une intervention l'ouvre directement ; sinon on arrive sur l'accueil.
  // Retour d'un essai SSO lancé depuis l'onglet SSO : on y revient pour voir le résultat.
  const [tab, setTab] = useState<Tab>(() => (
    new URLSearchParams(location.search).get("sso_test") === "1" ? "sso" : current ? "carte" : "accueil"
  ));
  // Fiche d'un membre ouverte dans l'onglet Équipes (depuis l'accueil ou une équipe)
  const [person, setPerson] = useState<string | null>(null);
  const [dayj, setDayj] = useState(false);
  const closeDayj = useCallback(() => setDayj(false), []);
  const reloadMe = () => qc.invalidateQueries({ queryKey: ["me"] });
  // Intervention qu'on vient de mettre à la corbeille : un bandeau propose de revenir en arrière.
  const [trashed, setTrashed] = useState<Project | null>(null);
  const closeTrashed = useCallback(() => setTrashed(null), []);
  const projectDeleted = (p: Project) => {
    setCurrent(null);
    setTab("carte");
    qc.invalidateQueries({ queryKey: ["projects"] });
    qc.invalidateQueries({ queryKey: ["projects-trash"] });
    setTrashed(p);
  };
  const undelete = useMutation({
    mutationFn: (p: Project) => api.restoreProject(p.id),
    onSuccess: async (_, p) => { await qc.invalidateQueries({ queryKey: ["projects"] }); qc.invalidateQueries({ queryKey: ["projects-trash"] }); setCurrent(p); },
    onError: (e: Error) => alert(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message),
  });
  const drop = useMutation({
    mutationFn: (p: Project & { confirm: string }) => api.deleteProject(p.id, p.confirm),
    onSuccess: (_, p) => projectDeleted(p),
    onError: (e: Error) => alert(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message),
  });
  function confirmDrop(p: Project) {
    const code = window.prompt(
      t("Mettre « {title} » à la corbeille avec sa carte, ses membres, son adressage et ses livrables ? Elle reste restaurable {days} jours.\n\nSaisissez le code {code} pour confirmer :", { title: p.title, code: p.code, days: TRASH.days }),
    );
    if (code !== null) drop.mutate({ ...p, confirm: code.trim() });
  }

  async function imported(id: string) {
    await qc.invalidateQueries({ queryKey: ["projects"] });
    setCurrent({ id } as Project);
    setTab("carte");
  }
  const exporter = useMutation({
    mutationFn: (pid: string) => api.exportProject(pid),
    onError: (e: Error) => alert(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message),
  });
  const recolor = useMutation({
    mutationFn: ({ id, color }: { id: string; color: string | null }) => api.setProjectColor(id, color),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["projects"] });
      void qc.invalidateQueries({ queryKey: ["my-tasks"] });
    },
    onError: (e: Error) => alert(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message),
  });
  const uiLang = useLang();
  const list = projects.data ?? [];
  const project = (current && list.find((p) => p.id === current.id)) ?? list[0] ?? null;
  const isAdmin = !!me.data?.is_admin;
  // Module Coûts : onglet montré à qui peut voir les montants de l'intervention ouverte.
  const showCosts = MODULES.costs && !!project && (project.can_edit || MODULES.costs_visible_to === "membres");
  // Interventions récentes de l'accueil : celle qu'on ouvre passe en tête.
  useEffect(() => { if (project && tab !== "accueil") rememberProject(project.id); }, [project?.id, tab]); // eslint-disable-line react-hooks/exhaustive-deps

  // Commandes de la palette Ctrl+K (les tâches de la carte y sont ajoutées par la palette elle-même)
  const commands = useMemo<Command[]>(() => {
    const go = t("Aller à"), view = t("Affichage"), work = t("Intervention"), others = t("Interventions"), account = t("Compte");
    const tabs: [Tab, string, boolean][] = [
      ["accueil", "Accueil", true], ["mestaches", "Mes tâches", true], ["temps", "Temps", true], ["equipes", "Équipes", true], ["portefeuille", "Portefeuille", MODULES.portfolio],
      ["carte", "Mind map", true], ["reip", "Plan d'adressage", true], ["couts", "Coûts", showCosts],
      ["changements", "Changements", true], ["livrables", "Livrables", true], ["membres", "Membres", true],
      ["nouveau", "Projet / Intervention", true], ["corbeille", "Corbeille", true],
      ["comptes", "Comptes", isAdmin], ["perso", "Personnalisation", isAdmin], ["serveur", "Serveur", isAdmin],
      ["notifs", "Notifications", isAdmin], ["radius", "RADIUS", isAdmin], ["sso", "SSO", isAdmin], ["journaux", "Journaux", isAdmin], ["motdepasse", "Mon compte et mot de passe", true],
    ];
    const out: Command[] = tabs.filter(([, , ok]) => ok).map(([id, label]) => ({
      id: `tab:${id}`, label: t(label), group: go, run: () => setTab(id),
    }));
    if (project) {
      out.push({ id: "dayj", label: t("Ouvrir le mode jour J"), group: work, hint: project.code, keywords: "jour j d-day nuit chrono bloqué", run: () => setDayj(true) });
    }
    if (project?.can_edit) {
      out.push({ id: "export", label: t("Exporter l'intervention"), group: work, hint: project.code, run: () => exporter.mutate(project.id) });
    }
    for (const p of list) {
      if (p.id === project?.id) continue;
      out.push({ id: `p:${p.id}`, label: p.title, group: others, hint: p.code, keywords: p.code, run: () => { setCurrent(p); setTab("carte"); } });
    }
    for (const m of ["light", "dark", "system"] as ModePref[]) {
      out.push({
        id: `mode:${m}`, label: t("Mode : {mode}", { mode: t(MODE_LABEL[m]) }), group: view, keywords: "theme thème clair sombre",
        run: () => { setModePref(m); api.savePreferences({ theme_mode: m }).catch(() => undefined); },
      });
    }
    for (const l of LANGS) {
      if (l.code === uiLang) continue;
      out.push({
        id: `lang:${l.code}`, label: t("Langue : {lang}", { lang: l.label }), group: view, keywords: "language langue",
        run: () => { api.savePreferences({ lang: l.code }).catch(() => undefined); setLang(l.code); },
      });
    }
    out.push({ id: "logout", label: t("Déconnexion"), group: account, run: async () => { await api.logout(); qc.clear(); location.reload(); } });
    return out;
  }, [list, project, isAdmin, uiLang, exporter, qc, showCosts]);

  if (me.isPending || settings.isPending) return <p className="pad">{t("Chargement…")}</p>;
  if (me.isError) return <Login onDone={reloadMe} />;
  if (me.data.must_change_password || me.data.mfa_required) return <FirstSteps me={me.data} onDone={reloadMe} />;

  const tabBtn = (id: Tab, label: string) => (
    <button aria-current={tab === id ? "page" : undefined} onClick={() => { setTab(id); if (id === "equipes") setPerson(null); }}>{t(label)}</button>
  );
  const needsProject = tab === "carte" || tab === "chrono" || tab === "reip" || tab === "livrables" || tab === "rapport" || tab === "membres" || tab === "couts";

  return (
    <div className="app">
      <header className="topbar">
        <div className="toprow">
          <div className="brand">
            {BRAND.logo ? <img className="logo" src={BRAND.logo} alt="" /> : <BrandMark />}
            <span>{BRAND.name}</span>
          </div>
          {/* Plusieurs interventions : le sélecteur sert de titre, pour ne pas l'écrire deux fois. */}
          <div className="title grow">
            {project && (project.can_edit || project.color) && (
              <ColorButton value={project.color} title={project.title} canEdit={project.can_edit}
                onPick={(c) => recolor.mutate({ id: project.id, color: c })} />
            )}
            {list.length > 1 ? (
              <select className="titlesel" aria-label={t("Intervention")} value={project?.id} title={project?.title}
                onChange={(e) => {
                  setCurrent(list.find((p) => p.id === e.target.value) ?? null);
                  // Depuis l'accueil, choisir une intervention l'ouvre.
                  if (tab === "accueil" || tab === "mestaches" || tab === "equipes" || tab === "portefeuille") setTab("carte");
                }}>
                {list.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.title}</option>)}
              </select>
            ) : <h1 title={project?.title}>{project?.title ?? t("Aucune intervention")}</h1>}
            {project && <span className="kindtag">{KIND_LABEL[project.kind] ?? project.kind}</span>}
          </div>
          {project && (
            <button className="btn sm" title={t("Vue plein écran pour la nuit d'intervention : chrono, qui fait quoi, blocages")}
              onClick={() => setDayj(true)}>
              {t("Jour J")}
            </button>
          )}
          {project?.can_edit && (
            <button className="btn ghost sm" title={t("Télécharger toute l'intervention pour la reprendre sur une autre installation")}
              disabled={exporter.isPending} onClick={() => exporter.mutate(project.id)}>
              {t("Exporter (JSON)")}
            </button>
          )}
          {project?.can_edit && (
            <button className="btn ghost sm danger-ghost iconly" title={t("Supprimer cette intervention (créée par erreur…)")}
              aria-label={t("Supprimer l'intervention")} disabled={drop.isPending} onClick={() => confirmDrop(project)}>
              <Icon name="trash" />
            </button>
          )}
          <span className="topsep" aria-hidden="true" />
          <Bell onOpenProject={(id) => { setCurrent({ id } as Project); setTab("carte"); }} />
          <button className="btn ghost sm kbd-hint" onClick={openPalette} title={t("Palette de commandes (Ctrl+K)")}
            aria-label={t("Palette de commandes (Ctrl+K)")}>
            <kbd>Ctrl</kbd><kbd>K</kbd>
          </button>
          <LangSwitch signedIn />
          <ModeSwitch signedIn />
          <button className="userchip" onClick={() => setTab("motdepasse")} title={t("Mon compte et mot de passe")}>
            <span className="avatar" aria-hidden="true">{initials(me.data.display_name)}</span>
            <span className="uname">{me.data.display_name}</span>
          </button>
          <button className="btn ghost sm iconly" aria-label={t("Déconnexion")} title={t("Déconnexion")}
            onClick={async () => { await api.logout(); qc.clear(); location.reload(); }}>
            <Icon name="logout" />
          </button>
        </div>
        <nav className="tabs" aria-label={t("Sections")}>
          {tabBtn("accueil", "Accueil")}
          {tabBtn("mestaches", "Mes tâches")}
          {tabBtn("temps", "Temps")}
          {tabBtn("equipes", "Équipes")}
          {MODULES.portfolio && tabBtn("portefeuille", "Portefeuille")}
          {tabBtn("carte", "Mind map")}
          {tabBtn("chrono", "Chronologie")}
          {tabBtn("reip", "Plan d'adressage")}
          {tabBtn("changements", "Changements")}
          {tabBtn("livrables", "Livrables")}
          {tabBtn("rapport", "Rapport")}
          {showCosts && tabBtn("couts", "Coûts")}
          {tabBtn("membres", "Membres")}
          {tabBtn("nouveau", "Projet / Intervention")}
          {tabBtn("modeles", "Modèles")}
          {tabBtn("corbeille", "Corbeille")}
          {me.data.is_admin && tabBtn("comptes", "Comptes")}
          {me.data.is_admin && tabBtn("perso", "Personnalisation")}
          {me.data.is_admin && tabBtn("serveur", "Serveur")}
          {me.data.is_admin && tabBtn("notifs", "Notifications")}
          {me.data.is_admin && tabBtn("radius", "RADIUS")}
          {me.data.is_admin && tabBtn("sso", "SSO")}
          {me.data.is_admin && tabBtn("journaux", "Journaux")}
        </nav>
      </header>
      <main key={tab} className={tab === "carte" || tab === "chrono" ? "tight" : undefined}>
        {needsProject && !project && (
          <div className="stackv">
            <p>{t("Vous n'êtes membre d'aucune intervention. Créez-en une, ou demandez à un chef de projet de vous ajouter.")}</p>
            <NewProject onCreated={(p) => { setCurrent(p); setTab("membres"); }} />
            <TemplateLibrary compact onCreated={imported} />
            <FromDocument onImported={imported} />
            <ImportProject onImported={imported} />
          </div>
        )}
        {project && tab === "carte" && <MindMap projectId={project.id} canEdit={project.can_edit} canCheck={project.can_check} onChrono={() => setTab("chrono")} />}
        {tab === "accueil" && (
          <Home me={me.data} projects={list} onNew={() => setTab("nouveau")}
            onPerson={(id) => { setPerson(id); setTab("equipes"); }}
            onOpen={(id) => { setCurrent(list.find((p) => p.id === id) ?? ({ id } as Project)); setTab("carte"); }} />
        )}
        {tab === "equipes" && (
          <Teams me={me.data} personId={person} onPerson={setPerson}
            onOpen={(id) => { setCurrent(list.find((p) => p.id === id) ?? ({ id } as Project)); setTab("carte"); }} />
        )}
        {tab === "temps" && <Time me={me.data} project={project} onOpen={(id) => { setCurrent(list.find((p) => p.id === id) ?? ({ id } as Project)); setTab("carte"); }} />}
        {tab === "mestaches" && <MyTasks onOpen={(id) => { setCurrent({ id } as Project); setTab("carte"); }} />}
        {project && tab === "chrono" && <Gantt projectId={project.id} canEdit={project.can_edit} />}
        {project && tab === "reip" && <Addressing projectId={project.id} canEdit={project.can_edit} canCheck={project.can_check} />}
        {tab === "changements" && <Changes project={project} isAdmin={isAdmin} />}
        {project && tab === "livrables" && <Deliverables projectId={project.id} isAdmin={isAdmin} />}
        {project && tab === "rapport" && <Report projectId={project.id} />}
        {project && tab === "couts" && showCosts && <Costs projectId={project.id} />}
        {tab === "portefeuille" && MODULES.portfolio && (
          <Portfolio onOpen={(id) => { setCurrent(list.find((p) => p.id === id) ?? ({ id } as Project)); setTab("carte"); }} />
        )}
        {project && tab === "membres" && (
          <div className="stackv">
            <Members project={project} onDeleted={() => projectDeleted(project)} />
            {project.can_edit && <PortalAdmin project={project} />}
          </div>
        )}
        {tab === "nouveau" && (
          <div className="stackv">
            <NewProject onCreated={(p) => { setCurrent(p); setTab("membres"); }} />
            <TemplateLibrary compact onCreated={imported} />
            <FromDocument onImported={imported} />
            <ImportProject onImported={imported} />
          </div>
        )}
        {tab === "modeles" && <Templates project={project} onCreated={imported} />}
        {tab === "corbeille" && <Trash onRestored={(id) => { setCurrent({ id } as Project); setTab("carte"); }} />}
        {tab === "comptes" && me.data.is_admin && <Accounts meId={me.data.id} />}
        {tab === "perso" && me.data.is_admin && <Customize />}
        {tab === "serveur" && me.data.is_admin && <Server mfaActive={me.data.mfa_enabled} />}
        {tab === "notifs" && me.data.is_admin && <NotifyAdmin />}
        {tab === "radius" && me.data.is_admin && <RadiusAdmin />}
        {tab === "sso" && me.data.is_admin && <SsoAdmin />}
        {tab === "journaux" && me.data.is_admin && <Logs mfaActive={me.data.mfa_enabled} />}
        {tab === "motdepasse" && (
          <div className="stackv">
            <ChangePassword me={me.data} onDone={() => { reloadMe(); setTab("carte"); }} />
            {!me.data.must_change_password && <Mfa me={me.data} onChange={reloadMe} />}
            {!me.data.must_change_password && <MySessions />}
            {!me.data.must_change_password && <MyPasskeys />}
            <NotifySettings />
            <CalendarFeeds />
            <InkEnginePersonal />
          </div>
        )}
      </main>
      {dayj && project && <DayJ projectId={project.id} onClose={closeDayj} />}
      {trashed && (
        <UndoToast message={t("« {title} » est dans la corbeille.", { title: trashed.title })}
          onUndo={() => undelete.mutate(trashed)} onClose={closeTrashed} seconds={15} />
      )}
      <CommandPalette commands={commands} project={project} />
      <ReauthDialog me={me.data} />
      <footer>© 2026 Guy SOW / LAB-INF0 · contact@thetekitpro.fr</footer>
    </div>
  );
}
