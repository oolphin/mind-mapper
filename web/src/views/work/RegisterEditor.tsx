// Saisie d'un registre de pilotage (risques, parties prenantes, SWOT, changements, applications),
// affichée sous le diagramme qui le dessine. Chaque champ s'enregistre dès qu'on le quitte ;
// le diagramme se redessine aussitôt.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api, type Entry, type EntryChanges } from "../../api";
import { fromLocalInput, toLocalInput } from "../../duration";
import { t } from "../../i18n";
import { type RegisterKind, REGISTERS } from "../../registers";
import { useStored } from "./shared";

const SCORES = [1, 2, 3, 4, 5];

export function RegisterEditor({ projectId, kind, entries, canEdit, onError }: {
  projectId: string; kind: RegisterKind; entries: Entry[]; canEdit: boolean; onError: (e: Error) => void;
}) {
  const def = REGISTERS[kind];
  const qc = useQueryClient();
  const key = ["entries", projectId];
  const reload = () => qc.invalidateQueries({ queryKey: key });
  const mine = entries.filter((e) => e.kind === kind);
  const apps = entries.filter((e) => e.kind === "application");
  const [title, setTitle] = useState("");
  // Replié par défaut quand le registre a déjà des lignes, pour laisser la place au dessin.
  const [open, setOpen] = useStored<boolean>(`mm.registre.${kind}`, false, (v): v is boolean => typeof v === "boolean");
  const shown = open || !mine.length;

  const add = useMutation({
    mutationFn: (name: string) => api.addEntry(projectId, { kind, title: name }),
    onSuccess: () => { setTitle(""); void reload(); },
    onError,
  });
  const patch = useMutation({
    mutationFn: ({ e, body }: { e: Entry; body: EntryChanges }) => api.patchEntry(projectId, e.id, e.version, body),
    // La ligne revient avec sa nouvelle version : on la remplace sans attendre le rechargement.
    onSuccess: (row) => { qc.setQueryData<Entry[]>(key, (old) => old?.map((x) => (x.id === row.id ? row : x))); void reload(); },
    onError: (e: Error) => { onError(e); void reload(); },
  });
  const remove = useMutation({
    mutationFn: (e: Entry) => api.deleteEntry(projectId, e.id),
    onSuccess: () => void reload(),
    onError,
  });
  const save = (e: Entry, body: EntryChanges) => patch.mutate({ e, body });
  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    if (title.trim()) add.mutate(title.trim());
  };
  const text = (e: Entry, field: "title" | "owner" | "notes", v: string) => {
    const clean = v.trim() || null;
    if (field === "title" && !clean) return;
    if (clean !== (e[field] ?? null)) save(e, { [field]: clean });
  };

  return (
    <details className="regedit" open={shown} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>
        <strong>{t(def.name)}</strong> <span className="note">({mine.length})</span>
        {!canEdit && <span className="note"> · {t("lecture seule")}</span>}
      </summary>
      {canEdit && (
        <form className="regadd" onSubmit={submit}>
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder={t(def.placeholder)}
            aria-label={t(def.titleLabel)} />
          <button className="btn sm" disabled={!title.trim() || add.isPending}>{t("Ajouter")}</button>
        </form>
      )}
      {!mine.length ? <p className="note">{canEdit ? t("Rien pour l'instant : saisissez une première ligne ci-dessus.") : t("Rien pour l'instant.")}</p> : (
        <div className="regtable" role="table" aria-label={t(def.name)}>
          {mine.map((e) => (
            <div key={`${e.id}-${e.version}`} className="regrow" role="row">
              <label className="wide">{t(def.titleLabel)}
                <input defaultValue={e.title} maxLength={200} disabled={!canEdit} onBlur={(ev) => text(e, "title", ev.target.value)} />
              </label>
              {def.category && (
                <label>{t(def.category.label)}
                  <select value={e.category ?? ""} disabled={!canEdit} onChange={(ev) => save(e, { category: ev.target.value || null })}>
                    {def.category.choices.map((c) => <option key={c.id} value={c.id}>{t(c.label)}</option>)}
                  </select>
                </label>
              )}
              {def.state && (
                <label>{t(def.state.label)}
                  <select value={e.state ?? ""} disabled={!canEdit} onChange={(ev) => save(e, { state: ev.target.value || null })}>
                    {def.state.choices.map((c) => <option key={c.id} value={c.id}>{t(c.label)}</option>)}
                  </select>
                </label>
              )}
              {def.scoreA && (
                <label className="score">{t(def.scoreA)}
                  <select value={e.score_a ?? ""} disabled={!canEdit} onChange={(ev) => save(e, { score_a: ev.target.value ? Number(ev.target.value) : null })}>
                    {!def.scoreB && <option value="">—</option>}
                    {SCORES.map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                </label>
              )}
              {def.scoreB && (
                <label className="score">{t(def.scoreB)}
                  <select value={e.score_b ?? ""} disabled={!canEdit} onChange={(ev) => save(e, { score_b: ev.target.value ? Number(ev.target.value) : null })}>
                    {SCORES.map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                </label>
              )}
              {def.owner && (
                <label>{t(def.owner)}
                  <input defaultValue={e.owner ?? ""} maxLength={120} disabled={!canEdit} onBlur={(ev) => text(e, "owner", ev.target.value)} />
                </label>
              )}
              {def.due && (
                <label>{t(def.due)}
                  <input type="datetime-local" value={toLocalInput(e.due_at)} disabled={!canEdit}
                    onChange={(ev) => save(e, { due_at: fromLocalInput(ev.target.value) })} />
                </label>
              )}
              {def.links && (
                <Links entry={e} apps={apps} canEdit={canEdit} label={t(def.links)} onSave={(links) => save(e, { links })} />
              )}
              {canEdit && (
                <button type="button" className="btn ghost sm danger" title={t("Supprimer")} aria-label={t("Supprimer {title}", { title: e.title })}
                  disabled={remove.isPending}
                  onClick={() => { if (window.confirm(t("Supprimer « {title} » ?", { title: e.title }))) remove.mutate(e); }}>✕</button>
              )}
              <label className="wide notes">{t(def.notes)}
                <textarea defaultValue={e.notes ?? ""} rows={1} maxLength={4000} disabled={!canEdit} onBlur={(ev) => text(e, "notes", ev.target.value)} />
              </label>
            </div>
          ))}
        </div>
      )}
    </details>
  );
}

/** Dépendances d'une application : des étiquettes retirables et une liste pour en ajouter. */
function Links({ entry, apps, canEdit, label, onSave }: {
  entry: Entry; apps: Entry[]; canEdit: boolean; label: string; onSave: (links: string[]) => void;
}) {
  const name = new Map(apps.map((a) => [a.id, a.title]));
  const free = apps.filter((a) => a.id !== entry.id && !entry.links.includes(a.id));
  return (
    <div className="reglinks wide">
      <span className="lbl">{label}</span>
      {entry.links.map((id) => (
        <span key={id} className="chip">
          {name.get(id) ?? "?"}
          {canEdit && <button type="button" className="link" aria-label={t("Retirer {title}", { title: name.get(id) ?? "" })}
            onClick={() => onSave(entry.links.filter((x) => x !== id))}>×</button>}
        </span>
      ))}
      {!entry.links.length && <span className="note">{t("rien")}</span>}
      {canEdit && free.length > 0 && (
        <select value="" aria-label={t("Ajouter une dépendance")} onChange={(e) => { if (e.target.value) onSave([...entry.links, e.target.value]); }}>
          <option value="">{t("+ dépend de…")}</option>
          {free.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}
        </select>
      )}
    </div>
  );
}
