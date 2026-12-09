// Rapports planifiés d'une intervention (onglet Rapport) : point hebdo envoyé tout seul.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import {
  api, ApiError, EXPORT_THEMES, type ExportFormat, type ProjectRole, ROLE_LABEL, type ReportSection, type ReportSendResult,
  type ScheduledReport, type ScheduledReportIn, type ScheduledReportList,
} from "../api";
import { describe, parseEmails, weekdayName } from "../collab";
import { fmtDateTime, lang, t } from "../i18n";
import { Icon } from "../components/Icon";
import { useCompanyTemplates } from "./CompanyTemplates";

const why = (e: unknown) => (e instanceof ApiError ? (e.problems[0] ?? e.message) : e instanceof Error ? e.message : String(e));

const SECTIONS: { id: ReportSection; label: string }[] = [
  { id: "kpi", label: "Avancement et chiffres clés" },
  { id: "blocked", label: "Tâches bloquées, avec la raison" },
  { id: "late", label: "Tâches en retard" },
  { id: "upcoming", label: "À venir sur la période" },
  { id: "milestones", label: "Jalons et point de non-retour" },
  { id: "done", label: "Terminé depuis le dernier envoi" },
  { id: "acceptance", label: "Recette et réserves" },
];
const FORMATS: { id: ExportFormat; label: string }[] = [
  { id: "pdf", label: "Dossier PDF" },
  { id: "xlsx", label: "Classeur Excel" },
  { id: "pptx", label: "Présentation PowerPoint" },
  { id: "csv", label: "Liste CSV" },
];
const ROLES: ProjectRole[] = ["chef_projet", "technicien", "lecteur"];
const STATE: Record<string, string> = { ok: "Envoyé", partiel: "Envoi partiel", echec: "Échec" };

