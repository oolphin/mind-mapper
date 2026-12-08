// Modèles PowerPoint de la société : un .potx ou .pptx déjà aux couleurs de l'entreprise
// (masques, dispositions, polices, logo) sur lequel les présentations exportées sont construites.
//
// L'import passe par un contrôle strict côté serveur (zip sain, aucune macro, aucun lien externe).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, type CSSProperties, useEffect, useRef, useState } from "react";
import { api, type CompanyTemplate, type CompanyTemplatePatch } from "../api";
import { fileProblem, humanSize, layoutIndex, nameFromFile, templateIdOf, templateKey, templateSwatches } from "../companyTemplates";
import { t } from "../i18n";

export const TEMPLATES_QUERY = ["company-templates"] as const;

/** Liste des modèles, partagée par la Personnalisation et le bouton Exporter. */
export function useCompanyTemplates(enabled = true) {
  return useQuery({ queryKey: TEMPLATES_QUERY, queryFn: api.companyTemplates, enabled, staleTime: 60_000 });
}

/** Aperçu d'un modèle : sa miniature si le fichier en contient une, sinon un schéma de ses couleurs et polices. */
export function CompanyTemplatePreview({ tpl, small = false }: { tpl: CompanyTemplate; small?: boolean }) {
  const [broken, setBroken] = useState(false);
  const { width_in: w, height_in: h, colors, fonts } = tpl.info;
  const frame: CSSProperties = { aspectRatio: w > 0 && h > 0 ? `${w} / ${h}` : "16 / 9" };
  if (tpl.has_thumbnail && !broken) {
    return (
      <div className={`ctprev${small ? " small" : ""}`} style={frame} aria-hidden="true">
        <img src={api.companyTemplateThumb(tpl)} alt="" loading="lazy" onError={() => setBroken(true)} />
      </div>
    );
  }
  const bg = tpl.info.dark ? colors.dk2 ?? colors.dk1 ?? "#1f2937" : colors.lt1 ?? "#ffffff";
  const ink = tpl.info.dark ? colors.lt1 ?? "#ffffff" : colors.dk2 ?? colors.dk1 ?? "#111827";
  const accent = colors.accent1 ?? "#4472c4";
  return (
    <div className={`ctprev schema${small ? " small" : ""}`} style={{ ...frame, background: bg, color: ink }} aria-hidden="true">
      <i className="rule" style={{ background: accent }} />
      <b style={{ fontFamily: fonts.major ? `"${fonts.major}", serif` : undefined }}>{tpl.name}</b>
      {!small && <span style={{ fontFamily: fonts.minor ? `"${fonts.minor}", sans-serif` : undefined }}>{fonts.major ?? "?"} · {fonts.minor ?? "?"}</span>}
      <span className="sws">
        {templateSwatches(tpl).slice(0, small ? 5 : 8).map((c, i) => <i key={`${c}${i}`} style={{ background: c }} />)}
      </span>
    </div>
  );
}

function Size({ bytes }: { bytes: number }) {
  const s = humanSize(bytes);
  return <>{t(s.unit, { n: s.n })}</>;
}

