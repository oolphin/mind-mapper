import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError, applySettings, BRAND, KIND_LABEL, type Project } from "./api";
import { BrandMark, initials, LangSwitch, ModeSwitch } from "./components/ModeSwitch";
import { setLang, t } from "./i18n";
import { setModePref } from "./theme";
import { Customize } from "./views/Customize";
import { FromDocument } from "./views/FromDocument";
import { ImportProject } from "./views/ImportProject";
import { Accounts } from "./views/Accounts";
import { Addressing } from "./views/Addressing";
import { ChangePassword } from "./views/ChangePassword";
import { FirstSteps } from "./views/FirstSteps";
import { Login } from "./views/Login";
import { Members } from "./views/Members";
import { MindMap } from "./views/MindMap";
import { NewProject } from "./views/NewProject";
import { Mfa } from "./views/Mfa";
import { Server } from "./views/Server";

type Tab = "carte" | "reip" | "membres" | "nouveau" | "comptes" | "perso" | "serveur" | "motdepasse";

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
  const [current, setCurrent] = useState<Project | null>(null);
  const [tab, setTab] = useState<Tab>("carte");
  const reloadMe = () => qc.invalidateQueries({ queryKey: ["me"] });
  const drop = useMutation({
    mutationFn: (p: { id: string; code: string }) => api.deleteProject(p.id, p.code),
    onSuccess: () => { setCurrent(null); setTab("carte"); qc.invalidateQueries({ queryKey: ["projects"] }); },
    onError: (e: Error) => alert(e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message),
  });
  function confirmDrop(p: Project) {
    const code = window.prompt(
      t("Supprimer définitivement « {title} » avec sa carte, ses membres, son adressage et ses livrables ?\n\nSaisissez le code {code} pour confirmer :", { title: p.title, code: p.code }),
    );
    if (code !== null) drop.mutate({ id: p.id, code: code.trim() });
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

  if (me.isPending || settings.isPending) return <p className="pad">{t("Chargement…")}</p>;
  if (me.isError) return <Login onDone={reloadMe} />;
  if (me.data.must_change_password || me.data.mfa_required) return <FirstSteps me={me.data} onDone={reloadMe} />;

  const list = projects.data ?? [];
  const project = (current && list.find((p) => p.id === current.id)) ?? list[0] ?? null;
  const tabBtn = (id: Tab, label: string) => (
    <button aria-current={tab === id ? "page" : undefined} onClick={() => setTab(id)}>{t(label)}</button>
  );
  const needsProject = tab === "carte" || tab === "reip" || tab === "membres";

  return (
    <div className="app">
      <header className="topbar">
        <div className="toprow">
          <div className="brand grow">
            {BRAND.logo ? <img className="logo" src={BRAND.logo} alt="" /> : <BrandMark />}
            <span>{BRAND.name}</span>
          </div>
          <LangSwitch signedIn />
          <ModeSwitch signedIn />
          <button className="userchip" onClick={() => setTab("motdepasse")} title={t("Mon compte et mot de passe")}>
            <span className="avatar" aria-hidden="true">{initials(me.data.display_name)}</span>
            {me.data.display_name}
          </button>
          <button className="btn ghost sm" onClick={async () => { await api.logout(); qc.clear(); location.reload(); }}>
            {t("Déconnexion")}
          </button>
        </div>
        <div className="toprow">
          <div className="title grow">
            <h1>{project?.title ?? t("Aucune intervention")}</h1>
            {project && <span className="kindtag">{KIND_LABEL[project.kind] ?? project.kind}</span>}
          </div>
          {list.length > 1 && (
            <select aria-label={t("Intervention")} value={project?.id}
              onChange={(e) => setCurrent(list.find((p) => p.id === e.target.value) ?? null)}>
              {list.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.title}</option>)}
            </select>
          )}
          {project?.can_edit && (
            <button className="btn ghost sm" title={t("Télécharger toute l'intervention pour la reprendre sur une autre installation")}
              disabled={exporter.isPending} onClick={() => exporter.mutate(project.id)}>
              {t("Exporter")}
            </button>
          )}
          {project?.can_edit && (
            <button className="btn ghost sm danger-ghost" title={t("Supprimer cette intervention (créée par erreur…)")}
              disabled={drop.isPending} onClick={() => confirmDrop(project)}>
              {t("Supprimer l'intervention")}
            </button>
          )}
        </div>
        <nav className="tabs" aria-label={t("Sections")}>
          {tabBtn("carte", "Mind map")}
          {tabBtn("reip", "Plan d'adressage")}
          {tabBtn("membres", "Membres")}
          {tabBtn("nouveau", "Nouvelle intervention")}
          {me.data.is_admin && tabBtn("comptes", "Comptes")}
          {me.data.is_admin && tabBtn("perso", "Personnalisation")}
          {me.data.is_admin && tabBtn("serveur", "Serveur")}
        </nav>
      </header>
      <main key={tab}>
        {needsProject && !project && (
          <div className="stackv">
            <p>{t("Vous n'êtes membre d'aucune intervention. Créez-en une, ou demandez à un chef de projet de vous ajouter.")}</p>
            <NewProject onCreated={(p) => { setCurrent(p); setTab("membres"); }} />
            <FromDocument onImported={imported} />
            <ImportProject onImported={imported} />
          </div>
        )}
        {project && tab === "carte" && <MindMap projectId={project.id} canEdit={project.can_edit} />}
        {project && tab === "reip" && <Addressing projectId={project.id} canEdit={project.can_edit} />}
        {project && tab === "membres" && (
          <Members project={project} onDeleted={() => { setCurrent(null); setTab("carte"); }} />
        )}
        {tab === "nouveau" && (
          <div className="stackv">
            <NewProject onCreated={(p) => { setCurrent(p); setTab("membres"); }} />
            <FromDocument onImported={imported} />
            <ImportProject onImported={imported} />
          </div>
        )}
        {tab === "comptes" && me.data.is_admin && <Accounts meId={me.data.id} />}
        {tab === "perso" && me.data.is_admin && <Customize />}
        {tab === "serveur" && me.data.is_admin && <Server />}
        {tab === "motdepasse" && (
          <div className="stackv">
            <ChangePassword me={me.data} onDone={() => { reloadMe(); setTab("carte"); }} />
            {!me.data.must_change_password && <Mfa me={me.data} onChange={reloadMe} />}
          </div>
        )}
      </main>
      <footer>© 2026 Guy SOW / LAB-INF0 · contact@thetekitpro.fr</footer>
    </div>
  );
}
