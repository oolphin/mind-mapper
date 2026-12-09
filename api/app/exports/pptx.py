"""Présentation de pilotage (.pptx, 16:9) faite de formes et de graphiques PowerPoint natifs.

Rien n'est une image : les graphiques se modifient dans PowerPoint (clic droit > Modifier les
données), le Gantt, la carte et la matrice des risques sont des formes qu'on peut déplacer ou
recolorer avant la séance.
"""

import base64
import binascii
import io
from typing import Any

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from . import templates
from .data import PRIORITY_COLORS, RISK_COLORS, STATUSES, Dataset, cell_text
from .figures import clip, gantt_frame, map_layout
from .themes import Look, ink_on, readable_on, resolve, soft_text
from .themes import presets as theme_presets
from .xlsx import mix, on, safe_color

W, H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.5)
FONT = "Calibri"
INK = "1F2933"
MUTED = "6B7280"
GANTT_ROWS = 22
TABLE_ROWS = 14


def rgb(color: str) -> RGBColor:
    return RGBColor.from_string(safe_color(color).lstrip("#").upper())


def _text(
    shape, text: str, size: float = 12, bold: bool = False, color: str = INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP
) -> None:
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.08)
    tf.margin_top = tf.margin_bottom = Inches(0.04)
    lines = text.split("\n")
    for i, line in enumerate(lines):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = align
        run = para.add_run()
        run.text = line
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.name = FONT
        run.font.color.rgb = rgb("#" + color.lstrip("#"))


def _box(
    slide,
    x,
    y,
    w,
    h,
    fill: str | None = None,
    line: str | None = None,
    shape=MSO_SHAPE.RECTANGLE,
    radius: float | None = None,
):
    s = slide.shapes.add_shape(shape, x, y, w, h)
    if radius is not None and shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(1)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    return s


def _label(slide, x, y, w, h, text: str, **kw):
    tb = slide.shapes.add_textbox(x, y, w, h)
    _text(tb, text, **kw)
    return tb


class Deck:
    def __init__(self, ds: Dataset):
        self.ds = ds
        # Modèle de société : on dessine sur une page logique de 13,33 × 7,5 pouces, puis chaque
        # diapositive est mise à l'échelle dans la zone libre sous le titre du modèle (_fit).
        self.tpl: templates.TemplateUse | None = ds.template
        self.frames: dict[int, tuple[int, int]] = {}
        if self.tpl:
            self.prs = templates.open_presentation(self.tpl)
            info = self.tpl.info
            self.cover_layout = templates.layout(self.prs, self.tpl.cover_layout, info.get("cover"))
            self.blank = templates.layout(self.prs, self.tpl.content_layout, info.get("content"))
        else:
            self.prs = Presentation()
            self.prs.slide_width, self.prs.slide_height = W, H
            self.blank = self.prs.slide_layouts[6]
        self.look: Look = ds.look or resolve(theme_presets()[0], safe_color(ds.accent))
        self.accent = safe_color(self.look.accent)
        self.count = 0
        self.logo = _logo(ds.logo)
        L = self.look
        # Texte du contenu (sur le fond clair du contenu) : secondaire et titres
        self.muted = L.muted
        self.title_ink = ink_on(mix(self.accent, "#000000", 0.3), L.surface)

    def background(self, s, cover: bool) -> None:
        """Pose le fond du thème : couleur unie, dégradé, bandeau ou diagonale."""
        L = self.look
        fill = s.background.fill
        if L.style == "degrade":
            fill.gradient()
            fill.gradient_angle = {"horizontal": 0, "vertical": 90, "diagonal": 45}[L.theme.direction]
            stops = fill.gradient_stops
            stops[0].color.rgb = rgb(L.bg)
            stops[0].position = 0
            stops[1].color.rgb = rgb(L.bg2)
            stops[1].position = 1.0
            return
        fill.solid()
        fill.fore_color.rgb = rgb(L.bg)
        if L.style == "bandeau":
            band = L.theme.band
            if band == "gauche":
                _box(s, 0, 0, Inches(3.0) if cover else Inches(0.28), H, fill=L.bg2)
            elif band == "haut":
                _box(s, 0, 0, W, Inches(1.15) if cover else Inches(0.14), fill=L.bg2)
            else:
                tall = Inches(2.3) if cover else Inches(0.1)
                _box(s, 0, H - tall, W, tall, fill=L.bg2)
        elif L.style == "diagonale":
            if cover:
                pts = [(W, int(H * 0.38)), (W, H), (int(W * 0.42), H)]
            else:
                pts = [(W - Inches(2.6), 0), (W, 0), (W, Inches(1.05))]
            ff = s.shapes.build_freeform(*pts[0], scale=1.0)
            ff.add_line_segments(pts[1:], close=True)
            tri = ff.convert_to_shape()
            tri.fill.solid()
            tri.fill.fore_color.rgb = rgb(L.bg2)
            tri.line.fill.background()
            tri.shadow.inherit = False

    def slide(self, title: str, subtitle: str | None = None):
        if self.tpl:
            return self._template_slide(title, subtitle)
        s = self.prs.slides.add_slide(self.blank)
        self.count += 1
        ds, L = self.ds, self.look
        if L.plain:
            _box(s, 0, 0, W, Inches(0.12), fill=self.accent)
            title_color, soft_color = self.title_ink, MUTED
        else:
            self.background(s, cover=False)
            # Le contenu (tableaux, graphiques) est posé sur un panneau clair
            _box(
                s,
                Inches(0.3),
                Inches(1.2),
                W - Inches(0.6),
                H - Inches(1.2) - Inches(0.48),
                fill=L.surface,
                shape=MSO_SHAPE.ROUNDED_RECTANGLE,
                radius=0.025,
            )
            title_color, soft_color = L.text, L.text_muted
        _label(
            s,
            MARGIN,
            Inches(0.25),
            W - 2 * MARGIN - Inches(1.6),
            Inches(0.6),
            title,
            size=24,
            bold=True,
            color=title_color,
        )
        if subtitle:
            _label(s, MARGIN, Inches(0.8), W - 2 * MARGIN, Inches(0.35), subtitle, size=11, color=soft_color)
        if self.logo:
            try:
                s.shapes.add_picture(io.BytesIO(self.logo), W - MARGIN - Inches(1.4), Inches(0.25), height=Inches(0.5))
            except Exception:  # noqa: BLE001 - logo illisible : on continue sans lui
                self.logo = None
        foot = f"{ds.app_name} · {ds.project.code} · {ds.t('deck_title')} · {ds.t('copyright')}"
        _label(s, MARGIN, H - Inches(0.4), W - 2 * MARGIN - Inches(1), Inches(0.3), foot, size=8, color=soft_color)
        _label(
            s,
            W - MARGIN - Inches(1),
            H - Inches(0.4),
            Inches(1),
            Inches(0.3),
            str(self.count),
            size=8,
            color=soft_color,
            align=PP_ALIGN.RIGHT,
        )
        return s

    def _template_slide(self, title: str, subtitle: str | None):
        """Diapositive sur la disposition du modèle : son titre, son fond, son logo, ses filets."""
        s = self.prs.slides.add_slide(self.blank)
        self.count += 1
        ph = _drop_empty_placeholders(s, keep_title=True)
        tw = self.prs.slide_width
        k = tw / W
        if ph is not None:
            ph.text = title
            left, ptop, width, height = _geometry(ph, self.prs)
            top = ptop + height
            if subtitle:
                height = int(Inches(0.32) * k)
                sub = _label(s, left, top, width or tw, height, subtitle, size=10, color=MUTED)
                sub.name = "mm-keep"
                if self.tpl.panel:  # décor chargé : le sous-titre garde un fond lisible
                    sub.fill.solid()
                    sub.fill.fore_color.rgb = rgb(self.look.surface)
                top += int(Inches(0.36) * k)
            self.frames[s.slide_id] = (int(Inches(1.15)), top + int(Inches(0.08) * k))
        else:
            ink = self.title_ink
            _label(s, MARGIN, Inches(0.25), W - 2 * MARGIN, Inches(0.6), title, size=24, bold=True, color=ink)
            if subtitle:
                _label(s, MARGIN, Inches(0.8), W - 2 * MARGIN, Inches(0.35), subtitle, size=11, color=MUTED)
            self.frames[s.slide_id] = (0, int(Inches(0.1) * k))
        if self.tpl.panel:
            _box(
                s,
                Inches(0.3),
                Inches(1.2),
                W - Inches(0.6),
                H - Inches(1.68),
                fill=self.look.surface,
                shape=MSO_SHAPE.ROUNDED_RECTANGLE,
                radius=0.025,
            )
        return s


