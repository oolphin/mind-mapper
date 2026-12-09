// Onglet Livrables : les documents de l'intervention (DAT, DEX, procédure de retour arrière,
// fiche de changement…) créés depuis un modèle, remplis avec la carte, les check-lists et le plan
// d'adressage, retouchés à la main, puis livrés en PDF ou en Word. En dessous, les modèles :
// tout le monde les consulte, l'administrateur les écrit.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import {
  api, ApiError, type DocField, type DocKind, type DocPreview, type DocStatus, type DocTemplate, EXPORT_THEMES, type ProjectDoc,
} from "../api";
import { DOC_STATUS_LABEL, insertField, nextVersion } from "../changes";
import { DocBlocks } from "../components/DocBlocks";
import { chosenThemeKey } from "../components/ExportMenu";
import { Icon } from "../components/Icon";
import { fmtDateTime, type Lang, lang as uiLang, t } from "../i18n";

const KINDS: { id: DocKind; label: string }[] = [
  { id: "dat", label: "Dossier d'architecture technique (DAT)" },
  { id: "dex", label: "Dossier d'exploitation (DEX)" },
  { id: "retour_arriere", label: "Procédure de retour arrière" },
  { id: "rfc", label: "Fiche de demande de changement" },
  { id: "autre", label: "Autre document" },
];
const STATUSES: DocStatus[] = ["brouillon", "relecture", "valide", "livre"];
const SHORT = { dateStyle: "short", timeStyle: "short" } as const;
const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;

const why = (e: Error) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : e.message);

/** Aperçu rafraîchi un court instant après la dernière frappe. */
function usePreview(projectId: string, body: string, opts: { changeId?: string | null; docId?: string | null; lang?: Lang }) {
  const [state, setState] = useState<{ data: DocPreview | null; error: string; busy: boolean }>({ data: null, error: "", busy: false });
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, busy: true }));
    const id = setTimeout(() => {
      api.previewText({ body, project_id: projectId, change_id: opts.changeId ?? null, doc_id: opts.docId ?? null, lang: opts.lang, tz: TZ })
        .then((data) => { if (live) setState({ data, error: "", busy: false }); })
        .catch((e: Error) => { if (live) setState((s) => ({ ...s, error: why(e), busy: false })); });
    }, 500);
    return () => { live = false; clearTimeout(id); };
  }, [projectId, body, opts.changeId, opts.docId, opts.lang]);
  return state;
}

/** Texte du modèle ou du livrable, avec l'aide aux champs et l'aperçu côte à côte. */
function BodyEditor({ value, onChange, readOnly, fields, preview }: {
  value: string; onChange: (v: string) => void; readOnly?: boolean; fields: DocField[];
  preview: { data: DocPreview | null; error: string; busy: boolean };
}) {
  const area = useRef<HTMLTextAreaElement>(null);
  const [pick, setPick] = useState("");
  function insert(key: string) {
    const f = fields.find((x) => x.key === key);
    if (!f || readOnly) return;
    const pos = area.current?.selectionStart ?? value.length;
    const out = insertField(value, pos, key, f.kind === "bloc");
    onChange(out.body);
    requestAnimationFrame(() => { area.current?.focus(); area.current?.setSelectionRange(out.cursor, out.cursor); });
    setPick("");
  }
  const groups: [string, DocField[]][] = [
    [t("Valeurs"), fields.filter((f) => f.kind === "valeur")],
    [t("Textes de la demande de changement"), fields.filter((f) => f.kind === "texte")],
    [t("Tableaux et blocs"), fields.filter((f) => f.kind === "bloc")],
  ];
  return (
    <div className="docedit">
      <div className="stackv">
        {!readOnly && (
          <div className="row">
            <select aria-label={t("Insérer un champ")} value={pick} onChange={(e) => insert(e.target.value)}>
              <option value="">{t("Insérer un champ rempli par l'intervention…")}</option>
              {groups.map(([label, list]) => (
                <optgroup key={label} label={label}>
                  {list.map((f) => <option key={f.key} value={f.key}>{f.label} · {`{{${f.key}}}`}</option>)}
                </optgroup>
              ))}
            </select>
          </div>
        )}
        <textarea ref={area} className="doctext" value={value} readOnly={readOnly} spellCheck
          aria-label={t("Texte du document")} onChange={(e) => onChange(e.target.value)} />
        <p className="note small">
          {t("Markdown simple : # titre, ## sous-titre, - liste, 1. liste numérotée, > encadré, | tableau |, **gras**, *italique*. Un tableau ou la carte se place seul sur sa ligne.")}
        </p>
      </div>
      <div className="docprev" aria-live="polite">
        <div className="row between">
          <strong>{t("Aperçu avec les données de l'intervention")}</strong>
          {preview.busy && <span className="note small">{t("Mise à jour…")}</span>}
        </div>
        {preview.error && <p className="err">{preview.error}</p>}
        {preview.data && <DocBlocks blocks={preview.data.blocks} unknown={preview.data.unknown} />}
      </div>
    </div>
  );
}