function zones(): string[] {
  const own = Intl.DateTimeFormat().resolvedOptions().timeZone;
  let all: string[] = [];
  try { all = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") ?? []; } catch { /* navigateur ancien */ }
  return [...new Set([own, "Europe/Paris", ...all])];
}

function blank(): ScheduledReportIn {
  return {
    name: t("Point hebdo"), enabled: true, frequency: "weekly", weekday: 0, monthday: 1, hour: 8, minute: 0,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Europe/Paris", workdays: true, lang: lang(),
    content: { sections: ["kpi", "blocked", "late", "upcoming", "milestones", "done"], formats: ["pdf"] },
    theme: null, recipients: { users: [], roles: ["chef_projet"], emails: [], teams_url: null, webhook_url: null },
  };
}

function ReportForm({ list, initial, busy, onSave, onCancel }: {
  list: ScheduledReportList; initial: ScheduledReportIn; busy: boolean; onSave: (b: ScheduledReportIn) => void; onCancel: () => void;
}) {
  const [f, setF] = useState<ScheduledReportIn>(initial);
  const [emails, setEmails] = useState(initial.recipients.emails.join(", "));
  const [err, setErr] = useState("");
  const templates = useCompanyTemplates();
  const tz = useMemo(zones, []);
  const set = (p: Partial<ScheduledReportIn>) => setF((x) => ({ ...x, ...p }));
  const rec = f.recipients;
  const setRec = (p: Partial<typeof rec>) => set({ recipients: { ...rec, ...p } });
  const toggle = <T,>(arr: T[], v: T) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);
  const ch = list.channels;

  function submit() {
    const parsed = parseEmails(emails);
    if (parsed.bad.length) { setErr(t("Adresse(s) mal écrite(s) : {list}", { list: parsed.bad.join(", ") })); return; }
    setErr("");
    onSave({ ...f, recipients: { ...rec, emails: parsed.ok } });
  }

  return (
    <form className="sched-form card" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <div className="grid2">
        <label>{t("Nom du rapport")}<input required maxLength={120} value={f.name} onChange={(e) => set({ name: e.target.value })} /></label>
        <label>{t("Langue du rapport")}
          <select value={f.lang} onChange={(e) => set({ lang: e.target.value as "fr" | "en" })}>
            <option value="fr">Français</option><option value="en">English</option>
          </select>
        </label>
      </div>

      <fieldset>
        <legend>{t("Quand")}</legend>
        <div className="grid2">
          <label>{t("Rythme")}
            <select value={f.frequency} onChange={(e) => set({ frequency: e.target.value as ScheduledReportIn["frequency"] })}>
              <option value="daily">{t("Chaque jour")}</option>
              <option value="weekly">{t("Chaque semaine")}</option>
              <option value="monthly">{t("Chaque mois")}</option>
            </select>
          </label>
          {f.frequency === "weekly" && (
            <label>{t("Jour")}
              <select value={f.weekday} onChange={(e) => set({ weekday: Number(e.target.value) })}>
                {[0, 1, 2, 3, 4, 5, 6].map((d) => <option key={d} value={d}>{weekdayName(d, lang())}</option>)}
              </select>
            </label>
          )}
          {f.frequency === "monthly" && (
            <label>{t("Jour du mois")}
              <select value={f.monthday} onChange={(e) => set({ monthday: Number(e.target.value) })}>
                {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
            </label>
          )}
          {f.frequency === "daily" && (
            <label className="chk"><input type="checkbox" checked={f.workdays} onChange={(e) => set({ workdays: e.target.checked })} /> {t("Jours ouvrés seulement (pas le week-end)")}</label>
          )}
          <label>{t("Heure")}
            <input type="time" required value={`${String(f.hour).padStart(2, "0")}:${String(f.minute).padStart(2, "0")}`}
              onChange={(e) => { const [h, m] = e.target.value.split(":").map(Number); if (!Number.isNaN(h)) set({ hour: h, minute: m || 0 }); }} />
          </label>
          <label>{t("Fuseau horaire")}
            <select value={f.timezone} onChange={(e) => set({ timezone: e.target.value })}>
              {tz.map((z) => <option key={z} value={z}>{z}</option>)}
            </select>
          </label>
        </div>
        <p className="note small">{describe(f, lang())} ({f.timezone})</p>
      </fieldset>

      <fieldset>
        <legend>{t("Contenu")}</legend>
        <div className="checkgrid">
          {SECTIONS.map((s) => (
            <label key={s.id}><input type="checkbox" checked={f.content.sections.includes(s.id)}
              onChange={() => set({ content: { ...f.content, sections: toggle(f.content.sections, s.id) } })} /> {t(s.label)}</label>
          ))}
        </div>
        <strong className="small">{t("Fichiers joints au mail")}</strong>
        <div className="checkgrid">
          {FORMATS.map((x) => (
            <label key={x.id}><input type="checkbox" checked={f.content.formats.includes(x.id)}
              onChange={() => set({ content: { ...f.content, formats: toggle(f.content.formats, x.id) } })} /> {t(x.label)}</label>
          ))}
        </div>
        <label>{t("Présentation des fichiers")}
          <select value={f.theme ?? ""} onChange={(e) => set({ theme: e.target.value || null })}>
            <option value="">{t("Celle par défaut de la Personnalisation")}</option>
            {(templates.data ?? []).length > 0 && (
              <optgroup label={t("Modèles PowerPoint de la société")}>
                {(templates.data ?? []).map((m) => <option key={m.id} value={`modele:${m.id}`}>{m.name}</option>)}
              </optgroup>
            )}
            <optgroup label={t("Thèmes")}>
              {EXPORT_THEMES.items.map((th) => <option key={th.key} value={th.key}>{t(th.name)}</option>)}
            </optgroup>
          </select>
        </label>
      </fieldset>

      <fieldset>
        <legend>{t("Destinataires")}</legend>
        {!ch.email && !ch.teams && !ch.webhook && (
          <p className="note">{t("Aucun canal externe n'est ouvert : le rapport n'arrivera que dans la cloche. L'administrateur ouvre le mail, Teams et les webhooks dans l'onglet Notifications.")}</p>
        )}
        <strong className="small">{t("Tous ceux qui ont ce rôle sur l'intervention")}</strong>
        <div className="checkgrid">
          {ROLES.map((r) => (
            <label key={r}><input type="checkbox" checked={rec.roles.includes(r)} onChange={() => setRec({ roles: toggle(rec.roles, r) })} /> {ROLE_LABEL[r]}</label>
          ))}
        </div>
        <strong className="small">{t("Ou des personnes choisies")}</strong>
        <div className="checkgrid">
          {list.people.map((p) => (
            <label key={p.id} title={p.has_email ? undefined : t("Pas d'adresse mail : seulement dans la cloche")}>
              <input type="checkbox" checked={rec.users.includes(p.id)} onChange={() => setRec({ users: toggle(rec.users, p.id) })} />
              {p.name}{!p.has_email && <span className="note small"> ({t("sans mail")})</span>}
            </label>
          ))}
        </div>
        {ch.external ? (
          <label>{t("Adresses sans compte (client, direction…), séparées par des virgules")}
            <textarea rows={2} value={emails} onChange={(e) => setEmails(e.target.value)} placeholder="direction@client.fr, dsi@client.fr" />
          </label>
        ) : (
          <p className="note small">{t("L'envoi à des adresses sans compte est fermé par l'administrateur.")}</p>
        )}
        {ch.teams && (
          <label>{t("Canal Teams (adresse du webhook)")}
            <input type="url" value={rec.teams_url ?? ""} placeholder="https://…" onChange={(e) => setRec({ teams_url: e.target.value || null })} />
          </label>
        )}
        {ch.webhook && (
          <label>{t("Webhook (JSON en POST)")}
            <input type="url" value={rec.webhook_url ?? ""} placeholder="https://…" onChange={(e) => setRec({ webhook_url: e.target.value || null })} />
          </label>
        )}
      </fieldset>

      <label className="chk"><input type="checkbox" checked={f.enabled} onChange={(e) => set({ enabled: e.target.checked })} /> {t("Actif (décochez pour le mettre en pause)")}</label>
      {err && <p className="err" role="alert">{err}</p>}
      <div className="row">
        <button className="btn" disabled={busy}>{t("Enregistrer")}</button>
        <button type="button" className="btn ghost" onClick={onCancel}>{t("Annuler")}</button>
      </div>
    </form>
  );
}

function Item({ r, list, projectId, onEdit }: { r: ScheduledReport; list: ScheduledReportList; projectId: string; onEdit: () => void }) {
  const qc = useQueryClient();
  const [preview, setPreview] = useState<{ subject: string; body: string } | null>(null);
  const [result, setResult] = useState<ReportSendResult | null>(null);
  const [msg, setMsg] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["scheduled-reports", projectId] });
  const look = useMutation({ mutationFn: () => api.previewScheduledReport(projectId, r.id), onSuccess: setPreview, onError: (e) => setMsg(why(e)) });
  const send = useMutation({
    mutationFn: () => api.sendScheduledReport(projectId, r.id),
    onSuccess: (x) => { setResult(x); refresh(); void qc.invalidateQueries({ queryKey: ["notifications"] }); },
    onError: (e) => setMsg(why(e)),
  });
  const drop = useMutation({ mutationFn: () => api.deleteScheduledReport(projectId, r.id), onSuccess: refresh, onError: (e) => setMsg(why(e)) });
  const names = new Map(list.people.map((p) => [p.id, p.name]));
  const who = [
    ...r.recipients.roles.map((x) => ROLE_LABEL[x]),
    ...r.recipients.users.map((id) => names.get(id) ?? "?"),
    ...r.recipients.emails,
    ...(r.recipients.teams_url ? [t("canal Teams")] : []),
    ...(r.recipients.webhook_url ? [t("webhook")] : []),
  ];
  return (
    <article className={`sched-item${r.enabled ? "" : " off"}`}>
      <header>
        <Icon name="mail" size={16} />
        <strong>{r.name}</strong>
        <span className="note">{describe(r, lang())} · {r.timezone}{!r.enabled && ` · ${t("en pause")}`}</span>
        {r.last_status && <span className={`sched-state ${r.last_status}`}>{t(STATE[r.last_status])}</span>}
      </header>
      <p className="note small">
        {t("Pour : {list}", { list: who.join(", ") || "—" })}
        {r.content.formats.length > 0 && <> · {t("Fichiers : {list}", { list: r.content.formats.map((x) => x.toUpperCase()).join(", ") })}</>}
      </p>
      <p className="note small">
        {r.next_run_at ? t("Prochain envoi : {at}", { at: fmtDateTime(r.next_run_at, { dateStyle: "full", timeStyle: "short" }) }) : t("Aucun envoi prévu")}
        {r.last_run_at && <> · {t("Dernier : {at}", { at: fmtDateTime(r.last_run_at, { dateStyle: "short", timeStyle: "short" }) })}</>}
      </p>
      {r.last_detail && <p className="note small">{r.last_detail}</p>}
      <div className="row">
        <button className="btn ghost sm" disabled={look.isPending} onClick={() => (preview ? setPreview(null) : look.mutate())}>
          {preview ? t("Masquer l'aperçu") : t("Aperçu")}
        </button>
        {list.can_manage && (
          <>
            <button className="btn ghost sm" disabled={send.isPending} onClick={() => send.mutate()}>
              {send.isPending ? t("Envoi…") : t("Envoyer maintenant")}
            </button>
            <button className="btn ghost sm" onClick={onEdit}>{t("Modifier")}</button>
            <button className="btn ghost sm" disabled={drop.isPending}
              onClick={() => { if (window.confirm(t("Supprimer le rapport « {name} » ?", { name: r.name }))) drop.mutate(); }}>
              {t("Supprimer")}
            </button>
          </>
        )}
      </div>
      {msg && <p className="err small" role="alert">{msg}</p>}
      {result && (
        <p className={result.status === "ok" ? "ok small" : "err small"} role="status">
          {result.status === "ok" ? t("Envoyé à {n} destinataire(s).", { n: result.sent }) : t(STATE[result.status])}
          {result.attachments.length > 0 && ` ${t("Fichiers : {list}", { list: result.attachments.join(", ") })}`}
          {[...result.failed, ...result.notes].map((x) => <span key={x}><br />{x}</span>)}
        </p>
      )}
      {preview && (
        <div className="stackv">
          <strong className="small">{preview.subject}</strong>
          <pre className="preview-mail">{preview.body}</pre>
        </div>
      )}
    </article>
  );
}