def _geometry(ph, prs) -> tuple[int, int, int, int]:
    """Position d'une zone du modèle : la sienne, sinon celle de la disposition, sinon du masque."""
    kind = ph.placeholder_format.type
    sources = [ph]
    layout = ph.part.slide_layout
    sources += [p for p in layout.placeholders if p.placeholder_format.idx == ph.placeholder_format.idx]
    sources += [p for p in prs.slide_master.placeholders if p.placeholder_format.type == kind]
    if kind is not None and kind.name == "CENTER_TITLE":
        sources += [p for p in prs.slide_master.placeholders if p.placeholder_format.type.name == "TITLE"]
    for src in sources:
        xfrm = src._element.spPr.find(qn("a:xfrm"))  # noqa: SLF001
        if xfrm is not None and xfrm.find(qn("a:off")) is not None and xfrm.find(qn("a:ext")) is not None:
            off, ext = xfrm.find(qn("a:off")), xfrm.find(qn("a:ext"))
            return int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))
    return 0, 0, prs.slide_width, int(Inches(1.2) * prs.slide_width / W)


def _drop_empty_placeholders(slide, keep_title: bool):
    """Retire les zones du modèle que l'export ne remplit pas ; renvoie la zone de titre."""
    title = None
    for ph in list(slide.placeholders):
        kind = ph.placeholder_format.type
        name = kind.name.lower() if kind is not None else ""
        if keep_title and title is None and name in ("title", "center_title"):
            title = ph
            continue
        el = ph._element  # noqa: SLF001
        el.getparent().remove(el)
    return title


def _fit(d: Deck) -> None:
    """Met le contenu de chaque diapositive à l'échelle de la zone libre du modèle.

    Le contenu a été dessiné sur la page logique (13,33 × 7,5 pouces) entre src_top et le bas.
    Il est réduit ou agrandi d'un seul facteur, centré en largeur, posé sous le titre du modèle
    et au-dessus de son pied de page.
    """
    tw, th = d.prs.slide_width, d.prs.slide_height
    k = tw / W
    margin, bottom = int(Inches(0.35) * k), int(Inches(0.5) * k)
    for slide in d.prs.slides:
        frame = d.frames.get(slide.slide_id)
        if frame is None:
            continue
        src_top, top = frame
        src_h = H - Inches(0.45) - src_top
        avail_w, avail_h = tw - 2 * margin, th - top - bottom
        f = min(avail_w / W, avail_h / src_h)
        dx = margin + (avail_w - W * f) / 2
        for sh in slide.shapes:
            if sh.is_placeholder or sh.name == "mm-keep":
                continue
            sh.left = int(dx + sh.left * f)
            sh.top = int(top + (sh.top - src_top) * f)
            sh.width, sh.height = int(sh.width * f), int(sh.height * f)
            _scale_text(sh, f)


