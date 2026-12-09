// Commentaires d'une tâche : fil, mentions @ avec suggestions, pièces jointes.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, useMemo, useRef, useState } from "react";
import { api, ApiError, type CommentThread, type TaskComment } from "../api";
import { fileProblem, fileSize, insertMention, type Mentionable, mentionQuery, mentionsIn, splitMentions, suggest } from "../collab";
import { fmtDateTime, lang, t } from "../i18n";
import { Icon } from "./Icon";
import { initials } from "./ModeSwitch";

const why = (e: unknown) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : e instanceof Error ? e.message : String(e));

/** Zone de saisie avec suggestions quand on tape @. */
function Composer({ people, initial = "", busy, accept, maxBytes, maxFiles, withFiles, submitLabel, onSubmit, onCancel }: {
  people: Mentionable[]; initial?: string; busy: boolean; accept: string[]; maxBytes: number; maxFiles: number;
  withFiles: boolean; submitLabel: string;
  onSubmit: (body: string, mentions: string[], files: File[]) => Promise<boolean>; onCancel?: () => void;
}) {
  const [text, setText] = useState(initial);
  const [files, setFiles] = useState<File[]>([]);
  const [query, setQuery] = useState<{ start: number; query: string } | null>(null);
  const [active, setActive] = useState(0);
  const [fileMsg, setFileMsg] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const options = query ? suggest(people, query.query) : [];

  function track(value: string, caret: number) {
    setText(value);
    setQuery(mentionQuery(value, caret));
    setActive(0);
  }
  function choose(p: Mentionable) {
    const el = area.current;
    if (!el || !query) return;
    const r = insertMention(text, el.selectionStart, query.start, p);
    setText(r.text);
    setQuery(null);
    requestAnimationFrame(() => { el.focus(); el.setSelectionRange(r.caret, r.caret); });
  }
  function keys(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (options.length && query) {
      if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => (a + 1) % options.length); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => (a - 1 + options.length) % options.length); return; }
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); choose(options[active]); return; }
      if (e.key === "Escape") { e.preventDefault(); setQuery(null); return; }
    }
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void send(); }
    if (e.key === "Escape" && onCancel) onCancel();
  }
  function addFiles(list: FileList | null) {
    if (!list) return;
    const msgs: string[] = [];
    const next = [...files];
    for (const f of Array.from(list)) {
      const p = fileProblem(f, accept, maxBytes);
      if (p === "type") msgs.push(t("« {name} » : type de fichier refusé", { name: f.name }));
      else if (p === "size") msgs.push(t("« {name} » : plus de {max}", { name: f.name, max: fileSize(maxBytes, lang()) }));
      else if (p === "empty") msgs.push(t("« {name} » : fichier vide", { name: f.name }));
      else if (next.length >= maxFiles) msgs.push(t("{n} fichiers au maximum par commentaire", { n: maxFiles }));
      else next.push(f);
    }
    setFiles(next);
    setFileMsg(msgs.join(" · "));
    if (picker.current) picker.current.value = "";
  }
  async function send() {
    const body = text.trim();
    if (!body && !files.length) return;
    if (await onSubmit(body, mentionsIn(body, people), files)) {
      setText("");
      setFiles([]);
      setFileMsg("");
    }
  }

  return (
    <div className="composer">
      <div className="mentionwrap">
        <textarea ref={area} rows={3} maxLength={5000} value={text} disabled={busy}
          aria-label={t("Votre commentaire")} placeholder={t("Écrire un commentaire… @ pour citer quelqu'un")}
          onChange={(e) => track(e.target.value, e.target.selectionStart)}
          onKeyUp={(e) => { if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) setQuery(mentionQuery(text, e.currentTarget.selectionStart)); }}
          onClick={(e) => setQuery(mentionQuery(text, e.currentTarget.selectionStart))}
          onBlur={() => window.setTimeout(() => setQuery(null), 150)}
          onKeyDown={keys} />
        {query && options.length > 0 && (
          <ul className="mentionlist" role="listbox" aria-label={t("Personnes à citer")}>
            {options.map((p, i) => (
              <li key={p.id} role="option" aria-selected={i === active}>
                <button type="button" onMouseDown={(e) => { e.preventDefault(); choose(p); }}>
                  <span className="avatar sm" aria-hidden="true">{initials(p.name)}</span> {p.name}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {files.length > 0 && (
        <ul className="filechips">
          {files.map((f, i) => (
            <li key={`${f.name}-${i}`}>
              <Icon name="clip" size={13} /> {f.name} <span className="note small">{fileSize(f.size, lang())}</span>
              <button type="button" className="linkish" aria-label={t("Retirer {name}", { name: f.name })}
                onClick={() => setFiles(files.filter((_, j) => j !== i))}>×</button>
            </li>
          ))}
        </ul>
      )}
      {fileMsg && <p className="err small" role="alert">{fileMsg}</p>}
      <div className="row between">
        {withFiles ? (
          <label className="btn ghost sm filebtn" title={t("Captures, PDF, configurations, documents Office ou LibreOffice. {max} au plus par fichier.", { max: fileSize(maxBytes, lang()) })}>
            <Icon name="clip" size={14} /> {t("Joindre")}
            <input ref={picker} type="file" multiple accept={accept.join(",")} onChange={(e) => addFiles(e.target.files)} />
          </label>
        ) : <span />}
        <span className="row">
          {onCancel && <button type="button" className="btn ghost sm" onClick={onCancel}>{t("Annuler")}</button>}
          <button type="button" className="btn sm" disabled={busy || (!text.trim() && !files.length)} onClick={() => void send()}
            title={t("Ctrl+Entrée")}>
            <Icon name="send" size={14} /> {submitLabel}
          </button>
        </span>
      </div>
    </div>
  );
}

function Body({ c }: { c: TaskComment }) {
  const parts = splitMentions(c.body, c.mentions.map((m) => m.name));
  return <p className="cbody">{parts.map((p, i) => (p.mention ? <mark key={i} className="mention">{p.text}</mark> : <span key={i}>{p.text}</span>))}</p>;
}

/** Fil de commentaires d'une tâche, dans le panneau de la carte. */
export function Comments({ projectId, nodeId }: { projectId: string; nodeId: string }) {
  const qc = useQueryClient();
  const key = ["comments", projectId, nodeId];
  const q = useQuery({ queryKey: key, queryFn: () => api.comments(projectId, nodeId) });
  const [editing, setEditing] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const people = useMemo(() => q.data?.people ?? [], [q.data]);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: key });
    void qc.invalidateQueries({ queryKey: ["comment-counts", projectId] });
  };
  const remove = useMutation({ mutationFn: (id: string) => api.deleteComment(projectId, id), onSuccess: refresh, onError: (e) => setMsg(why(e)) });
  const removeFile = useMutation({ mutationFn: (id: string) => api.deleteCommentFile(projectId, id), onSuccess: refresh, onError: (e) => setMsg(why(e)) });

  if (q.isPending) return null;
  if (q.error) return <p className="err small">{why(q.error)}</p>;
  const d: CommentThread = q.data;

  async function create(body: string, mentions: string[], files: File[]): Promise<boolean> {
    setBusy(true);
    setMsg("");
    try {
      const c = await api.addComment(projectId, nodeId, body, mentions);
      const refused: string[] = [];
      for (const f of files) {
        try { await api.addCommentFile(projectId, c.id, f); } catch (e) { refused.push(`${f.name} : ${why(e)}`); }
      }
      if (refused.length) setMsg(refused.join(" · "));
      refresh();
      return true;
    } catch (e) {
      setMsg(why(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function save(id: string, body: string, mentions: string[]): Promise<boolean> {
    setBusy(true);
    try {
      await api.editComment(projectId, id, body, mentions);
      setEditing(null);
      refresh();
      return true;
    } catch (e) {
      setMsg(why(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="comments" aria-label={t("Commentaires")}>
      <header>
        <strong><Icon name="comment" size={15} /> {t("Commentaires")}</strong>
        {d.items.length > 0 && <span className="note small">{d.items.length}</span>}
      </header>
      {d.items.length === 0 && <p className="note">{t("Aucun commentaire. Posez une question, partagez une capture ou une configuration, citez quelqu'un avec @.")}</p>}
      <ol className="cthread">
        {d.items.map((c) => (
          <li key={c.id} className="citem">
            <span className="avatar sm" aria-hidden="true">{initials(c.author?.name ?? "?")}</span>
            <div className="grow">
              <div className="chead">
                <span className="cwho">
                  <strong>{c.author?.name ?? t("Compte supprimé")}</strong>
                  <span className="note small">
                    {fmtDateTime(c.created_at, { dateStyle: "short", timeStyle: "short" })}
                    {c.edited_at && <> · {t("modifié")}</>}
                  </span>
                </span>
                <span className="cacts">
                  {c.can_edit && editing !== c.id && (
                    <button className="iconbtn" aria-label={t("Modifier le commentaire")} title={t("Modifier")} onClick={() => setEditing(c.id)}>
                      <Icon name="edit" size={14} />
                    </button>
                  )}
                  {c.can_delete && (
                    <button className="iconbtn" aria-label={t("Supprimer le commentaire")} title={t("Supprimer")}
                      onClick={() => { if (window.confirm(t("Supprimer ce commentaire et ses fichiers ?"))) remove.mutate(c.id); }}>
                      <Icon name="trash" size={14} />
                    </button>
                  )}
                </span>
              </div>
              {editing === c.id ? (
                <Composer people={people} initial={c.body} busy={busy} accept={d.accept} maxBytes={d.max_bytes} maxFiles={d.max_files}
                  withFiles={false} submitLabel={t("Enregistrer")}
                  onSubmit={(body, mentions) => save(c.id, body, mentions)} onCancel={() => setEditing(null)} />
              ) : c.body ? <Body c={c} /> : null}
              {c.attachments.length > 0 && (
                <ul className="cfiles">
                  {c.attachments.map((a) => (
                    <li key={a.id} className={a.inline ? "img" : undefined}>
                      <a href={api.commentFileUrl(projectId, a.id)} download={a.filename} title={t("Télécharger {name}", { name: a.filename })}>
                        {a.inline
                          ? <img src={api.commentFileUrl(projectId, a.id, true)} alt={a.filename} loading="lazy" />
                          : <><Icon name="clip" size={13} /> <span>{a.filename}</span></>}
                      </a>
                      <span className="note small">{fileSize(a.size, lang())}</span>
                      {c.can_delete && (
                        <button className="linkish small" aria-label={t("Retirer {name}", { name: a.filename })}
                          onClick={() => { if (window.confirm(t("Retirer « {name} » ?", { name: a.filename }))) removeFile.mutate(a.id); }}>
                          {t("Retirer")}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </li>
        ))}
      </ol>
      {msg && <p className="err small" role="alert">{msg} <button className="link" onClick={() => setMsg("")}>{t("OK")}</button></p>}
      {d.can_comment ? (
        <Composer people={people} busy={busy} accept={d.accept} maxBytes={d.max_bytes} maxFiles={d.max_files}
          withFiles submitLabel={t("Publier")} onSubmit={create} />
      ) : (
        <p className="note small">{t("Vous pouvez lire les commentaires ; il faut le rôle technicien pour en écrire.")}</p>
      )}
    </section>
  );
}
