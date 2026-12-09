// Aperçu d'un livrable : les blocs rendus par le serveur, dessinés en React (jamais de HTML brut).
import { Fragment } from "react";
import type { DocBlock } from "../api";
import { inlineRuns } from "../changes";
import { t } from "../i18n";

function Inline({ text }: { text: string }) {
  return (
    <>
      {inlineRuns(text).map((r, i) =>
        r.kind === "b" ? <b key={i}>{r.text}</b>
          : r.kind === "i" ? <i key={i}>{r.text}</i>
          : r.kind === "c" ? <code key={i}>{r.text}</code>
          : <Fragment key={i}>{r.text}</Fragment>)}
    </>
  );
}

export function DocBlocks({ blocks, unknown = [] }: { blocks: DocBlock[]; unknown?: string[] }) {
  return (
    <div className="docpaper">
      {unknown.length > 0 && (
        <p className="docwarn" role="alert">
          {t("Champs inconnus, laissés entre crochets : {list}", { list: unknown.map((u) => `{{${u}}}`).join(", ") })}
        </p>
      )}
      {blocks.map((b, i) => {
        switch (b.t) {
          case "h": {
            const H = (b.l === 1 ? "h3" : b.l === 2 ? "h4" : "h5") as "h3" | "h4" | "h5";
            return <H key={i} className={`doch doch${b.l}`}><Inline text={b.x} /></H>;
          }
          case "p": return <p key={i}><Inline text={b.x} /></p>;
          case "quote": return <blockquote key={i}><Inline text={b.x} /></blockquote>;
          case "ul":
          case "ol": {
            const L = b.t;
            return (
              <L key={i}>
                {b.items.map(([level, text], j) => <li key={j} style={{ marginLeft: `${level * 1.2}em` }}><Inline text={text} /></li>)}
              </L>
            );
          }
          case "table":
            return (
              <div key={i} className="scroll">
                <table className="doctable">
                  <thead><tr>{b.h.map((h, j) => <th key={j}><Inline text={h} /></th>)}</tr></thead>
                  <tbody>
                    {b.r.length === 0 && <tr><td colSpan={Math.max(1, b.h.length)} className="note">{t("Rien à afficher pour l'instant.")}</td></tr>}
                    {b.r.map((row, j) => <tr key={j}>{row.map((c, k) => <td key={k}><Inline text={String(c)} /></td>)}</tr>)}
                  </tbody>
                </table>
              </div>
            );
          case "outline":
            return (
              <div key={i} className="docoutline">
                {b.items.map(([depth, title, status], j) => (
                  <div key={j} style={{ paddingLeft: `${depth * 1.1}em` }} className={depth === 0 ? "top" : undefined}>
                    {title} <span className="note small">{status}</span>
                  </div>
                ))}
              </div>
            );
          case "hr": return <hr key={i} />;
          case "page": return <div key={i} className="docpage" aria-label={t("Saut de page")}><span>{t("Saut de page")}</span></div>;
          default: return null;
        }
      })}
    </div>
  );
}