def _scale_text(sh, f: float) -> None:
    def frame(tf) -> None:
        for para in tf.paragraphs:
            for run in para.runs:
                if run.font.size:
                    run.font.size = Pt(max(5, round(run.font.size.pt * f, 1)))

    if sh.has_text_frame:
        frame(sh.text_frame)
    if getattr(sh, "has_table", False) and sh.has_table:
        tbl = sh.table
        for col in tbl.columns:
            col.width = int(col.width * f)
        for row in tbl.rows:
            row.height = int(row.height * f)
            for cell in row.cells:
                frame(cell.text_frame)


def _fonts(prs, font: str | None) -> None:
    """Applique la police du thème à tout le texte (formes, tableaux, graphiques)."""

    def frame(tf) -> None:
        for para in tf.paragraphs:
            for run in para.runs:
                run.font.name = font

    def walk(shapes) -> None:
        for sh in shapes:
            if sh.shape_type is not None and sh.shape_type == 6:  # groupe
                walk(sh.shapes)
                continue
            if sh.has_text_frame:
                frame(sh.text_frame)
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        frame(cell.text_frame)
            if getattr(sh, "has_chart", False) and sh.has_chart and font:
                sh.chart.font.name = font

    for slide in prs.slides:
        walk(slide.shapes)


def _logo(value: str | None) -> bytes | None:
    if not value or not value.startswith("data:image/") or ";base64," not in value:
        return None
    if value.startswith("data:image/svg"):
        return None  # PowerPoint n'accepte pas de SVG par cette voie
    try:
        return base64.b64decode(value.split(",", 1)[1], validate=True)
    except (binascii.Error, ValueError):
        return None


def build(ds: Dataset) -> bytes:
    d = Deck(ds)
    _cover(d)
    _summary(d)
    _phases(d)
    _people(d)
    _gantt(d)
    _attention(d)
    _acceptance(d)
    if ds.costs:
        _costs(d)
    _risks(d)
    _map(d)
    _tasks(d)
    _decisions(d)
    if d.tpl:
        _fit(d)
        # Polices du thème du modèle : aucune police imposée dans le texte
        _fonts(d.prs, None)
    elif d.look.font != FONT:
        _fonts(d.prs, d.look.font)
    out = io.BytesIO()
    d.prs.core_properties.title = f"{ds.project.code} · {ds.project.title}"
    d.prs.core_properties.subject = ds.t("deck_title")
    d.prs.core_properties.author = ds.app_name
    d.prs.core_properties.comments = ds.t("copyright")
    d.prs.save(out)
    return out.getvalue()


# --- Diapositives ----------------------------------------------------------------------------


def _cover_template(d: Deck) -> None:
    """Couverture sur la disposition de titre du modèle."""
    ds, t = d.ds, d.ds.t
    s = d.prs.slides.add_slide(d.cover_layout)
    d.count += 1
    title = None
    sub = None
    for ph in list(s.placeholders):
        kind = ph.placeholder_format.type
        name = kind.name.lower() if kind is not None else ""
        if title is None and name in ("title", "center_title"):
            title = ph
        elif sub is None and name in ("subtitle", "body", "object"):
            sub = ph
        else:
            el = ph._element  # noqa: SLF001
            el.getparent().remove(el)
    when = ds.now.astimezone(ds.tz).strftime("%d/%m/%Y %H:%M")
    lines = [f"{ds.project.code} · {ds.kind_label}", t("generated", date=when, zone=ds.zone_name), ds.scope_text()]
    if ds.leads:
        lines.append(", ".join(ds.leads))
    if title is not None:
        title.text = ds.project.title
    if sub is not None:
        sub.text = "\n".join(lines)
        for i, para in enumerate(sub.text_frame.paragraphs):
            for run in para.runs:
                run.font.size = Pt(20 if i == 0 else 14)
    if title is None or sub is None:
        # Pas de zone prévue : on écrit sur la page logique, mise à l'échelle comme le reste
        y = Inches(2.0)
        if title is None:
            name = ds.project.title
            _label(s, Inches(0.8), y, Inches(11.5), Inches(1.4), name, size=36, bold=True, color=d.title_ink)
            y += Inches(1.6)
        if sub is None:
            _label(s, Inches(0.8), y, Inches(11.5), Inches(1.6), "\n".join(lines), size=14, color=INK)
        d.frames[s.slide_id] = (0, int(Inches(0.1) * d.prs.slide_width / W))


