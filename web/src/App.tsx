import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Project } from "./api";
import { Addressing } from "./views/Addressing";
import { Login } from "./views/Login";
import { MindMap } from "./views/MindMap";

type Tab = "carte" | "reip";

export function App() {
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects, enabled: me.isSuccess });
  const [current, setCurrent] = useState<Project | null>(null);
  const [tab, setTab] = useState<Tab>("carte");

  if (me.isPending) return <p className="pad">Chargement…</p>;
  if (me.isError) return <Login onDone={() => qc.invalidateQueries({ queryKey: ["me"] })} />;

  const project = current ?? projects.data?.[0] ?? null;

  return (
    <div className="app">
      <header className="bar">
        <div className="grow">
          <div className="brand">Mind Mapper</div>
          <h1>{project?.title ?? "Aucune intervention"}</h1>
        </div>
        {projects.data && projects.data.length > 1 && (
          <select aria-label="Intervention" value={project?.id}
            onChange={(e) => setCurrent(projects.data!.find((p) => p.id === e.target.value) ?? null)}>
            {projects.data.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.title}</option>)}
          </select>
        )}
        <span className="who">{me.data.display_name}</span>
        <button className="btn ghost" onClick={async () => { await api.logout(); qc.clear(); location.reload(); }}>
          Déconnexion
        </button>
      </header>
      <nav>
        <button aria-current={tab === "carte" ? "page" : undefined} onClick={() => setTab("carte")}>Mind map</button>
        <button aria-current={tab === "reip" ? "page" : undefined} onClick={() => setTab("reip")}>Plan de re-IP</button>
      </nav>
      <main>
        {!project && <p>Vous n'êtes membre d'aucune intervention pour l'instant.</p>}
        {project && tab === "carte" && <MindMap projectId={project.id} />}
        {project && tab === "reip" && <Addressing projectId={project.id} />}
      </main>
      <footer>© 2026 Guy SOW / LAB-INF0 · contact@thetekitpro.fr</footer>
    </div>
  );
}
