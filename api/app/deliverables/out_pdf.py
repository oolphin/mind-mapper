"""Livrable en PDF (A4 portrait), avec le thème d'export choisi.

Même moteur que le rapport et les exports : WeasyPrint, aucune ressource extérieure (les seules
images acceptées sont intégrées en data:). Tout texte est échappé.
"""

from dataclasses import dataclass
from html import escape
from typing import Any

from .. import report
from .render import runs

CSS = """
@page { size: A4; margin: 18mm 16mm 18mm 16mm;
  @top-right { content: "{head}"; font-size: 7.5pt; color: {muted}; }
  @bottom-left { content: "{foot}"; font-size: 7.5pt; color: {muted}; }
  @bottom-right { content: "{page} " counter(page) " / " counter(pages); font-size: 7.5pt; color: {muted}; } }
@page :first { @top-right { content: none; } }
* { box-sizing: border-box; }
html { font-family: {font}; font-size: 10pt; color: {ink}; line-height: 1.45; }
.cover { background: {cover}; color: {oncover}; border-radius: 8pt; padding: 22pt 22pt 18pt; margin-bottom: 14pt; }
.cover .kicker { font-size: 8.5pt; letter-spacing: .08em; text-transform: uppercase; opacity: .9; }
.cover h1 { font-size: 22pt; margin: 4pt 0 2pt; color: {oncover}; line-height: 1.15; }
.cover .sub { font-size: 11pt; opacity: .95; }
.cover img { float: right; height: 30pt; max-width: 120pt; object-fit: contain; background: #fff; border-radius: 4pt;
  padding: 2pt; }
table.card { width: 100%; border-collapse: collapse; margin: 0 0 14pt; font-size: 8.8pt; }
table.card td { border: .6pt solid {line}; padding: 3pt 6pt; }
table.card td.k { color: {muted}; width: 22%; background: {soft}; }
h1.h, h2, h3 { color: {accentink}; break-after: avoid; margin: 14pt 0 5pt; line-height: 1.2; }
h1.h { font-size: 16pt; border-bottom: 1.6pt solid {accent}; padding-bottom: 3pt; }
h2 { font-size: 13pt; }
h3 { font-size: 11pt; }
p { margin: 0 0 6pt; }
ul, ol { margin: 0 0 6pt; padding-left: 16pt; }
li { margin: 1pt 0; }
li.l1 { margin-left: 12pt; } li.l2 { margin-left: 24pt; } li.l3 { margin-left: 36pt; } li.l4 { margin-left: 48pt; }
blockquote { margin: 4pt 0 8pt; padding: 6pt 9pt; background: {soft}; border-left: 3pt solid {accent};
  border-radius: 3pt; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 8.6pt; background: #f3f4f6; padding: 0 2pt;
  border-radius: 2pt; }
hr { border: 0; border-top: .8pt solid {line}; margin: 10pt 0; }
table.t { width: 100%; border-collapse: collapse; margin: 2pt 0 10pt; font-size: 8.4pt; }
table.t thead { display: table-header-group; }
table.t th { background: {headbg}; color: {onhead}; text-align: left; padding: 3pt 5pt; font-weight: 600; }
table.t td { padding: 2.5pt 5pt; border-bottom: .5pt solid {line}; vertical-align: top; }
table.t tr { break-inside: avoid; }
table.t td.none { color: {muted}; font-style: italic; }
.outline { margin: 0 0 8pt; }
.outline div { padding: 1pt 0; }
.outline .st { color: {muted}; font-size: 8pt; margin-left: 6pt; }
.page { break-after: page; }
{sheet}
"""


@dataclass
class Meta:
    title: str
    kind_label: str
    project: str
    version: str
    status: str
    date: str
    author: str
    app_name: str
    logo: str | None
    labels: dict[str, str]


def _inline(text: str) -> str:
    out = []
    for kind, part in runs(text):
        e = escape(part)
        if kind == "b":
            out.append(f"<b>{e}</b>")
        elif kind == "i":
            out.append(f"<i>{e}</i>")
        elif kind == "c":
            out.append(f"<code>{e}</code>")
        else:
            out.append(e)
    return "".join(out)


