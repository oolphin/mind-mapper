import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type FormEvent, useState } from "react";
import { api, ApiError, type Project, type Template, type TemplateCheck } from "../api";
import { fmtDate, t } from "../i18n";

const MAX = 20 * 1024 * 1024;

function why(e: Error): string {
  return e instanceof ApiError ? (e.problems.join(" ; ") || e.message) : e.message;
}

function contents(x: Pick<Template, "tasks" | "checklist_items" | "dependencies" | "plans" | "mappings" | "people">): string {
  return t("{tasks} tâche(s), {items} point(s) de check-list, {deps} dépendance(s), {plans} plan(s) d'adressage, {mappings} équipement(s), {people} personne(s)", {
    tasks: x.tasks, items: x.checklist_items, deps: x.dependencies, plans: x.plans, mappings: x.mappings, people: x.people,
  });
}

/** Bibliothèque de modèles : enregistrer l'intervention en cours, réutiliser, partager. */
export function Templates({ project, onCreated }: { project: Project | null; onCreated: (id: string) => void }) {
  return (
    <div className="stackv narrow wide">
      <p className="note">
        {t("Un modèle reprend la carte, les check-lists, les dépendances et les livrables d'une intervention, remis à zéro. Créez une nouvelle intervention en un clic à partir d'un modèle, ou partagez-le avec une autre équipe par fichier.")}
      </p>
      {project?.can_edit && <SaveTemplate project={project} />}
      <TemplateLibrary onCreated={onCreated} />
      <ImportTemplate />
    </div>
  );
}

