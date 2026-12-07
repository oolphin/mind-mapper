import { type ClipboardEvent, useMemo, useRef, useState } from "react";
import { api, DOC_ACCEPT, type PasteItem, type PlanNode } from "../api";
import { t } from "../i18n";
import {
  columnName, duplicates, tableColumns, fromLines, fromTable, guessTable, MAX_ITEMS, MAX_LABEL, parsePasted, type Picked, type Source, type TableChoice,
} from "../pasteList";

/**
 * Coller une liste sur une tâche : texte ou cellules collés, ou fichier (Excel, CSV, Word, texte…).
 * Rien n'est ajouté avant « Ajouter » : l'aperçu permet de choisir la colonne, d'écarter une ligne,
 * de corriger un libellé ou de cocher d'avance ce qui est déjà fait.
 */
export function PasteList({ projectId, node, busy, onAdd, onClose, onError }: {
  projectId: string; node: PlanNode; busy: boolean;
  onAdd: (items: PasteItem[], columns: string[] | null) => void;
  onClose: () => void; onError: (e: Error) => void;
}) {
  const [text, setText] = useState("");
  const [source, setSource] = useState<Source | null>(null);
  const [from, setFrom] = useState("");
  const [sheet, setSheet] = useState(0);
  const [choice, setChoice] = useState<TableChoice | null>(null);
  // Corrections faites dans l'aperçu, par numéro de ligne : libellé, coché, retenu.
  const [edits, setEdits] = useState<Record<number, Partial<Picked> & { skip?: boolean }>>({});
  const [reading, setReading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  function load(src: Source, origin: string) {
    setSource(src);
    setFrom(origin);
    setSheet(0);
    setEdits({});
    setChoice(src.sheets.length ? guessTable(src.sheets[0].rows) : null);
  }
  function analyse(value: string) {
    setText(value);
    if (value.trim()) load(parsePasted(value), t("texte collé"));
    else setSource(null);
  }
  /** Collage de cellules depuis un tableur : on préfère le texte à tabulations au HTML. */
  function onPaste(e: ClipboardEvent<HTMLTextAreaElement>) {
    const plain = e.clipboardData.getData("text/plain");
    if (!plain) return;
    e.preventDefault();
    analyse(plain);
  }
  async function readFile(file: File) {
    setReading(true);
    try {
      const out = await api.readChecklistFile(projectId, file);
      setText("");
      load({ sheets: out.sheets, lines: out.lines }, t("{name} ({format})", { name: file.name, format: out.format }));
    } catch (e) {
      onError(e as Error);
    } finally {
      setReading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  const rows = source?.sheets[sheet]?.rows ?? [];
  const width = Math.max(0, ...rows.map((r) => r.length));
  const base: Picked[] = useMemo(() => {
    if (!source) return [];
    if (source.sheets.length && choice) return fromTable(source.sheets[sheet]?.rows ?? [], choice);
    return fromLines(source.lines);
  }, [source, sheet, choice]);
  const items = base.map((it, i) => ({ ...it, ...edits[i], skip: edits[i]?.skip ?? !!it.heading }));
  const dup = duplicates(items.map((it) => (it.skip ? { ...it, label: "" } : it)), node.checklist.map((c) => c.label));
  const kept = items.filter((it, i) => !it.skip && !dup[i] && it.label.trim());
  // Tableau gardé : toutes les colonnes (sauf « fait » et « bloquant ») s'affichent sur la tuile.
  const asTable = !!(source?.sheets.length && choice?.table);
  const cols = asTable && choice ? tableColumns(rows, choice) : null;
  const labelPos = cols && choice ? cols.idx.indexOf(choice.column) : -1;
  const tooMany = kept.length > MAX_ITEMS;
  const edit = (i: number, patch: Partial<Picked> & { skip?: boolean }) => setEdits((e) => ({ ...e, [i]: { ...e[i], ...patch } }));
  const pick = (patch: Partial<TableChoice>) => { setChoice((c) => (c ? { ...c, ...patch } : c)); setEdits({}); };

  function submit() {
    if (!kept.length || tooMany) return;
    onAdd(kept.map((it) => {
      const label = it.label.trim().slice(0, MAX_LABEL);
      // Libellé corrigé dans l'aperçu : la cellule de la colonne choisie suit.
      const cells = it.cells && labelPos >= 0 ? it.cells.map((c, k) => (k === labelPos ? label : c)) : it.cells;
      return { label, is_done: it.done, is_blocking: it.blocking, ...(asTable && cells ? { cells } : {}) };
    }), cols ? cols.names : null);
  }

  return (
    <div className="pastebox stackv" role="group" aria-label={t("Coller une liste")}>
      <div className="row between">
        <strong>{t("Coller une liste")}</strong>
        <button type="button" className="btn ghost sm" onClick={onClose}>{t("Fermer")}</button>
      </div>
      <p className="note">
        {t("Collez des cellules d'Excel ou de LibreOffice, un tableau ou un texte : une ligne devient un élément. Les puces et numéros sont retirés, « [x] » ou une colonne « Fait » coche d'avance.")}
      </p>
      <textarea rows={5} value={text} placeholder={t("Collez ici (Ctrl+V)…")} aria-label={t("Texte ou cellules à coller")}
        onPaste={onPaste} onChange={(e) => analyse(e.target.value)} autoFocus />
      <div className="row">
        <button type="button" className="btn ghost sm" disabled={reading} onClick={() => fileRef.current?.click()}>
          {reading ? t("Lecture…") : t("Ou choisir un fichier…")}
        </button>
        <span className="note">{t("Excel, CSV, Word, OpenDocument, texte, PDF")}</span>
        <input ref={fileRef} type="file" hidden accept={DOC_ACCEPT}
          onChange={(e) => { const f = e.target.files?.[0]; if (f) readFile(f); }} />
      </div>

      {source && (
        <>
          {source.sheets.length > 0 && choice && (
            <div className="row pastecfg">
              {source.sheets.length > 1 && (
                <label>{t("Feuille")}
                  <select className="pc" value={sheet} onChange={(e) => {
                    const s = Number(e.target.value);
                    setSheet(s); setEdits({}); setChoice(guessTable(source.sheets[s].rows));
                  }}>
                    {source.sheets.map((s, i) => <option key={i} value={i}>{s.name || t("Tableau {n}", { n: i + 1 })}</option>)}
                  </select>
                </label>
              )}
              <label>{t("Colonne des éléments")}
                <select className="pc" value={choice.column} onChange={(e) => pick({ column: Number(e.target.value) })}>
                  {Array.from({ length: width }, (_, c) => <option key={c} value={c}>{columnName(rows, c, choice.header)}</option>)}
                </select>
              </label>
              <label>{t("Colonne « fait »")}
                <select className="pc" value={choice.doneCol ?? ""} onChange={(e) => pick({ doneCol: e.target.value === "" ? null : Number(e.target.value) })}>
                  <option value="">{t("aucune")}</option>
                  {Array.from({ length: width }, (_, c) => c).filter((c) => c !== choice.column)
                    .map((c) => <option key={c} value={c}>{columnName(rows, c, choice.header)}</option>)}
                </select>
              </label>
              <label>{t("Colonne « bloquant »")}
                <select className="pc" value={choice.blockCol ?? ""} onChange={(e) => pick({ blockCol: e.target.value === "" ? null : Number(e.target.value) })}>
                  <option value="">{t("aucune")}</option>
                  {Array.from({ length: width }, (_, c) => c).filter((c) => c !== choice.column)
                    .map((c) => <option key={c} value={c}>{columnName(rows, c, choice.header)}</option>)}
                </select>
              </label>
              <label className="inline">
                <input type="checkbox" checked={choice.header} onChange={(e) => pick({ header: e.target.checked })} />
                {t("1re ligne = en-têtes")}
              </label>
              {width > 1 && (
                <label className="inline" title={t("Les colonnes s'affichent en tableau sur la tuile, avec une case par ligne")}>
                  <input type="checkbox" checked={choice.table} onChange={(e) => pick({ table: e.target.checked })} />
                  {t("Garder toutes les colonnes (tableau)")}
                </label>
              )}
            </div>
          )}
          {cols && cols.names.length > 0 && (
            <p className="note">{t("Colonnes du tableau : {list}", { list: cols.names.join(" · ") })}
              {node.checklist_columns?.length ? " " + t("(remplacent celles déjà sur la tâche)") : ""}</p>
          )}
          <p className="note" aria-live="polite">
            {t("Aperçu de {from} : {n} élément(s) à ajouter", { from, n: kept.length })}
            {dup.some((d, i) => d && !items[i].skip) ? " · " + t("{n} déjà dans la check-list ou en double, ignoré(s)", { n: dup.filter((d, i) => d && !items[i].skip).length }) : ""}
          </p>
          {items.length === 0 ? <p className="note">{t("Rien à reprendre dans ce contenu.")}</p> : (
            <ul className="pasteprev">
              {items.map((it, i) => (
                <li key={i} className={it.skip || dup[i] ? "off" : undefined}>
                  <input type="checkbox" checked={!it.skip} title={t("Retenir cette ligne")}
                    aria-label={t("Retenir « {label} »", { label: it.label })} onChange={(e) => edit(i, { skip: !e.target.checked })} />
                  <input className="grow" value={it.label} maxLength={MAX_LABEL} disabled={it.skip}
                    aria-label={t("Libellé de la ligne {n}", { n: i + 1 })} onChange={(e) => edit(i, { label: e.target.value })} />
                  {it.cells && asTable && (
                    <span className="pcells" title={it.cells.join(" · ")}>
                      {it.cells.filter((_, k) => k !== labelPos).join(" · ")}
                    </span>
                  )}
                  {it.heading && <em className="tag">{t("intertitre")}</em>}
                  {it.blocking && !it.skip && <em className="tag">{t("bloquant")}</em>}
                  {dup[i] && !it.skip && <em className="tag">{t("déjà là")}</em>}
                  <label className="inline sm" title={t("Déjà fait : l'élément arrive coché")}>
                    <input type="checkbox" checked={it.done} disabled={it.skip} onChange={(e) => edit(i, { done: e.target.checked })} />
                    {t("fait")}
                  </label>
                </li>
              ))}
            </ul>
          )}
          {tooMany && <p className="err">{t("{max} éléments au plus par collage.", { max: MAX_ITEMS })}</p>}
          <div className="row">
            <button type="button" className="btn sm" disabled={!kept.length || tooMany || busy} onClick={submit}>
              {busy ? t("Ajout…") : t("Ajouter {n} élément(s)", { n: kept.length })}
            </button>
            <span className="note">{t("Ctrl+Z annule l'ajout d'un coup.")}</span>
          </div>
        </>
      )}
    </div>
  );
}