function ThemePick({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  if (!EXPORT_THEMES.items.length) return null;
  return (
    <label className="inline">{t("Présentation")}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {EXPORT_THEMES.items.map((th) => <option key={th.key} value={th.key}>{th.name}</option>)}
      </select>
    </label>
  );
}

/** Un livrable ouvert : texte, aperçu, statut, téléchargements, livraison et versions livrées. */
function DocEditor({ projectId, doc, canEdit, fields, onClose }: {
  projectId: string; doc: ProjectDoc; canEdit: boolean; fields: DocField[]; onClose: () => void;
}) {
  const qc = useQueryClient();
  const [body, setBody] = useState(doc.body);
  const [title, setTitle] = useState(doc.title);
  const [message, setMessage] = useState("");
  const [theme, setTheme] = useState<string>(() => chosenThemeKey() ?? EXPORT_THEMES.default ?? "classique");
  const [deliver, setDeliver] = useState(false);
  useEffect(() => { setBody(doc.body); setTitle(doc.title); }, [doc.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = body !== doc.body || title !== doc.title;
  const preview = usePreview(projectId, body, { changeId: doc.change_id, docId: doc.id, lang: doc.lang });
  const refresh = () => qc.invalidateQueries({ queryKey: ["docs", projectId] });
  const save = useMutation({
    mutationFn: (extra: Partial<Pick<ProjectDoc, "status" | "doc_version" | "lang">> = {}) =>
      api.patchDoc(projectId, doc.id, doc.version, { ...(dirty ? { body, title: title.trim() || doc.title } : {}), ...extra }),
    onSuccess: () => { setMessage(t("Enregistré.")); void refresh(); },
    onError: (e: Error) => setMessage(why(e)),
  });
  const download = useMutation({
    mutationFn: (a: { format: "pdf" | "docx"; revision?: number }) => api.downloadDoc(projectId, doc.id, a.format, { revision: a.revision, theme }),
    onError: (e: Error) => setMessage(why(e)),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteDoc(projectId, doc.id),
    onSuccess: () => { void refresh(); onClose(); },
    onError: (e: Error) => setMessage(why(e)),
  });
  const ship = useMutation({
    mutationFn: (b: { doc_version: string; note: string | null }) => api.deliverDoc(projectId, doc.id, b),
    onSuccess: () => { setDeliver(false); setMessage(t("Version livrée et figée.")); void refresh(); },
    onError: (e: Error) => setMessage(why(e)),
  });
  function submitDeliver(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    ship.mutate({ doc_version: String(f.get("v") || "").trim() || doc.doc_version, note: String(f.get("note") || "").trim() || null });
  }
  const unknown = preview.data?.unknown.length ?? 0;
  return (
    <div className="card stackv">
      <div className="row between wrap">
        <div className="grow">
          <p className="kicker">{doc.kind_label}{doc.change_ref && <> · {doc.change_ref}</>}</p>
          {canEdit
            ? <input className="titlein" aria-label={t("Titre du livrable")} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
            : <h2>{doc.title}</h2>}
          <p className="note small">
            {t("Version {v}", { v: doc.doc_version })}
            {doc.updated_at && <> · {t("modifié le {date}", { date: fmtDateTime(doc.updated_at, SHORT) })}{doc.updated_by && <> {t("par {who}", { who: doc.updated_by })}</>}</>}
          </p>
        </div>
        <div className="row wrap">
          {canEdit && (
            <select aria-label={t("Statut du livrable")} value={doc.status} disabled={save.isPending}
              onChange={(e) => save.mutate({ status: e.target.value as DocStatus })}>
              {STATUSES.map((s) => <option key={s} value={s}>{t(DOC_STATUS_LABEL[s])}</option>)}
            </select>
          )}
          {canEdit && <button className="btn sm" disabled={!dirty || save.isPending} onClick={() => save.mutate({})}>{t("Enregistrer")}</button>}
          <button className="btn ghost sm iconly" aria-label={t("Fermer")} title={t("Fermer")} onClick={onClose}>×</button>
        </div>
      </div>
      {message && <p className="note" role="status">{message}</p>}
      <BodyEditor value={body} onChange={setBody} readOnly={!canEdit} fields={fields} preview={preview} />
      <div className="row wrap docactions">
        <ThemePick value={theme} onChange={setTheme} />
        <button className="btn sm" disabled={download.isPending || dirty} title={dirty ? t("Enregistrez d'abord vos modifications") : undefined}
          onClick={() => download.mutate({ format: "pdf" })}><Icon name="pdf" /> {t("PDF")}</button>
        <button className="btn sm" disabled={download.isPending || dirty} title={dirty ? t("Enregistrez d'abord vos modifications") : undefined}
          onClick={() => download.mutate({ format: "docx" })}><Icon name="download" /> {t("Word")}</button>
        {canEdit && (
          <button className="btn ghost sm" disabled={dirty || unknown > 0}
            title={unknown ? t("Corrigez d'abord les champs inconnus") : t("Fige le document tel qu'il est rendu maintenant")}
            onClick={() => setDeliver((v) => !v)}>{t("Livrer une version")}</button>
        )}
        <span className="grow" />
        {canEdit && (
          <button className="btn ghost sm danger-ghost" disabled={remove.isPending}
            onClick={() => { if (window.confirm(t("Supprimer le livrable « {title} » et ses versions livrées ?", { title: doc.title }))) remove.mutate(); }}>
            {t("Supprimer")}
          </button>
        )}
      </div>
      {deliver && (
        <form className="subform row wrap" onSubmit={submitDeliver}>
          <label>{t("Numéro de version")}
            <input name="v" defaultValue={nextVersion(doc.doc_version, false)} maxLength={16} pattern="[0-9A-Za-z._\-]+" required />
          </label>
          <label className="grow">{t("Note de livraison (facultative)")}
            <input name="note" maxLength={2000} placeholder={t("Remis au client pour relecture…")} />
          </label>
          <button className="btn sm" disabled={ship.isPending}>{t("Livrer")}</button>
        </form>
      )}
      {doc.revisions.length > 0 && (
        <div className="stackv">
          <strong>{t("Versions livrées")}</strong>
          <table className="compact">
            <thead><tr><th>{t("Version")}</th><th>{t("Livrée le")}</th><th>{t("Par")}</th><th>{t("Note")}</th><th /></tr></thead>
            <tbody>
              {[...doc.revisions].reverse().map((r) => (
                <tr key={r.id}>
                  <td>{r.doc_version}</td>
                  <td>{fmtDateTime(r.created_at, SHORT)}</td>
                  <td>{r.created_by ?? "—"}</td>
                  <td>{r.note ?? ""}</td>
                  <td className="row">
                    <button className="btn ghost sm" onClick={() => download.mutate({ format: "pdf", revision: r.number })}>PDF</button>
                    <button className="btn ghost sm" onClick={() => download.mutate({ format: "docx", revision: r.number })}>Word</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** Création d'un livrable : un modèle, et la demande de changement pour une fiche RFC. */
function NewDoc({ projectId, templates, onCreated }: { projectId: string; templates: DocTemplate[]; onCreated: (d: ProjectDoc) => void }) {
  const qc = useQueryClient();
  const changes = useQuery({ queryKey: ["changes", projectId], queryFn: () => api.changes(projectId) });
  const mine = uiLang();
  const sorted = useMemo(() => [...templates].sort((a, b) => Number(a.lang !== mine) - Number(b.lang !== mine)), [templates, mine]);
  const [tpl, setTpl] = useState(sorted[0]?.id ?? "");
  const [message, setMessage] = useState("");
  const chosen = templates.find((x) => x.id === tpl);
  const create = useMutation({
    mutationFn: (b: { title: string; change_id: string | null }) =>
      api.createDoc(projectId, { template_id: tpl, title: b.title || null, change_id: b.change_id }),
    onSuccess: (d) => { setMessage(""); void qc.invalidateQueries({ queryKey: ["docs", projectId] }); onCreated(d); },
    onError: (e: Error) => setMessage(why(e)),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    create.mutate({ title: String(f.get("title") || "").trim(), change_id: String(f.get("change") || "") || null });
  }
  return (
    <form className="card stackv" onSubmit={submit}>
      <strong>{t("Nouveau livrable")}</strong>
      <div className="row wrap">
        <label className="grow">{t("Modèle")}
          <select value={tpl} onChange={(e) => setTpl(e.target.value)} required>
            {sorted.map((x) => <option key={x.id} value={x.id}>{x.name} ({x.lang.toUpperCase()})</option>)}
          </select>
        </label>
        <label className="grow">{t("Titre (facultatif)")}
          <input name="title" maxLength={200} placeholder={chosen?.name ?? ""} />
        </label>
        <label>{t("Demande de changement")}
          <select name="change" defaultValue="">
            <option value="">{chosen?.kind === "rfc" ? t("Choisir…") : t("Aucune")}</option>
            {(changes.data?.items ?? []).map((c) => <option key={c.id} value={c.id}>{c.ref} · {c.title}</option>)}
          </select>
        </label>
      </div>
      {chosen?.description && <p className="note small">{chosen.description}</p>}
      <div className="row">
        <button className="btn sm" disabled={!tpl || create.isPending}><Icon name="plus" /> {t("Créer le livrable")}</button>
        {message && <span className="err">{message}</span>}
      </div>
    </form>
  );
}

/** Modèles : liste, et édition pour l'administrateur (aperçu sur l'intervention ouverte). */
function TemplatesPanel({ projectId, templates, fields, isAdmin }: {
  projectId: string; templates: DocTemplate[]; fields: DocField[]; isAdmin: boolean;
}) {
  const qc = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["doc-templates"] });
  const create = useMutation({
    mutationFn: () => api.createDocTemplate({
      kind: "autre", name: t("Nouveau modèle"), lang: uiLang(), description: null,
      body: t("# Objet\n\nCe document concerne {{projet.titre}} ({{projet.code}}).\n\n# Réseaux\n\n{{tableau:adressage}}\n"),
    }),
    onSuccess: (x) => { void refresh(); setOpen(x.id); },
    onError: (e: Error) => setMessage(why(e)),
  });
  const current = templates.find((x) => x.id === open) ?? null;
  return (
    <section className="card stackv">
      <div className="row between wrap">
        <div>
          <h2>{t("Modèles de livrables")}</h2>
          <p className="note">{isAdmin
            ? t("Les modèles d'origine se modifient et se rétablissent. Les champs {{…}} sont remplis à partir de l'intervention.")
            : t("Seul l'administrateur modifie les modèles. Ouvrez-en un pour voir son texte.")}</p>
        </div>
        {isAdmin && <button className="btn sm" disabled={create.isPending} onClick={() => create.mutate()}><Icon name="plus" /> {t("Nouveau modèle")}</button>}
      </div>
      {message && <p className="err">{message}</p>}
      <ul className="doclist">
        {templates.map((x) => (
          <li key={x.id}>
            <button className={`doctile${open === x.id ? " on" : ""}`} onClick={() => setOpen(open === x.id ? null : x.id)} aria-expanded={open === x.id}>
              <span className="kicker">{x.kind_label} · {x.lang.toUpperCase()}</span>
              <strong>{x.name}</strong>
              {x.modified && <span className="badge">{t("modifié")}</span>}
              {!x.builtin && <span className="badge">{t("ajouté")}</span>}
            </button>
          </li>
        ))}
      </ul>
      {current && (
        <TemplateEditor key={current.id} projectId={projectId} tpl={current} fields={fields} isAdmin={isAdmin}
          onDone={() => { void refresh(); }} onClose={() => setOpen(null)} />
      )}
    </section>
  );
}

function TemplateEditor({ projectId, tpl, fields, isAdmin, onDone, onClose }: {
  projectId: string; tpl: DocTemplate; fields: DocField[]; isAdmin: boolean; onDone: () => void; onClose: () => void;
}) {
  const [draft, setDraft] = useState({ name: tpl.name, description: tpl.description ?? "", body: tpl.body, kind: tpl.kind, lang: tpl.lang });
  const [message, setMessage] = useState("");
  useEffect(() => setDraft({ name: tpl.name, description: tpl.description ?? "", body: tpl.body, kind: tpl.kind, lang: tpl.lang }), [tpl.version]); // eslint-disable-line react-hooks/exhaustive-deps
  const preview = usePreview(projectId, draft.body, { lang: draft.lang });
  const dirty = draft.name !== tpl.name || draft.description !== (tpl.description ?? "") || draft.body !== tpl.body
    || draft.kind !== tpl.kind || draft.lang !== tpl.lang;
  const save = useMutation({
    mutationFn: () => api.patchDocTemplate(tpl.id, tpl.version, {
      name: draft.name.trim(), description: draft.description.trim() || null, body: draft.body,
      ...(tpl.builtin ? {} : { kind: draft.kind, lang: draft.lang }),
    }),
    onSuccess: () => { setMessage(t("Modèle enregistré.")); onDone(); },
    onError: (e: Error) => setMessage(why(e)),
  });
  const reset = useMutation({
    mutationFn: () => api.resetDocTemplate(tpl.id),
    onSuccess: () => { setMessage(t("Texte d'origine rétabli.")); onDone(); },
    onError: (e: Error) => setMessage(why(e)),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteDocTemplate(tpl.id),
    onSuccess: () => { onDone(); onClose(); },
    onError: (e: Error) => setMessage(why(e)),
  });
  return (
    <div className="subform stackv">
      <div className="row wrap">
        <label className="grow">{t("Nom")}
          <input value={draft.name} readOnly={!isAdmin} maxLength={120} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
        </label>
        <label>{t("Type")}
          <select value={draft.kind} disabled={!isAdmin || !!tpl.builtin} onChange={(e) => setDraft({ ...draft, kind: e.target.value as DocKind })}>
            {KINDS.map((k) => <option key={k.id} value={k.id}>{t(k.label)}</option>)}
          </select>
        </label>
        <label>{t("Langue du document")}
          <select value={draft.lang} disabled={!isAdmin || !!tpl.builtin} onChange={(e) => setDraft({ ...draft, lang: e.target.value as Lang })}>
            <option value="fr">Français</option>
            <option value="en">English</option>
          </select>
        </label>
      </div>
      <label>{t("Description")}
        <input value={draft.description} readOnly={!isAdmin} maxLength={300} onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
      </label>
      <BodyEditor value={draft.body} onChange={(body) => setDraft({ ...draft, body })} readOnly={!isAdmin} fields={fields} preview={preview} />
      {message && <p className="note" role="status">{message}</p>}
      <div className="row wrap">
        {isAdmin && <button className="btn sm" disabled={!dirty || !draft.name.trim() || save.isPending} onClick={() => save.mutate()}>{t("Enregistrer le modèle")}</button>}
        {isAdmin && tpl.builtin && tpl.modified && (
          <button className="btn ghost sm" disabled={reset.isPending}
            onClick={() => { if (window.confirm(t("Remettre le texte d'origine de ce modèle ? Vos modifications seront perdues."))) reset.mutate(); }}>
            {t("Rétablir le texte d'origine")}
          </button>
        )}
        {isAdmin && !tpl.builtin && (
          <button className="btn ghost sm danger-ghost" disabled={remove.isPending}
            onClick={() => { if (window.confirm(t("Supprimer le modèle « {name} » ? Les livrables déjà créés restent.", { name: tpl.name }))) remove.mutate(); }}>
            {t("Supprimer le modèle")}
          </button>
        )}
        <button className="btn ghost sm" onClick={onClose}>{t("Fermer")}</button>
      </div>
    </div>
  );
}

export function Deliverables({ projectId, isAdmin }: { projectId: string; isAdmin: boolean }) {
  const docs = useQuery({ queryKey: ["docs", projectId], queryFn: () => api.docs(projectId) });
  const templates = useQuery({ queryKey: ["doc-templates"], queryFn: api.docTemplates, staleTime: 30_000 });
  const fields = useQuery({ queryKey: ["doc-fields", uiLang()], queryFn: api.docFields, staleTime: 300_000 });
  const [open, setOpen] = useState<string | null>(null);
  if (docs.isPending || templates.isPending) return <p>{t("Chargement…")}</p>;
  if (docs.error) return <p className="err">{why(docs.error)}</p>;
  if (templates.error) return <p className="err">{why(templates.error)}</p>;
  const list = docs.data.items;
  const current = list.find((d) => d.id === open) ?? null;
  return (
    <section className="stackv wide">
      <div className="card stackv">
        <div>
          <h2>{t("Livrables de l'intervention")}</h2>
          <p className="note">
            {t("DAT, dossier d'exploitation, procédure de retour arrière, fiche de changement : chaque document part d'un modèle et se remplit avec la carte, les check-lists et le plan d'adressage. Vous retouchez le texte, puis vous le livrez en PDF ou en Word.")}
          </p>
        </div>
        {list.length === 0 && <p className="note">{t("Aucun livrable pour l'instant.")}</p>}
        {list.length > 0 && (
          <ul className="doclist">
            {list.map((d) => (
              <li key={d.id}>
                <button className={`doctile${open === d.id ? " on" : ""}`} onClick={() => setOpen(open === d.id ? null : d.id)} aria-expanded={open === d.id}>
                  <span className="kicker">{d.kind_label}{d.change_ref && <> · {d.change_ref}</>}</span>
                  <strong>{d.title}</strong>
                  <span className={`docstatus st-${d.status}`}>{t(DOC_STATUS_LABEL[d.status])} · v{d.doc_version}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {current && (
        <DocEditor key={current.id} projectId={projectId} doc={current} canEdit={docs.data.can_edit} fields={fields.data ?? []}
          onClose={() => setOpen(null)} />
      )}
      {docs.data.can_edit && <NewDoc projectId={projectId} templates={templates.data} onCreated={(d) => setOpen(d.id)} />}
      <TemplatesPanel projectId={projectId} templates={templates.data} fields={fields.data ?? []} isAdmin={isAdmin} />
    </section>
  );
}