def _cover(d: Deck) -> None:
    if d.tpl:
        return _cover_template(d)
    ds, t, L = d.ds, d.ds.t, d.look
    s = d.prs.slides.add_slide(d.blank)
    d.count += 1
    x, width, title_w = Inches(0.8), Inches(11.5), Inches(11.5)
    if L.style == "classique":
        _box(s, 0, 0, W, H, fill=d.accent)
        low = mix(d.accent, "#000000", 0.25)
        _box(s, 0, Inches(5.2), W, Inches(2.3), fill=low)
        fg = readable_on([d.accent])
        lower = readable_on([low])
        lower_soft = soft_text(lower, [low])
    else:
        d.background(s, cover=True)
        fg = lower = L.text
        lower_soft = L.text_muted
        if L.style == "bandeau" and L.theme.band == "gauche":
            x = Inches(3.6)
            width = title_w = W - x - Inches(0.6)
        elif L.style == "bandeau" and L.theme.band == "bas":
            # Le bas de la couverture est dans la couleur du bandeau
            lower = readable_on([L.bg2])
            lower_soft = soft_text(lower, [L.bg2])
        elif L.style == "diagonale":
            title_w, width = Inches(10.2), Inches(5.4)
    _label(
        s,
        x,
        Inches(1.4),
        title_w,
        Inches(0.5),
        f"{t('deck_title')} · {ds.app_name}".upper(),
        size=14,
        bold=True,
        color=fg,
    )
    _label(s, x, Inches(2.0), title_w, Inches(1.6), ds.project.title, size=40, bold=True, color=fg)
    _label(s, x, Inches(3.6), title_w, Inches(0.5), f"{ds.project.code} · {ds.kind_label}", size=18, color=fg)
    when = ds.now.astimezone(ds.tz).strftime("%d/%m/%Y %H:%M")
    _label(s, x, Inches(5.55), width, Inches(0.4), t("generated", date=when, zone=ds.zone_name), size=14, color=lower)
    _label(s, x, Inches(6.0), width, Inches(0.4), ds.scope_text(), size=12, color=lower_soft)
    leads = ", ".join(ds.leads)
    if leads:
        _label(s, x, Inches(6.4), width, Inches(0.4), leads, size=12, color=lower_soft)
    if d.logo:
        try:
            pic = s.shapes.add_picture(io.BytesIO(d.logo), x, Inches(0.5), height=Inches(0.7))
            pic.line.fill.background()
        except Exception:  # noqa: BLE001
            d.logo = None


def _summary(d: Deck) -> None:
    ds, t, k = d.ds, d.ds.t, d.ds.kpi
    s = d.slide(t("s_summary"), ds.scope_text())
    tiles = [
        (t("k_progress"), f"{k['pct']} %", False),
        (t("k_tasks"), str(k["tasks"]), False),
        (t("k_done"), str(k["done"]), False),
        (t("k_blocked"), str(k["blocked"]), k["blocked"] > 0),
        (t("k_late"), str(k["late"]), k["late"] > 0),
        (t("k_items"), f"{k['items_done']}/{k['items_total']}", False),
    ]
    tw = (W - 2 * MARGIN - Inches(0.15) * 5) / 6
    soft = d.look.soft
    for i, (label, value, hot) in enumerate(tiles):
        x = MARGIN + i * (tw + Inches(0.15))
        _box(s, x, Inches(1.3), tw, Inches(1.25), fill=soft, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.08)
        _label(
            s,
            x + Inches(0.1),
            Inches(1.35),
            tw - Inches(0.2),
            Inches(0.3),
            label.upper(),
            size=10,
            bold=True,
            color=d.muted,
        )
        _label(
            s,
            x + Inches(0.1),
            Inches(1.65),
            tw - Inches(0.2),
            Inches(0.8),
            value,
            size=32,
            bold=True,
            color="#B91C1C" if hot else d.title_ink,
        )
    # Anneau des statuts
    data = CategoryChartData()
    data.categories = [ds.status_label(st) for st in STATUSES]
    data.add_series(t("t_tasks"), [k["by_status"][st] for st in STATUSES])
    gf = s.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, MARGIN, Inches(2.8), Inches(5.2), Inches(4.1), data)
    chart = gf.chart
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.RIGHT
    chart.legend.include_in_layout = False
    chart.legend.font.size = Pt(11)
    plot = chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.font.size = Pt(11)
    plot.data_labels.font.bold = True
    plot.data_labels.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for i, st in enumerate(STATUSES):
        pt = plot.series[0].points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = rgb(ds.status_color(st))
    # Dates et repères
    facts = [
        (t("k_window"), " → ".join(x for x in (ds.fmt(k["window_start"]), ds.fmt(k["window_end"])) if x) or "—"),
        (t("k_end"), ds.fmt(k["end"]) or "—"),
        (t("k_rollback"), ds.fmt(k["no_return"]) or "—"),
        (t("k_overrun"), f"{k['overrun_min'] / 60:.1f} h" if k["overrun_min"] else "—"),
        (t("k_critical"), str(k["critical"])),
        (t("k_keypoints"), str(k["keypoints"])),
        (t("k_risks"), str(k["risks_open"])),
        (t("k_load"), f"{k['hours']} h"),
    ]
    tbl = s.shapes.add_table(len(facts), 2, Inches(6.2), Inches(2.95), Inches(6.6), Inches(0.42) * len(facts)).table
    tbl.columns[0].width = Inches(2.8)
    tbl.columns[1].width = Inches(3.8)
    for i, (label, value) in enumerate(facts):
        _cell(tbl.cell(i, 0), label, size=12, color=d.muted, fill="#FFFFFF" if i % 2 else "#F9FAFB")
        hot = label == t("k_overrun") and k["overrun_min"]
        _cell(
            tbl.cell(i, 1),
            value,
            size=12,
            bold=bool(hot),
            color="#B91C1C" if hot else INK,
            fill="#FFFFFF" if i % 2 else "#F9FAFB",
        )


def _cell(
    cell,
    text: str,
    size: float = 10,
    bold: bool = False,
    color: str = INK,
    fill: str | None = None,
    align=PP_ALIGN.LEFT,
) -> None:
    cell.text = ""
    tf = cell.text_frame
    tf.word_wrap = True
    para = tf.paragraphs[0]
    para.alignment = align
    run = para.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = FONT
    run.font.color.rgb = rgb("#" + color.lstrip("#"))
    cell.margin_left = cell.margin_right = Inches(0.06)
    cell.margin_top = cell.margin_bottom = Inches(0.03)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    if fill:
        cell.fill.solid()
        cell.fill.fore_color.rgb = rgb(fill)


