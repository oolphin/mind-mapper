"""Fabrique un modèle PowerPoint de société fictive (« Ardent Réseaux ») pour les captures et les essais.

Le fichier ressemble à ce qu'une entreprise fournit : format 16:9, bandeau et logo sur le
masque, couverture pleine couleur, couleurs et polices du thème, dispositions nommées en
français, une diapositive d'exemple et sa miniature. Il est enregistré en .potx.

    cd api && .venv/bin/python ../docs/captures/outils/modele-societe.py /tmp/ardent-reseaux.potx

La miniature est dessinée par LibreOffice (soffice) et pdftoppm s'ils sont installés.
"""

import copy
import io
import shutil
import subprocess  # noqa: S404 - outils locaux, arguments fixes
import sys
import tempfile
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Inches, Pt

NAVY, ORANGE, SKY = "12355B", "F26B1D", "2E86C1"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NAMES = [
    "Diapositive de titre",
    "Titre et contenu",
    "En-tête de section",
    "Deux contenus",
    "Comparaison",
    "Titre seul",
    "Vide",
    "Contenu avec légende",
    "Image avec légende",
    "Titre et texte vertical",
    "Titre vertical et texte",
]


class Scratch:
    """Masque et dispositions n'acceptent pas de nouvelles formes avec python-pptx : on les dessine
    sur une diapositive de brouillon, puis on recopie leur XML là où il faut."""

    def __init__(self, prs):
        self.prs = prs
        self.slide = prs.slides.add_slide(prs.slide_layouts[6])

    def put(self, target, shape, back: bool) -> None:
        el = copy.deepcopy(shape._element)
        tree = target.shapes._spTree
        if back:  # derrière les zones de texte
            tree.insert(2, el)
        else:
            tree.append(el)

    def rect(self, target, x, y, w, h, color, back=True) -> None:
        s = self.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
        s.fill.solid()
        s.fill.fore_color.rgb = RGBColor.from_string(color)
        s.line.fill.background()
        s.shadow.inherit = False
        self.put(target, s, back)

    def text(self, target, x, y, w, h, text, size, color) -> None:
        tb = self.slide.shapes.add_textbox(x, y, w, h)
        run = tb.text_frame.paragraphs[0].add_run()
        run.text = text
        run.font.size, run.font.bold = Pt(size), True
        run.font.color.rgb = RGBColor.from_string(color)
        self.put(target, tb, back=False)

    def drop(self) -> None:
        ids = self.prs.slides._sldIdLst
        sld = ids[-1]
        self.prs.part.drop_rel(sld.rId)
        ids.remove(sld)


def white_text(placeholder):
    """Texte blanc par défaut dans une zone de la disposition (sur la couverture sombre)."""
    body = placeholder._element.find(f"{{{P}}}txBody")
    lst = body.find(f"{{{A}}}lstStyle")
    if lst is None:
        lst = etree.SubElement(body, f"{{{A}}}lstStyle")
        body.insert(1, lst)
    lvl = etree.SubElement(lst, f"{{{A}}}lvl1pPr")
    rpr = etree.SubElement(lvl, f"{{{A}}}defRPr")
    fill = etree.SubElement(rpr, f"{{{A}}}solidFill")
    etree.SubElement(fill, f"{{{A}}}srgbClr", val="FFFFFF")