/** Rubrique « Modèles PowerPoint de la société » de la Personnalisation. */
export function CompanyTemplatesEditor({ currentDefault, setDefault, busy }: {
  currentDefault: string; setDefault: (key: string) => void; busy: boolean;
}) {
  const qc = useQueryClient();
  const q = useCompanyTemplates();
  const [sel, setSel] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [name, setName] = useState("");
  const addInput = useRef<HTMLInputElement>(null);
  const replaceInput = useRef<HTMLInputElement>(null);
  const list = q.data ?? [];
  const cur = list.find((x) => x.id === sel) ?? list[0] ?? null;
  useEffect(() => { setName(cur?.name ?? ""); }, [cur?.id, cur?.name]);

  const ok = (text: string) => (data: CompanyTemplate[]) => {
    qc.setQueryData(TEMPLATES_QUERY, data);
    setMsg({ ok: true, text });
  };
  const onError = (e: Error) => setMsg({ ok: false, text: e.message });
  const add = useMutation({
    mutationFn: (file: File) => api.addCompanyTemplate(file, nameFromFile(file.name)),
    onSuccess: (data) => { ok(t("Modèle importé."))(data); setSel(data[data.length - 1]?.id ?? null); },
    onError,
  });
  const replace = useMutation({ mutationFn: ({ id, file }: { id: string; file: File }) => api.replaceCompanyTemplate(id, file), onSuccess: ok(t("Fichier du modèle remplacé.")), onError });
  const update = useMutation({ mutationFn: ({ id, body }: { id: string; body: CompanyTemplatePatch }) => api.updateCompanyTemplate(id, body), onSuccess: ok(t("Modèle enregistré.")), onError });
  const remove = useMutation({
    mutationFn: (id: string) => api.deleteCompanyTemplate(id),
    onSuccess: (data) => { ok(t("Modèle supprimé."))(data); setSel(null); qc.invalidateQueries({ queryKey: ["admin-settings"] }); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError,
  });
  const pending = add.isPending || replace.isPending || update.isPending || remove.isPending;

  function pick(e: ChangeEvent<HTMLInputElement>, then: (f: File) => void) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const problem = fileProblem(file.name, file.size);
    if (problem) { setMsg({ ok: false, text: t(problem) }); return; }
    setMsg(null);
    then(file);
  }
  const patch = (body: CompanyTemplatePatch) => cur && update.mutate({ id: cur.id, body });
  const isDefault = (x: CompanyTemplate) => templateIdOf(currentDefault) === x.id;

  return (
    <>
      <p className="note">{t("Importez le modèle PowerPoint de l'entreprise (.potx ou .pptx) : les présentations exportées reprennent ses masques, son fond, son logo et ses polices, et le dossier PDF et le classeur Excel prennent sa couleur principale. Les fichiers avec macros, objets ActiveX ou liens vers l'extérieur sont refusés.")}</p>
      {msg && <p role="status" className={msg.ok ? "ok" : "err"}>{msg.text}</p>}
      {q.error && <p className="err">{q.error.message}</p>}
      {list.length > 0 && (
        <div className="xtlist" role="listbox" aria-label={t("Modèles PowerPoint")}>
          {list.map((x) => (
            <button key={x.id} type="button" role="option" aria-selected={x.id === cur?.id} className="xtcard" onClick={() => setSel(x.id)}>
              <CompanyTemplatePreview small tpl={x} />
              <span className="nm">{x.name}</span>
              {isDefault(x) && <span className="badge">{t("Par défaut")}</span>}
            </button>
          ))}
        </div>
      )}
      {!q.isPending && list.length === 0 && <p className="note">{t("Aucun modèle pour l'instant. Les exports utilisent les thèmes ci-dessus.")}</p>}
      <div className="row wrap">
        <button type="button" className="btn sm" disabled={pending || list.length >= 20} onClick={() => addInput.current?.click()}>
          {add.isPending ? t("Contrôle du fichier…") : t("Importer un modèle")}
        </button>
        <input ref={addInput} type="file" hidden accept=".potx,.pptx" onChange={(e) => pick(e, (f) => add.mutate(f))} />
        {cur && (
          <>
            <button type="button" className="btn ghost sm" disabled={pending || isDefault(cur) || busy} onClick={() => setDefault(templateKey(cur.id))}>{t("Utiliser par défaut")}</button>
            <button type="button" className="btn ghost sm" disabled={pending} onClick={() => replaceInput.current?.click()}>{t("Remplacer le fichier")}</button>
            <input ref={replaceInput} type="file" hidden accept=".potx,.pptx" onChange={(e) => pick(e, (f) => replace.mutate({ id: cur.id, file: f }))} />
            <button type="button" className="btn ghost sm" disabled={pending} onClick={() => api.downloadCompanyTemplate(cur.id, cur.filename).catch(onError)}>{t("Télécharger")}</button>
            <button type="button" className="btn ghost sm" disabled={pending}
              onClick={() => confirm(t("Supprimer le modèle « {name} » ?", { name: cur.name })) && remove.mutate(cur.id)}>{t("Supprimer")}</button>
          </>
        )}
      </div>
      {cur && (
        <div className="xtedit">
          <div className="stackv">
            <label className="field">
              <span className="lbl">{t("Nom du modèle")}</span>
              <span className="row">
                <input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
                <button type="button" className="btn ghost sm" disabled={pending || !name.trim() || name.trim() === cur.name} onClick={() => patch({ name: name.trim() })}>{t("Renommer")}</button>
              </span>
            </label>
            <LayoutSelect tpl={cur} role="cover" disabled={pending} onChange={(v) => patch({ cover_layout: v })} />
            <LayoutSelect tpl={cur} role="content" disabled={pending} onChange={(v) => patch({ content_layout: v })} />
            <button type="button" className="linkish ctlink" disabled={pending || (cur.cover_layout == null && cur.content_layout == null)} onClick={() => patch({ auto_layouts: true })}>
              {t("Revenir aux dispositions proposées")}
            </button>
            <label className="inline">
              <input type="checkbox" checked={cur.panel} disabled={pending} onChange={(e) => patch({ panel: e.target.checked })} />
              {t("Poser le contenu sur un panneau clair (utile sur un fond sombre ou très décoré)")}
            </label>
            <dl className="ctfacts">
              <dt>{t("Fichier")}</dt><dd>{cur.filename} · <Size bytes={cur.size} /></dd>
              <dt>{t("Format")}</dt><dd>{cur.info.ratio} · {cur.info.width_in.toFixed(2)} × {cur.info.height_in.toFixed(2)} in</dd>
              <dt>{t("Polices")}</dt><dd>{cur.info.fonts.major ?? "?"} / {cur.info.fonts.minor ?? "?"}</dd>
              <dt>{t("Dispositions")}</dt><dd>{cur.info.layouts.length}</dd>
              {cur.info.slides > 0 && (<><dt>{t("Diapositives d'exemple")}</dt><dd>{t("{n}, retirées à l'export", { n: cur.info.slides })}</dd></>)}
            </dl>
          </div>
          <div className="xtbig">
            <span className="lbl">{t("Aperçu")}</span>
            <CompanyTemplatePreview tpl={cur} />
          </div>
        </div>
      )}
    </>
  );
}

function LayoutSelect({ tpl, role, disabled, onChange }: {
  tpl: CompanyTemplate; role: "cover" | "content"; disabled: boolean; onChange: (v: number) => void;
}) {
  const value = layoutIndex(tpl, role);
  return (
    <label className="field">
      <span className="lbl">{role === "cover" ? t("Disposition de la couverture") : t("Disposition des autres diapositives")}</span>
      <select value={value} disabled={disabled} onChange={(e) => onChange(Number(e.target.value))}>
        {tpl.info.layouts.map((l) => (
          <option key={l.index} value={l.index}>{l.index + 1}. {l.name}</option>
        ))}
      </select>
    </label>
  );
}