def _table(
    d: Deck,
    slide,
    heads: list[str],
    rows: list[list[Any]],
    x,
    y,
    w,
    widths: list[float] | None = None,
    size: float = 10,
):
    """rows : liste de cellules, chacune texte ou (texte, couleur de fond)."""
    head_fill = mix(d.accent, "#000000", 0.2)
    shape = slide.shapes.add_table(len(rows) + 1, len(heads), x, y, w, Inches(0.36) * (len(rows) + 1))
    tbl = shape.table
    if widths:
        total = sum(widths)
        for j, wj in enumerate(widths):
            tbl.columns[j].width = Emu(int(w * wj / total))
    for j, h in enumerate(heads):
        _cell(tbl.cell(0, j), h, size=size, bold=True, color=on(head_fill), fill=head_fill)
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            fill = "#FFFFFF" if i % 2 else "#F9FAFB"
            if isinstance(v, tuple):
                # (texte, fond) en gras, ou (texte, fond, gras)
                text, bg, *rest = v
                bold = rest[0] if rest else True
                _cell(tbl.cell(i, j), text, size=size, bold=bold, color=on(bg), fill=bg)
            else:
                _cell(tbl.cell(i, j), str(v), size=size, fill=fill)
    return tbl


def _phases(d: Deck) -> None:
    ds, t = d.ds, d.ds.t
    if not ds.by_phase:
        return
    s = d.slide(f"{t('s_progress')} · {t('t_phase')}", ds.scope_text())
    data = CategoryChartData()
    data.categories = [clip(g.label, 30) for g in ds.by_phase]
    for st in STATUSES:
        data.add_series(ds.status_label(st), [g.by_status[st] for g in ds.by_phase])
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED, MARGIN, Inches(1.3), Inches(7.2), Inches(5.6), data)
    ch = gf.chart
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    ch.category_axis.reverse_order = True
    ch.category_axis.tick_labels.font.size = Pt(11)
    ch.value_axis.tick_labels.font.size = Pt(10)
    ch.value_axis.has_major_gridlines = True
    ch.plots[0].gap_width = 60
    for i, st in enumerate(STATUSES):
        ser = ch.plots[0].series[i]
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = rgb(ds.status_color(st))
    rows = []
    for g in ds.by_phase:
        rows.append(
            [clip(g.label, 28), str(g.tasks), f"{g.pct} %", str(g.late) if g.late else "", f"{g.minutes / 60:.1f}"]
        )
    _table(
        d,
        s,
        [t("t_phase"), t("t_tasks"), t("k_progress"), t("k_late"), t("t_hours")],
        rows[:13],
        Inches(7.9),
        Inches(1.4),
        Inches(4.9),
        [3.2, 1, 1.3, 1.1, 1.1],
        size=11,
    )


def _people(d: Deck) -> None:
    ds, t = d.ds, d.ds.t
    groups = ds.by_person[:14]
    if not groups:
        return
    s = d.slide(f"{t('k_load')} · {t('s_person')}", ds.scope_text())
    data = CategoryChartData()
    data.categories = [clip(g.label, 24) for g in groups]
    data.add_series(t("t_hours"), [round(g.minutes / 60, 1) for g in groups])
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, MARGIN, Inches(1.3), Inches(6.4), Inches(5.6), data)
    ch = gf.chart
    ch.has_legend = False
    ch.category_axis.reverse_order = True
    ch.category_axis.tick_labels.font.size = Pt(11)
    ch.value_axis.has_major_gridlines = True
    plot = ch.plots[0]
    plot.gap_width = 50
    plot.has_data_labels = True
    plot.data_labels.font.size = Pt(10)
    plot.data_labels.number_format = "0.0"
    plot.data_labels.number_format_is_linked = False
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    plot.series[0].format.fill.solid()
    plot.series[0].format.fill.fore_color.rgb = rgb(d.accent)
    rows = []
    for g in groups:
        rows.append(
            [
                clip(g.label, 24),
                str(g.tasks),
                str(g.by_status["termine"]),
                str(g.by_status["en_cours"]),
                (str(g.by_status["bloque"]), "#DC2626") if g.by_status["bloque"] else "",
                f"{g.done_pct} %",
            ]
        )
    _table(
        d,
        s,
        [
            t("t_person"),
            t("t_tasks"),
            ds.status_label("termine"),
            ds.status_label("en_cours"),
            ds.status_label("bloque"),
            t("t_pct_done"),
        ],
        rows,
        Inches(7.1),
        Inches(1.4),
        Inches(5.7),
        [3, 1, 1.2, 1.2, 1.1, 1.2],
        size=10,
    )