def theme(prs):
    part = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(part.blob)
    scheme = root.find(f".//{{{A}}}clrScheme")
    scheme.set("name", "Ardent")
    for key, val in {
        "dk2": NAVY,
        "lt2": "EEF2F7",
        "accent1": NAVY,
        "accent2": ORANGE,
        "accent3": SKY,
        "accent4": "6C8EAD",
        "accent5": "F5A66D",
        "accent6": "3F9C6B",
    }.items():
        el = scheme.find(f"{{{A}}}{key}")
        for child in list(el):
            el.remove(child)
        etree.SubElement(el, f"{{{A}}}srgbClr", val=val)
    for kind, face in (("major", "Georgia"), ("minor", "Verdana")):
        root.find(f".//{{{A}}}fontScheme/{{{A}}}{kind}Font/{{{A}}}latin").set("typeface", face)
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def title_color(prs):
    master = prs.slide_master._element
    lvl = master.find(f".//{{{P}}}titleStyle/{{{A}}}lvl1pPr/{{{A}}}defRPr")
    for child in list(lvl):
        if child.tag.endswith("solidFill"):
            lvl.remove(child)
    fill = etree.Element(f"{{{A}}}solidFill")
    etree.SubElement(fill, f"{{{A}}}srgbClr", val=NAVY)
    lvl.insert(0, fill)


def build() -> bytes:
    prs = Presentation()
    old_w = prs.slide_width
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    k = prs.slide_width / old_w
    for holder in [prs.slide_master, *prs.slide_layouts]:
        for ph in holder.placeholders:
            xfrm = ph._element.spPr.find(f"{{{A}}}xfrm")
            if xfrm is None or xfrm.find(f"{{{A}}}off") is None:
                continue  # position héritée du masque, déjà corrigée
            ph.left, ph.width = int(ph.left * k), int(ph.width * k)
    for lay, name in zip(prs.slide_layouts, NAMES, strict=False):
        lay.name = name
    theme(prs)
    title_color(prs)
    W, H = prs.slide_width, prs.slide_height
    d = Scratch(prs)
    master = prs.slide_master
    d.rect(master, 0, 0, Inches(0.22), H, NAVY)
    d.rect(master, Inches(0.22), 0, Inches(0.06), H, ORANGE)
    d.text(master, W - Inches(2.6), H - Inches(0.55), Inches(2.2), Inches(0.4), "ARDENT ▸ RÉSEAUX", 11, NAVY)
    # Couverture : pleine couleur, filet orange, titre en blanc
    cover = prs.slide_layouts[0]
    d.rect(cover, 0, 0, W, H, NAVY)
    d.rect(cover, Inches(0.9), Inches(4.55), Inches(2.4), Inches(0.08), ORANGE)
    for ph in cover.placeholders:
        white_text(ph)
    d.text(cover, Inches(0.9), H - Inches(0.9), Inches(4), Inches(0.4), "ARDENT ▸ RÉSEAUX", 14, "FFFFFF")
    d.drop()
    sample = prs.slides.add_slide(cover)
    sample.shapes.title.text = "Titre de la présentation"
    sample.placeholders[1].text = "Sous-titre · date"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def run(*args: str) -> None:
    subprocess.run(args, check=True, capture_output=True, timeout=240)  # noqa: S603 - outils locaux, arguments fixes


def thumbnail(pptx: bytes) -> bytes | None:
    if not (shutil.which("soffice") and shutil.which("pdftoppm")):
        return None
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "modele.pptx"
        src.write_bytes(pptx)
        run("soffice", "--headless", "--convert-to", "pdf", "--outdir", tmp, str(src))
        run("pdftoppm", "-r", "24", "-png", "-f", "1", "-l", "1", str(src.with_suffix(".pdf")), f"{tmp}/t")
        img = Image.open(next(Path(tmp).glob("t-*.png"))).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        return buf.getvalue()


def as_potx(pptx: bytes, thumb: bytes | None) -> bytes:
    src = zipfile.ZipFile(io.BytesIO(pptx))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        for e in src.infolist():
            raw = src.read(e.filename)
            if e.filename == "[Content_Types].xml":
                raw = raw.replace(b"presentationml.presentation.main+xml", b"presentationml.template.main+xml")
            if e.filename == "docProps/thumbnail.jpeg":
                if thumb is None:
                    continue
                raw = thumb
            w.writestr(copy.copy(e), raw)
    return out.getvalue()


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "ardent-reseaux.potx")
    deck = build()
    target.write_bytes(as_potx(deck, thumbnail(deck)))
    print("Modèle écrit :", target)