/** Bloc « Rapports planifiés » de l'onglet Rapport. */
export function ScheduledReports({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["scheduled-reports", projectId], queryFn: () => api.scheduledReports(projectId) });
  const [editing, setEditing] = useState<ScheduledReport | "new" | null>(null);
  const done = () => { setEditing(null); void qc.invalidateQueries({ queryKey: ["scheduled-reports", projectId] }); };
  const save = useMutation({
    mutationFn: (b: ScheduledReportIn) => (editing && editing !== "new"
      ? api.updateScheduledReport(projectId, editing.id, { ...b, version: editing.version })
      : api.createScheduledReport(projectId, b)),
    onSuccess: done,
  });
  if (q.isPending) return null;
  if (q.error) return <p className="err">{why(q.error)}</p>;
  const list = q.data;

  return (
    <section className="card stackv sched" aria-label={t("Rapports planifiés")}>
      <div className="row between">
        <div>
          <h2>{t("Rapports planifiés")}</h2>
          <p className="note">{t("Le point d'avancement part tout seul, chaque jour, semaine ou mois : résumé dans le mail, fichiers en pièces jointes, et un mot dans Teams si vous voulez.")}</p>
        </div>
        {list.can_manage && !editing && (
          <button className="btn sm" onClick={() => { save.reset(); setEditing("new"); }}><Icon name="plus" size={14} /> {t("Nouveau rapport")}</button>
        )}
      </div>
      {editing && (
        <>
          <ReportForm key={editing === "new" ? "new" : editing.id} list={list}
            initial={editing === "new" ? blank() : editing} busy={save.isPending}
            onSave={(b) => save.mutate(b)} onCancel={() => setEditing(null)} />
          {save.error && <p className="err" role="alert">{why(save.error)}</p>}
        </>
      )}
      {list.items.length === 0 && !editing && (
        <p className="note">{list.can_manage
          ? t("Aucun rapport planifié. Créez par exemple un point chaque lundi à 8 h pour les chefs de projet et la direction.")
          : t("Aucun rapport planifié sur cette intervention.")}</p>
      )}
      {list.items.map((r) => (
        <Item key={r.id} r={r} list={list} projectId={projectId} onEdit={() => { save.reset(); setEditing(r); }} />
      ))}
    </section>
  );
}