def _gantt(d: Deck) -> None:
    ds, t = d.ds, d.ds.t
    frame = gantt_frame(ds)
    if frame is None:
        return
    rows = frame.rows
    pages = [rows[i : i + GANTT_ROWS] for i in range(0, len(rows), GANTT_ROWS)][:8]
    label_w = Inches(3.6)
    x0 = MARGIN + label_w
    chart_w = W - MARGIN - x0
    for n, part in enumerate(pages, start=1):
        title = t("s_gantt") + (f" ({n}/{len(pages)})" if len(pages) > 1 else "")
        s = d.slide(title, t("gantt_note"))
        top = Inches(1.55)
        row_h = Inches(0.235)
        height = row_h * len(part)
        k = ds.kpi
        if k.get("window_start") and k.get("window_end"):
            a, b = max(k["window_start"], frame.lo), min(k["window_end"], frame.hi)
            if b > a:
                xa = x0 + int(chart_w * frame.x(a, 1))
                xb = x0 + int(chart_w * frame.x(b, 1))
                _box(s, xa, top - Inches(0.05), xb - xa, height + Inches(0.1), fill=mix(d.accent, "#ffffff", 0.88))
                _label(s, xa, top - Inches(0.42), Inches(1.5), Inches(0.25), t("t_window"), size=8, color=d.muted)
        for when, text in frame.ticks[:: max(1, len(frame.ticks) // 14)]:
            x = x0 + int(chart_w * frame.x(when, 1))
            ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x, top - Inches(0.08), x, top + height)
            ln.line.color.rgb = rgb("#E5E7EB")
            ln.line.width = Pt(0.75)
            _label(s, x - Inches(0.05), top - Inches(0.3), Inches(0.9), Inches(0.22), text, size=8, color=d.muted)
        for i, r in enumerate(part):
            y = top + row_h * i
            indent = Inches(0.12) * min(r.depth, 6)
            if r.color:
                _box(
                    s,
                    MARGIN - Inches(0.1),
                    y + Inches(0.03),
                    Inches(0.05),
                    row_h - Inches(0.06),
                    fill=safe_color(r.color),
                )
            _label(
                s,
                MARGIN + indent,
                y - Inches(0.03),
                label_w - indent,
                row_h,
                f"{r.wbs}  {clip(r.title, 40)}",
                size=9,
                bold=not r.leaf,
            )
            xa = x0 + int(chart_w * frame.x(r.start, 1))
            xb = x0 + int(chart_w * frame.x(r.end, 1))
            if r.kind == "jalon" or xb - xa < Inches(0.03):
                m = _box(
                    s,
                    xa - Inches(0.08),
                    y + Inches(0.04),
                    Inches(0.16),
                    Inches(0.16),
                    fill="#DC2626" if r.critical else "#111827",
                    shape=MSO_SHAPE.DIAMOND,
                )
                m.name = r.title
                continue
            if not r.leaf:
                _box(s, xa, y + Inches(0.09), max(xb - xa, Inches(0.03)), Inches(0.07), fill="#475569")
                continue
            color = safe_color(ds.status_color(r.status))
            bar = _box(
                s,
                xa,
                y + Inches(0.04),
                max(xb - xa, Inches(0.04)),
                row_h - Inches(0.08),
                fill=mix(color, "#ffffff", 0.55),
                line="#DC2626" if r.critical else color,
            )
            bar.name = r.title
            if r.critical:
                bar.line.width = Pt(1.75)
            if r.pct:
                _box(
                    s,
                    xa,
                    y + Inches(0.04),
                    max(int((xb - xa) * r.pct / 100), Inches(0.02)),
                    row_h - Inches(0.08),
                    fill=color,
                )
        if frame.lo <= ds.now <= frame.hi:
            x = x0 + int(chart_w * frame.x(ds.now, 1))
            ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x, top - Inches(0.08), x, top + height)
            ln.line.color.rgb = rgb("#DC2626")
            ln.line.width = Pt(1.25)
            _label(s, x + Inches(0.03), top + height, Inches(1.2), Inches(0.22), t("t_today"), size=8, color="#DC2626")


def _attention(d: Deck) -> None:
    ds, t = d.ds, d.ds.t
    alerts = ds.alerts
    if not alerts:
        s = d.slide(t("s_attention"), ds.scope_text())
        _label(s, MARGIN, Inches(1.5), Inches(10), Inches(0.5), t("t_empty"), size=16, color=d.muted)
        return
    pages = [alerts[i : i + 10] for i in range(0, min(len(alerts), 30), 10)]
    for n, part in enumerate(pages, start=1):
        title = t("s_attention") + (f" ({n}/{len(pages)})" if len(pages) > 1 else "")
        s = d.slide(title, ds.scope_text())
        rows = []
        for r, why in part:
            color = safe_color(ds.status_color(r.status))
            rows.append(
                [
                    r.wbs,
                    clip(r.title, 60),
                    clip(r.phase or "", 26),
                    (ds.status_label(r.status), color),
                    ds.fmt(r.due),
                    f"{r.late_days:.1f}" if r.late else "",
                    clip(", ".join(r.assignees), 34),
                    " · ".join(why),
                ]
            )
        _table(
            d,
            s,
            [
                t("c_wbs"),
                t("c_title"),
                t("c_phase"),
                t("c_status"),
                t("c_due"),
                t("c_late_days"),
                t("c_assignees"),
                t("t_reason"),
            ],
            rows,
            MARGIN,
            Inches(1.35),
            W - 2 * MARGIN,
            [0.7, 3, 1.6, 1.1, 1.4, 0.8, 2, 2.8],
            size=10,
        )


ACC_COLORS = {"a_recetter": "#b45309", "valide": "#15803d", "reserves": "#a16207", "refuse": "#b91c1c"}


def _acceptance(d: Deck) -> None:
    """Procès-verbal de recette, 12 lignes par diapositive (rien si aucune recette)."""
    ds, t = d.ds, d.ds.t
    items = ds.acceptance["items"]
    if not items:
        return
    pages = [items[i : i + 12] for i in range(0, min(len(items), 36), 12)]
    for n, part in enumerate(pages, start=1):
        title = t("s_acceptance") + (f" ({n}/{len(pages)})" if len(pages) > 1 else "")
        s = d.slide(title, t("acc_counts", **ds.acceptance["counts"]))
        rows = []
        for it in part:
            opened = sum(1 for r in it["reserves"] if not r["lifted_at"])
            state = t("acc_" + it["state"]) + (f" · {t('acc_open', n=opened)}" if opened else "")
            rows.append(
                [
                    clip(it["scope"] or t("acc_whole"), 50),
                    (state, ACC_COLORS.get(it["state"], "#6b7280")),
                    clip(", ".join(it["validators"]) or t("acc_validators_default"), 34),
                    clip(it["decided_by"] or "", 24),
                    clip(it["decision_comment"] or it["request_note"] or "", 90),
                ]
            )
        _table(
            d,
            s,
            [t("acc_scope"), t("acc_state"), t("acc_validators"), t("acc_decided"), t("acc_comment")],
            rows,
            MARGIN,
            Inches(1.35),
            W - 2 * MARGIN,
            [3, 2.2, 2, 1.6, 4],
            size=10,
        )


