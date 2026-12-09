"""Livrable au format Word (.docx), avec les couleurs et la police du thème d'export.

Le document reste un vrai document Word : styles de titres natifs (le sommaire de Word les
reprend), listes à puces et numérotées, tableaux avec ligne d'en-tête répétée sur chaque page,
numéro de page dans le pied. On peut donc le reprendre à la main après coup.
"""

import base64
import binascii
import io
import re
from typing import Any

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .out_pdf import Meta
from .render import runs

LOGO = re.compile(r"^data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)$")


def _rgb(color: str) -> RGBColor:
    c = color.lstrip("#")
    return RGBColor(int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _shade(element, color: str) -> None:
    """Fond d'une cellule ou d'un paragraphe."""
    props = element.get_or_add_tcPr() if hasattr(element, "get_or_add_tcPr") else element.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color.lstrip("#"))
    props.append(shd)


def _border(paragraph, side: str, color: str, size: int = 12) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    b = OxmlElement(f"w:{side}")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), str(size))
    b.set(qn("w:space"), "4")
    b.set(qn("w:color"), color.lstrip("#"))
    borders.append(b)
    ppr.append(borders)


def _repeat_header(row) -> None:
    trpr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trpr.append(el)


def _field(paragraph, code: str) -> None:
    """Champ Word (numéro de page…), recalculé à l'ouverture."""
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = code
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)


def _write(paragraph, text: str, color: str | None = None, size: float | None = None) -> None:
    for kind, part in runs(text):
        run = paragraph.add_run(part)
        run.bold = kind == "b" or None
        run.italic = kind == "i" or None
        if kind == "c":
            run.font.name = "Consolas"
        if color:
            run.font.color.rgb = _rgb(color)
        if size:
            run.font.size = Pt(size)


def build(blocks: list[dict], meta: Meta, look: Any) -> bytes:
    L = meta.labels
    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.PORTRAIT
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(18)
    sec.top_margin = sec.bottom_margin = Mm(18)
    sec.different_first_page_header_footer = True

    normal = doc.styles["Normal"]
    normal.font.name = look.font
    normal.font.size = Pt(10)
    normal.font.color.rgb = _rgb(look.ink)
    rpr = normal.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), look.font)
    for level, size in ((1, 16), (2, 13), (3, 11)):
        st = doc.styles[f"Heading {level}"]
        st.font.name = look.font
        st.font.size = Pt(size)
        st.font.color.rgb = _rgb(look.accent_ink)
        st.font.bold = True

    props = doc.core_properties
    props.title = meta.title
    props.author = meta.author
    props.subject = meta.project
    props.comments = f"{meta.kind_label} · {meta.version}"

    # En-tête et pied de page (pas sur la couverture)
    head = sec.header.paragraphs[0]
    _write(head, f"{meta.title} · {meta.version}", look.muted, 8)
    foot = sec.footer.paragraphs[0]
    _write(foot, f"{meta.project} · {meta.app_name} · {L['page']} ", look.muted, 8)
    _field(foot, "PAGE")

    # Couverture : bandeau coloré dans un tableau d'une cellule
    cover = doc.add_table(rows=1, cols=1)
    cover.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = cover.rows[0].cells[0]
    _shade(cell._tc, look.accent if look.style == "classique" else look.bg)
    m = LOGO.match(meta.logo or "")
    if m:
        try:
            data = base64.b64decode(m.group(2), validate=True)
            cell.paragraphs[0].add_run().add_picture(io.BytesIO(data), height=Mm(11))
            cell.add_paragraph()
        except (binascii.Error, ValueError, OSError, ZeroDivisionError):  # image illisible : sans logo
            pass
    p = cell.paragraphs[-1]
    _write(p, meta.kind_label.upper(), look.text, 8.5)
    p = cell.add_paragraph()
    _write(p, meta.title, look.text, 22)
    for r in p.runs:
        r.bold = True
    p = cell.add_paragraph()
    _write(p, meta.project, look.text, 11)
    doc.add_paragraph()

    card = doc.add_table(rows=0, cols=2)
    card.style = "Table Grid"
    for k, v in (
        (L["document"], meta.title),
        (L["intervention"], meta.project),
        (L["version"], meta.version),
        (L["status"], meta.status),
        (L["date"], meta.date),
        (L["author"], meta.author),
    ):
        row = card.add_row().cells
        _shade(row[0]._tc, look.soft)
        _write(row[0].paragraphs[0], k, look.muted, 9)
        _write(row[1].paragraphs[0], v, None, 9)
        row[0].width, row[1].width = Mm(40), Mm(134)
    doc.add_paragraph()

    for b in blocks:
        t = b.get("t")
        if t == "h":
            _write(doc.add_heading("", level=min(3, max(1, int(b.get("l", 1))))), b["x"])
        elif t == "p":
            _write(doc.add_paragraph(), b["x"])
        elif t in ("ul", "ol"):
            base = "List Bullet" if t == "ul" else "List Number"
            for level, text in b.get("items", []):
                level = min(int(level), 2)
                style = base if level == 0 else f"{base} {level + 1}"
                _write(doc.add_paragraph(style=style), text)
        elif t == "quote":
            p = doc.add_paragraph()
            _shade(p._p, look.soft)
            _border(p, "left", look.accent, 18)
            _write(p, b["x"])
        elif t == "hr":
            _border(doc.add_paragraph(), "bottom", "#d1d5db", 6)
        elif t == "page":
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        elif t == "outline":
            for depth, title, status in b.get("items", []):
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Mm(5 * int(depth))
                p.paragraph_format.space_after = Pt(1)
                run = p.add_run(title)
                run.bold = int(depth) == 0
                st = p.add_run(f"  {status}")
                st.font.size = Pt(8)
                st.font.color.rgb = _rgb(look.muted)
        elif t == "table":
            _table(doc, b, look, L["empty"])
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _table(doc, b: dict, look: Any, empty: str) -> None:
    head = b.get("h", []) or [""]
    rows = b.get("r", [])
    table = doc.add_table(rows=1, cols=len(head))
    table.style = "Table Grid"
    hdr = table.rows[0]
    _repeat_header(hdr)
    for i, h in enumerate(head):
        cell = hdr.cells[i]
        _shade(cell._tc, look.head)
        _write(cell.paragraphs[0], h, look.on_head, 8.5)
        for r in cell.paragraphs[0].runs:
            r.bold = True
    if not rows:
        cells = table.add_row().cells
        merged = cells[0].merge(cells[-1]) if len(cells) > 1 else cells[0]
        _write(merged.paragraphs[0], empty, look.muted, 8.5)
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row[: len(head)]):
            _write(cells[i].paragraphs[0], str(value), None, 8.5)
    widths = b.get("w") or []
    if widths and len(widths) == len(head):
        total = sum(widths)
        for row in table.rows:
            for i, cell in enumerate(row.cells):
                cell.width = Mm(174 * widths[i] / total)
    doc.add_paragraph()