function SaveTemplate({ project }: { project: Project }) {
  const qc = useQueryClient();
  const [done, setDone] = useState("");
  const save = useMutation({
    mutationFn: (body: Parameters<typeof api.saveTemplate>[1]) => api.saveTemplate(project.id, body),
    onSuccess: (tpl) => { qc.invalidateQueries({ queryKey: ["templates"] }); setDone(tpl.name); },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setDone("");
    save.mutate({
      name: String(f.get("name")).trim(),
      description: String(f.get("description") ?? "").trim() || null,
      include_addressing: f.get("addressing") === "on",
      include_people: f.get("people") === "on",
    });
  }
  return (
    <form className="card stackv" onSubmit={submit} key={project.id}>
      <strong>{t("Enregistrer « {title} » comme modèle", { title: project.title })}</strong>
      <div className="addform">
        <label>{t("Nom du modèle")}
          <input name="name" required minLength={2} maxLength={160} defaultValue={project.title} />
        </label>
        <label>{t("Description")}
          <input name="description" maxLength={2000} placeholder={t("Quand s'en servir, ce qu'il faut adapter…")} />
        </label>
      </div>
      <div className="row">
        <label className="inline"><input name="addressing" type="checkbox" defaultChecked /> {t("Garder le plan d'adressage")}</label>
        <label className="inline"><input name="people" type="checkbox" /> {t("Garder les personnes affectées aux tâches")}</label>
      </div>
      <p className="note">{t("Les tâches repassent à « À faire », les cases sont décochées. Les échéances sont gardées par rapport au début de la fenêtre d'intervention. Les incidents et le rapport ne sont pas repris.")}</p>
      {save.error && <p className="err" role="alert">{why(save.error)}</p>}
      {done && <p className="ok" role="status">{t("Modèle « {name} » ajouté à la bibliothèque.", { name: done })}</p>}
      <div className="row"><button className="btn" disabled={save.isPending}>{t("Enregistrer comme modèle")}</button></div>
    </form>
  );
}

/** Liste des modèles. compact : seulement le bouton pour créer une intervention (onglet Nouvelle intervention). */
export function TemplateLibrary({ onCreated, compact = false }: { onCreated: (id: string) => void; compact?: boolean }) {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["templates"], queryFn: api.templates, staleTime: 0 });
  const [using, setUsing] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const failed = (e: Error) => setMessage(why(e));
  const exporter = useMutation({ mutationFn: (id: string) => api.exportTemplate(id), onError: failed });
  const rename = useMutation({
    mutationFn: ({ id, body }: { id: string; body: { name?: string; description?: string | null } }) => api.updateTemplate(id, body),
    onSuccess: () => { setMessage(""); qc.invalidateQueries({ queryKey: ["templates"] }); },
    onError: failed,
  });
  const drop = useMutation({
    mutationFn: (id: string) => api.deleteTemplate(id),
    onSuccess: () => { setMessage(""); qc.invalidateQueries({ queryKey: ["templates"] }); },
    onError: failed,
  });
  function askRename(tpl: Template) {
    const name = window.prompt(t("Nouveau nom du modèle :"), tpl.name);
    if (name === null || !name.trim() || name.trim() === tpl.name) return;
    rename.mutate({ id: tpl.id, body: { name: name.trim() } });
  }
  function askDescription(tpl: Template) {
    const d = window.prompt(t("Description du modèle :"), tpl.description ?? "");
    if (d === null) return;
    rename.mutate({ id: tpl.id, body: { description: d.trim() || null } });
  }
  function askDelete(tpl: Template) {
    if (window.confirm(t("Supprimer le modèle « {name} » ? Les interventions déjà créées depuis ce modèle ne changent pas.", { name: tpl.name }))) {
      drop.mutate(tpl.id);
    }
  }

  const rows = list.data ?? [];
  if (compact && list.isSuccess && rows.length === 0) return null;
  return (
    <section className="card stackv" aria-label={t("Bibliothèque de modèles")}>
      <strong>{compact ? t("Partir d'un modèle") : t("Bibliothèque de modèles")}</strong>
      {message && <p className="err" role="alert">{message}</p>}
      {list.isPending && <p>{t("Chargement…")}</p>}
      {list.error && <p className="err">{why(list.error)}</p>}
      {list.isSuccess && rows.length === 0 && (
        <p className="note">{t("Aucun modèle pour l'instant. Ouvrez une intervention réussie et enregistrez-la comme modèle, ou importez un fichier de modèle ci-dessous.")}</p>
      )}
      <ul className="tpl-list">
        {rows.map((tpl) => (
          <li key={tpl.id} className="tpl">
            <div className="row between">
              <div>
                <b>{tpl.name}</b>
                {tpl.kind_label && <span className="kindtag"> · {tpl.kind_label}</span>}
                {tpl.description && <div className="note">{tpl.description}</div>}
                <div className="note small">{contents(tpl)}</div>
                {!compact && (
                  <div className="note small">
                    {t("Créé par {who} le {date}", { who: tpl.created_by ?? "?", date: tpl.created_at ? fmtDate(tpl.created_at) : "?" })}
                    {tpl.source_code ? t(", depuis {code}", { code: tpl.source_code }) : ""}
                  </div>
                )}
              </div>
              <div className="row">
                <button className="btn sm" onClick={() => setUsing(using === tpl.id ? null : tpl.id)} aria-expanded={using === tpl.id}>
                  {t("Créer une intervention")}
                </button>
                {!compact && (
                  <button className="btn ghost sm" disabled={exporter.isPending} onClick={() => exporter.mutate(tpl.id)}
                    title={t("Télécharger le modèle pour le donner à une autre équipe ou une autre installation")}>
                    {t("Exporter")}
                  </button>
                )}
                {!compact && tpl.can_manage && (
                  <>
                    <button className="btn ghost sm" onClick={() => askRename(tpl)}>{t("Renommer")}</button>
                    <button className="btn ghost sm" onClick={() => askDescription(tpl)}>{t("Description")}</button>
                    <button className="btn danger sm" disabled={drop.isPending} onClick={() => askDelete(tpl)}>{t("Supprimer")}</button>
                  </>
                )}
              </div>
            </div>
            {using === tpl.id && <UseTemplate tpl={tpl} onCreated={(id) => { setUsing(null); onCreated(id); }} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

function UseTemplate({ tpl, onCreated }: { tpl: Template; onCreated: (id: string) => void }) {
  const qc = useQueryClient();
  const use = useMutation({
    mutationFn: (body: { code: string; title: string; window_start: string | null }) => api.useTemplate(tpl.id, body),
    onSuccess: async (r) => { await qc.invalidateQueries({ queryKey: ["projects"] }); if (r.id) onCreated(r.id); },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const start = String(f.get("start") ?? "");
    use.mutate({
      code: String(f.get("code")).trim(),
      title: String(f.get("title")).trim(),
      window_start: start ? new Date(start).toISOString() : null,
    });
  }
  return (
    <form className="addform tpl-use" onSubmit={submit}>
      <label>{t("Code")}<input name="code" required pattern="[A-Za-z0-9_\-]+" minLength={2} maxLength={32} placeholder="NTE-REIP" /></label>
      <label>{t("Intitulé")}<input name="title" required minLength={2} maxLength={200} defaultValue={tpl.name} /></label>
      <label>{t("Début de l'intervention (facultatif)")}<input name="start" type="datetime-local" /></label>
      {tpl.has_schedule && <p className="note">{t("Avec une date de début, les échéances du modèle sont recalées sur cette date.")}</p>}
      {use.error && <p className="err" role="alert">{why(use.error)}</p>}
      <div className="row"><button className="btn" disabled={use.isPending}>{t("Créer")}</button></div>
      <p className="note">{t("Vous en serez le chef de projet.")}</p>
    </form>
  );
}

function ImportTemplate() {
  const qc = useQueryClient();
  const [file, setFile] = useState<{ name: string; text: string } | null>(null);
  const [name, setName] = useState("");
  const [local, setLocal] = useState("");
  const check = useMutation({ mutationFn: (text: string) => api.importTemplate(text, true) });
  const run = useMutation({
    mutationFn: () => api.importTemplate(file!.text, false, name.trim() || undefined),
    onSuccess: () => { reset(); qc.invalidateQueries({ queryKey: ["templates"] }); setLocal(""); },
  });
  function reset() { setFile(null); setName(""); check.reset(); }
  async function pick(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = "";
    reset();
    run.reset();
    setLocal("");
    if (!f) return;
    if (f.size > MAX) { setLocal(t("Fichier trop volumineux (20 Mo au maximum).")); return; }
    const text = await f.text();
    setFile({ name: f.name, text });
    check.mutate(text, { onSuccess: (r) => setName(r.name) });
  }
  const s: TemplateCheck | undefined = check.data;
  return (
    <section className="card addform narrow" aria-label={t("Importer un modèle")}>
      <strong>{t("Importer un modèle")}</strong>
      <p className="note">{t("Un fichier de modèle exporté par une autre équipe, ou un export d'intervention : il est ajouté à la bibliothèque, remis à zéro.")}</p>
      <label>{t("Fichier (.json)")}<input type="file" accept=".json,application/json" onChange={pick} /></label>
      {local && <p className="err" role="alert">{local}</p>}
      {check.isPending && <p className="note">{t("Vérification du fichier…")}</p>}
      {check.error && <p className="err" role="alert">{t("Ce fichier ne peut pas être importé :")} {why(check.error)}</p>}
      {file && s && (
        <div className="stackv">
          <p><strong>{file.name}</strong> : {contents(s)}</p>
          <label>{t("Nom du modèle")}<input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={160} /></label>
          {s.name_taken && name.trim() === s.name && <p className="note">{t("Un modèle porte déjà ce nom : choisissez-en un autre.")}</p>}
          {run.error && <p className="err" role="alert">{why(run.error)}</p>}
          <div className="row">
            <button className="btn" disabled={run.isPending || name.trim().length < 2} onClick={() => run.mutate()}>{t("Importer")}</button>
            <button className="btn ghost" onClick={reset}>{t("Annuler")}</button>
          </div>
        </div>
      )}
      {run.isSuccess && <p className="ok" role="status">{t("Modèle ajouté à la bibliothèque.")}</p>}
    </section>
  );
}