def _costs(d: Deck) -> None:
    """Module Coûts : prévu et réel par phase en graphique, chiffres clés en tableau."""
    from ..costs import fmt

    ds, t = d.ds, d.ds.t
    c = ds.costs
    tot = c["totals"]
    cur = c["currency"]
    s = d.slide(t("s_costs"), t("co_note", cur=cur))
    phases = c["phases"][:12]
    if phases:
        data = CategoryChartData()
        data.categories = [clip(p["title"], 26) for p in phases]
        data.add_series(t("co_planned"), [p["planned"] for p in phases])
        data.add_series(t("co_actual"), [p["actual"] for p in phases])
        gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, MARGIN, Inches(1.3), Inches(7.2), Inches(5.6), data)
        ch = gf.chart
        ch.has_legend = True
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
        ch.category_axis.reverse_order = True
        ch.category_axis.tick_labels.font.size = Pt(11)
        ch.value_axis.has_major_gridlines = True
        ch.plots[0].gap_width = 60
        for i, color in enumerate((mix(d.accent, "#ffffff", 0.45), d.accent)):
            ser = ch.plots[0].series[i]
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = rgb(color)
    rows = [
        [t("co_budget"), fmt(tot["budget"], cur, ds.lang) if tot["budget"] is not None else "—"],
        [t("co_planned"), fmt(tot["planned"], cur, ds.lang)],
        [t("co_actual"), fmt(tot["actual"], cur, ds.lang)],
        [t("co_forecast"), fmt(tot["forecast"], cur, ds.lang)],
        [t("co_variance"), fmt(tot["variance"], cur, ds.lang)],
    ]
    if tot["consumed_pct"] is not None:
        rows.append([t("co_consumed"), f"{tot['consumed_pct']} %"])
    rows.append([t("co_state"), t("co_state_" + tot["state"])])
    _table(d, s, [t("s_costs"), ""], rows, Inches(7.9), Inches(1.4), Inches(4.9), [2.6, 2.3], size=12)