def body_html(blocks: list[dict], empty: str) -> str:
    w: list[str] = []
    for b in blocks:
        t = b.get("t")
        if t == "h":
            level = int(b.get("l", 1))
            tag = "h1 class='h'" if level == 1 else f"h{level}"
            w.append(f"<{tag}>{_inline(b['x'])}</{tag.split()[0]}>")
        elif t == "p":
            w.append(f"<p>{_inline(b['x'])}</p>")
        elif t in ("ul", "ol"):
            w.append(f"<{t}>")
            for level, text in b.get("items", []):
                w.append(f"<li class='l{int(level)}'>{_inline(text)}</li>")
            w.append(f"</{t}>")
        elif t == "quote":
            w.append(f"<blockquote>{_inline(b['x'])}</blockquote>")
        elif t == "hr":
            w.append("<hr>")
        elif t == "page":
            w.append("<div class='page'></div>")
        elif t == "outline":
            w.append("<div class='outline'>")
            for depth, title, status in b.get("items", []):
                weight = "font-weight:600;" if int(depth) == 0 else ""
                w.append(
                    f"<div style='margin-left:{int(depth) * 12}pt;{weight}'>{escape(title)}"
                    f"<span class='st'>{escape(status)}</span></div>"
                )
            w.append("</div>")
        elif t == "table":
            head = b.get("h", [])
            widths = b.get("w") or []
            total = sum(widths) if widths and len(widths) == len(head) else 0
            w.append("<table class='t'><thead><tr>")
            for i, h in enumerate(head):
                style = f" style='width:{round(100 * widths[i] / total)}%'" if total else ""
                w.append(f"<th{style}>{_inline(h)}</th>")
            w.append("</tr></thead><tbody>")
            rows = b.get("r", [])
            if not rows:
                w.append(f"<tr><td class='none' colspan='{max(1, len(head))}'>{escape(empty)}</td></tr>")
            for row in rows:
                w.append("<tr>" + "".join(f"<td>{_inline(str(c))}</td>" for c in row) + "</tr>")
            w.append("</tbody></table>")
    return "\n".join(w)


def page(blocks: list[dict], meta: Meta, look: Any) -> str:
    L = meta.labels
    css = CSS
    for key, value in {
        "{head}": _css_str(f"{meta.title} · {meta.version}"),
        "{foot}": _css_str(f"{meta.project} · {meta.app_name}"),
        "{page}": _css_str(L["page"]),
        "{muted}": look.muted,
        "{font}": look.font_css,
        "{ink}": look.ink,
        "{cover}": look.css_background(for_cover=True),
        "{oncover}": look.text,
        "{line}": "#e5e7eb",
        "{soft}": look.soft,
        "{accent}": look.accent,
        "{accentink}": look.accent_ink,
        "{headbg}": look.head,
        "{onhead}": look.on_head,
        "{sheet}": look.css_sheet().replace("section, .sheet", ".sheet"),
    }.items():
        css = css.replace(key, value)
    logo = f"<img src='{escape(meta.logo)}' alt=''>" if meta.logo and meta.logo.startswith("data:image/") else ""
    card = [
        (L["document"], meta.title),
        (L["intervention"], meta.project),
        (L["version"], meta.version),
        (L["status"], meta.status),
        (L["date"], meta.date),
        (L["author"], meta.author),
    ]
    rows = "".join(f"<tr><td class='k'>{escape(k)}</td><td>{escape(v)}</td></tr>" for k, v in card)
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{escape(meta.title)}</title><style>{css}</style></head><body>"
        f"<div class='cover'>{logo}<div class='kicker'>{escape(meta.kind_label)}</div>"
        f"<h1>{escape(meta.title)}</h1><div class='sub'>{escape(meta.project)}</div></div>"
        f"<table class='card'>{rows}</table>"
        f"<div class='sheet'>{body_html(blocks, L['empty'])}</div>"
        "</body></html>"
    )


def _css_str(text: str) -> str:
    """Texte placé dans une chaîne CSS (content: "…") : guillemets et barres échappés."""
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    # « < » écrit en échappement CSS : un titre ne peut pas fermer la balise <style>
    return text.replace("<", "\\3c ").replace(">", "\\3e ")[:200]


def build(blocks: list[dict], meta: Meta, look: Any) -> bytes:
    return report.render_pdf(page(blocks, meta, look))