def _risks(d: Deck) -> None:
    ds, t = d.ds, d.ds.t
    s = d.slide(t("s_risks"))
    if not ds.risks:
        _label(s, MARGIN, Inches(1.5), Inches(11), Inches(0.5), t("r_none"), size=16, color=d.muted)
        return
    cell = Inches(0.78)
    x0, y0 = MARGIN + Inches(0.5), Inches(1.4)
    for pv in range(1, 6):
        for iv in range(1, 6):
            score = pv * iv
            level = 3 if score >= 15 else 2 if score >= 10 else 1 if score >= 5 else 0
            x = x0 + (iv - 1) * cell
            y = y0 + (5 - pv) * cell
            box = _box(
                s,
                x,
                y,
                cell - Inches(0.04),
                cell - Inches(0.04),
                fill=mix(RISK_COLORS[level], "#ffffff", 0.5),
                shape=MSO_SHAPE.ROUNDED_RECTANGLE,
                radius=0.1,
            )
            n = sum(1 for r in ds.risks if r["p"] == pv and r["i"] == iv and r["state"] != "clos")
            if n:
                _text(box, str(n), size=18, bold=True, color="#111827", align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    for i in range(1, 6):
        _label(
            s,
            x0 + (i - 1) * cell,
            y0 + 5 * cell,
            cell,
            Inches(0.3),
            str(i),
            size=10,
            color=d.muted,
            align=PP_ALIGN.CENTER,
        )
        _label(
            s,
            x0 - Inches(0.35),
            y0 + (5 - i) * cell + Inches(0.25),
            Inches(0.3),
            Inches(0.3),
            str(i),
            size=10,
            color=d.muted,
            align=PP_ALIGN.CENTER,
        )
    _label(
        s,
        x0,
        y0 + 5 * cell + Inches(0.3),
        5 * cell,
        Inches(0.3),
        f"{t('r_impact')} →",
        size=11,
        bold=True,
        align=PP_ALIGN.CENTER,
    )
    tb = _label(
        s,
        x0 - Inches(1.35),
        y0 + 2.3 * cell,
        Inches(2),
        Inches(0.3),
        f"{t('r_proba')} →",
        size=11,
        bold=True,
        align=PP_ALIGN.CENTER,
    )
    tb.rotation = -90
    rows = []
    for r in ds.risks[:11]:
        color = RISK_COLORS[r["level"]]
        rows.append(
            [
                clip(r["title"], 46),
                t("r_" + r["state"]),
                f"{r['p']}×{r['i']}",
                (t(f"r_lvl{r['level']}"), color),
                clip(r["owner"] or "", 20),
                clip(r["notes"] or "", 70),
            ]
        )
    _table(
        d,
        s,
        [t("r_title"), t("r_state"), "P×I", t("r_level"), t("r_owner"), t("r_notes")],
        rows,
        Inches(5.0),
        Inches(1.35),
        W - MARGIN - Inches(5.0),
        [3, 1.4, 0.7, 1, 1.4, 3.2],
        size=9,
    )


def _map(d: Deck) -> None:
    ds, t = d.ds, d.ds.t
    pos = map_layout(ds)
    if not pos or len(pos) > 160:
        return
    s = d.slide(t("s_map"), t("map_note"))
    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    x0, y0 = min(xs), min(ys)
    wv = max(p[0] + p[2] for p in pos.values()) - x0
    hv = max(p[1] + p[3] for p in pos.values()) - y0
    area_w, area_h = W - 2 * MARGIN, H - Inches(1.3) - Inches(0.5)
    scale = min(area_w / wv, area_h / hv, Inches(1) / 90)
    ox = MARGIN + (area_w - wv * scale) / 2
    oy = Inches(1.25) + (area_h - hv * scale) / 2

    def place(nid):
        x, y, w, h = pos[nid]
        return int(ox + (x - x0) * scale), int(oy + (y - y0) * scale), int(w * scale), int(h * scale)

    shapes = {}
    by_id = {r.id: r for r in ds.rows}
    font = max(6, min(12, 11 * scale / (Inches(1) / 90)))
    for nid in pos:
        r = by_id[nid]
        x, y, w, h = place(nid)
        color = safe_color(ds.status_color(r.state))
        fill = mix(d.accent, "#ffffff", 0.82) if r.kind == "phase" else "#ffffff"
        if r.color:
            fill = mix(safe_color(r.color), "#ffffff", 0.8 if r.own_color else 0.9)
        box = _box(s, x, y, w, h, fill=fill, line=color, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.18)
        box.line.width = Pt(2 if r.critical and r.leaf else 1.25)
        box.name = r.title
        _text(
            box,
            f"{clip(r.title, 34)}\n{ds.status_label(r.state)} · {r.pct} %",
            size=font,
            bold=r.kind == "phase" or not r.leaf,
            anchor=MSO_ANCHOR.MIDDLE,
        )
        para = box.text_frame.paragraphs[1]
        for run in para.runs:
            run.font.size = Pt(max(5, font - 2))
            run.font.bold = False
            run.font.color.rgb = rgb("#4B5563")
        shapes[nid] = box
    for a, b, kind in ds.links:
        if a not in shapes or b not in shapes:
            continue
        ax, ay, aw, ah = place(a)
        bx, by, bw, bh = place(b)
        if kind == "tree":
            c = s.shapes.add_connector(MSO_CONNECTOR.CURVE, ax + aw, ay + ah // 2, bx, by + bh // 2)
            c.begin_connect(shapes[a], 3)
            c.end_connect(shapes[b], 1)
            c.line.color.rgb = rgb("#94A3B8")
            c.line.width = Pt(1.25)
        else:
            c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, ax + aw // 2, ay + ah, bx + bw // 2, by)
            c.line.color.rgb = rgb("#F59E0B")
            c.line.width = Pt(1.25)
            c.line.dash_style = 4  # tirets


def _tasks(d: Deck) -> None:
    ds, t = d.ds, d.ds.t
    cols = [c for c in ds.columns if c != "description"][:9]
    if "title" not in cols:
        cols = ["title", *cols[:8]]
    widths = {"title": 3.4, "phase": 1.6, "assignees": 1.8, "teams": 1.4, "parent": 1.6, "priority": 1.4}
    rows_all = ds.rows
    pages = [rows_all[i : i + TABLE_ROWS] for i in range(0, min(len(rows_all), TABLE_ROWS * 10), TABLE_ROWS)]
    for n, part in enumerate(pages, start=1):
        title = t("s_tasks") + (f" ({n}/{len(pages)})" if len(pages) > 1 else "")
        s = d.slide(title, ds.scope_text())
        rows = []
        for r in part:
            line = []
            for c in cols:
                if c == "status":
                    line.append((ds.status_label(r.status), safe_color(ds.status_color(r.status))))
                elif c == "priority" and r.priority:
                    line.append((ds.priority_label(r.priority), PRIORITY_COLORS[r.priority]))
                elif c == "title":
                    text = ("  " * min(r.depth, 6)) + clip(r.title, 58 - 2 * min(r.depth, 6))
                    if r.color:
                        tint = mix(safe_color(r.color), "#ffffff", 0.78 if r.own_color else 0.88)
                        line.append((text, tint, not r.leaf))
                    else:
                        line.append(text)
                elif c == "color" and r.color:
                    line.append((r.color, safe_color(r.color)))
                else:
                    line.append(clip(cell_text(ds, r, c), 40))
            rows.append(line)
        _table(
            d,
            s,
            [t(f"c_{c}") for c in cols],
            rows,
            MARGIN,
            Inches(1.3),
            W - 2 * MARGIN,
            [widths.get(c, 1.0) for c in cols],
            size=9,
        )
    if len(rows_all) > TABLE_ROWS * 10:
        s = d.prs.slides[-1]
        _label(
            s,
            MARGIN,
            H - Inches(0.75),
            Inches(8),
            Inches(0.3),
            t("t_more", n=len(rows_all) - TABLE_ROWS * 10),
            size=9,
            color=d.muted,
        )


def _decisions(d: Deck) -> None:
    t = d.ds.t
    s = d.slide(t("s_decisions"), t("decisions_hint"))
    rows = [[str(i), "", "", ""] for i in range(1, 8)]
    tbl = _table(
        d,
        s,
        ["#", t("t_decision"), t("t_owner"), t("t_deadline")],
        rows,
        MARGIN,
        Inches(1.4),
        W - 2 * MARGIN,
        [0.5, 7, 2.5, 2],
        size=12,
    )
    for i in range(1, 8):
        tbl.rows[i].height = Inches(0.6)
