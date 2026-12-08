"""Modèles PowerPoint de société (.potx, .pptx) : contrôle à l'import et préparation à l'export.

À l'import, le fichier est vérifié avant tout usage : taille, archive zip saine (pas de chemin
qui sort de l'archive, pas de bombe de décompression), XML sans DOCTYPE ni entité, pas de
macro, d'ActiveX ni de contenu lié à l'extérieur autre qu'un lien hypertexte, puis ouverture
par python-pptx. On en retient le format des diapositives, les dispositions, les couleurs et
les polices du thème, et la miniature si le fichier en contient une.

À l'export, les diapositives d'exemple du modèle sont retirées : on garde les masques et les
dispositions, sur lesquels la présentation est construite (voir pptx.py).
"""

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from typing import Any

from defusedxml import ElementTree

MAX_BYTES = 20 * 1024 * 1024
MAX_ENTRIES = 3000
MAX_UNPACKED = 200 * 1024 * 1024
MAX_RATIO = 250
MAX_THUMB = 1024 * 1024

PRESENTATION = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
MAIN_TYPES = {
    PRESENTATION,
    "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
    "application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml",
}
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
    "r": "http://schemas.openxmlformats.org/package/2006/relationships",
}
HYPERLINK = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
SCHEME = ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6")
EMU_PER_INCH = 914400


class TemplateError(ValueError):
    """Fichier refusé : le message dit pourquoi, en français (traduit par i18n)."""


@dataclass
class Inspected:
    content: bytes
    sha256: str
    info: dict[str, Any]
    thumbnail: bytes | None


def _zip(data: bytes) -> zipfile.ZipFile:
    if len(data) > MAX_BYTES:
        raise TemplateError("Modèle trop volumineux (20 Mo au maximum)")
    if not data.startswith(b"PK"):
        raise TemplateError("Ce fichier n'est pas un modèle PowerPoint (.potx ou .pptx)")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise TemplateError("Ce fichier n'est pas un modèle PowerPoint (.potx ou .pptx)") from None
    entries = z.infolist()
    if len(entries) > MAX_ENTRIES:
        raise TemplateError("Modèle refusé : archive anormale")
    total = 0
    for e in entries:
        name = e.filename
        if name.startswith(("/", "\\")) or ".." in name.split("/") or "\\" in name or ":" in name:
            raise TemplateError("Modèle refusé : archive anormale")
        total += e.file_size
        if total > MAX_UNPACKED or (e.file_size > 1024 * 1024 and e.file_size > MAX_RATIO * max(e.compress_size, 1)):
            raise TemplateError("Modèle refusé : archive anormale")
    return z


def _xml(z: zipfile.ZipFile, name: str):
    raw = z.read(name)
    head = raw[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in raw.upper():
        raise TemplateError("Modèle refusé : contenu XML non autorisé")
    return ElementTree.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)


def _check_parts(z: zipfile.ZipFile) -> str:
    """Contrôle des parties et des liens ; renvoie le nom de la partie principale."""
    names = z.namelist()
    if "[Content_Types].xml" not in names:
        raise TemplateError("Ce fichier n'est pas un modèle PowerPoint (.potx ou .pptx)")
    lower = [n.lower() for n in names]
    bad = ("vbaproject.bin", "vbadata.xml")
    if any(n.endswith(bad) or "/activex/" in n or (n.endswith(".bin") and "printersettings" not in n) for n in lower):
        raise TemplateError("Modèle refusé : il contient des macros ou des contrôles ActiveX")
    ct = _xml(z, "[Content_Types].xml")
    main = None
    for el in ct:
        kind = (el.get("ContentType") or "").lower()
        if "macroenabled" in kind or "vba" in kind or "activex" in kind:
            raise TemplateError("Modèle refusé : il contient des macros ou des contrôles ActiveX")
        if el.get("ContentType") in MAIN_TYPES and el.get("PartName"):
            main = el.get("PartName").lstrip("/")
    if not main or main not in names:
        raise TemplateError("Ce fichier n'est pas un modèle PowerPoint (.potx ou .pptx)")
    for n in names:
        if not n.endswith(".rels"):
            continue
        for rel in _xml(z, n):
            if rel.get("TargetMode") == "External" and rel.get("Type") != HYPERLINK:
                raise TemplateError("Modèle refusé : il charge du contenu à l'extérieur du fichier")
    for n in names:
        if n.endswith(".xml") and n != "[Content_Types].xml":
            _xml(z, n)  # tout le XML doit se lire sans DTD ni entité
    return main


def normalize(data: bytes) -> bytes:
    """Copie du fichier dont la partie principale est déclarée « présentation » (python-pptx
    refuse un .potx tel quel). Le reste de l'archive est recopié à l'identique."""
    z = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        for e in z.infolist():
            raw = z.read(e.filename)
            if e.filename == "[Content_Types].xml":
                text = raw.decode("utf-8")
                for kind in MAIN_TYPES - {PRESENTATION}:
                    text = text.replace(kind, PRESENTATION)
                raw = text.encode("utf-8")
            elif e.filename == "_rels/.rels":
                # Type de relation écrit par LibreOffice pour les propriétés du document : python-pptx
                # ne le reconnaît pas et en créerait un second docProps/core.xml (fichier invalide).
                raw = raw.replace(
                    b"officedocument/2006/relationships/metadata/core-properties",
                    b"package/2006/relationships/metadata/core-properties",
                )
            w.writestr(e.filename, raw)
    return out.getvalue()


def _theme(z: zipfile.ZipFile) -> tuple[dict[str, str], dict[str, str]]:
    names = sorted(n for n in z.namelist() if re.fullmatch(r"ppt/theme/theme\d+\.xml", n))
    colors: dict[str, str] = {}
    fonts: dict[str, str] = {}
    if not names:
        return colors, fonts
    root = _xml(z, names[0])
    scheme = root.find(".//a:clrScheme", NS)
    if scheme is not None:
        for key in SCHEME:
            el = scheme.find(f"a:{key}", NS)
            if el is None:
                continue
            srgb = el.find("a:srgbClr", NS)
            sysc = el.find("a:sysClr", NS)
            val = srgb.get("val") if srgb is not None else sysc.get("lastClr") if sysc is not None else None
            if val and re.fullmatch(r"[0-9A-Fa-f]{6}", val):
                colors[key] = "#" + val.lower()
    for kind in ("major", "minor"):
        el = root.find(f".//a:fontScheme/a:{kind}Font/a:latin", NS)
        if el is not None and el.get("typeface"):
            fonts[kind] = el.get("typeface")[:60]
    return colors, fonts


def _dark_background(z: zipfile.ZipFile, colors: dict[str, str]) -> bool:
    """Fond du premier masque sombre ? (couleur unie ou couleur du thème ; une image compte pour claire)."""
    from .themes import lum

    masters = sorted(n for n in z.namelist() if re.fullmatch(r"ppt/slideMasters/slideMaster\d+\.xml", n))
    if not masters:
        return False
    bg = _xml(z, masters[0]).find(".//p:cSld/p:bg", NS)
    if bg is None:
        return False
    srgb = bg.find(".//a:srgbClr", NS)
    color = "#" + srgb.get("val").lower() if srgb is not None and srgb.get("val") else None
    if color is None:
        sc = bg.find(".//a:schemeClr", NS)
        alias = {"bg1": "lt1", "bg2": "lt2", "tx1": "dk1", "tx2": "dk2"}
        if sc is not None:
            color = colors.get(alias.get(sc.get("val"), sc.get("val")))
    return bool(color and re.fullmatch(r"#[0-9a-f]{6}", color) and lum(color) < 0.25)


def inspect(data: bytes, filename: str) -> Inspected:
    """Contrôle complet d'un modèle envoyé. Lève TemplateError avec un message lisible."""
    from pptx import Presentation

    if not re.search(r"\.(potx|pptx)$", filename or "", re.IGNORECASE):
        raise TemplateError("Seuls les fichiers .potx et .pptx sont acceptés (pas de .pptm ni .potm)")
    z = _zip(data)
    _check_parts(z)
    colors, fonts = _theme(z)
    try:
        prs = Presentation(io.BytesIO(normalize(data)))
    except Exception:  # noqa: BLE001 - tout échec de lecture = fichier refusé
        raise TemplateError("PowerPoint ne pourrait pas ouvrir ce fichier : il semble abîmé") from None
    layouts = []
    for i, lay in enumerate(prs.slide_layouts):
        kinds = sorted({_ph_kind(ph) for ph in lay.placeholders})
        layouts.append({"index": i, "name": (lay.name or "")[:120] or f"#{i + 1}", "placeholders": kinds})
    if not layouts:
        raise TemplateError("Ce modèle n'a aucune disposition de diapositive")
    thumb = None
    for name in ("docProps/thumbnail.jpeg", "docProps/thumbnail.jpg", "docProps/thumbnail.png"):
        if name in z.namelist() and z.getinfo(name).file_size <= MAX_THUMB:
            raw = z.read(name)
            if raw.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
                thumb = raw
                break
    width, height = prs.slide_width or 0, prs.slide_height or 0
    info = {
        "width_in": round(width / EMU_PER_INCH, 3),
        "height_in": round(height / EMU_PER_INCH, 3),
        "ratio": _ratio(width, height),
        "layouts": layouts,
        "slides": len(prs.slides),
        "colors": colors,
        "fonts": fonts,
        "dark": _dark_background(z, colors),
        "cover": pick_layout(layouts, "cover"),
        "content": pick_layout(layouts, "content"),
    }
    info["busy"] = _busy(prs, info["content"])
    return Inspected(content=data, sha256=hashlib.sha256(data).hexdigest(), info=info, thumbnail=thumb)


def _busy(prs, content: int) -> bool:
    """Décor chargé (formes ou images sur plus d'un quart de la page) : un panneau clair
    sous le contenu le garde lisible."""
    area = (prs.slide_width or 1) * (prs.slide_height or 1)
    covered = 0
    layout = prs.slide_layouts[content] if content < len(prs.slide_layouts) else None
    for holder in (prs.slide_master, layout):
        if holder is None:
            continue
        for sh in holder.shapes:
            if not sh.is_placeholder and sh.width and sh.height:
                covered += int(sh.width) * int(sh.height)
    return covered > area / 4


def needs_panel(info: dict[str, Any]) -> bool:
    return bool(info.get("dark") or info.get("busy"))


def _ph_kind(ph) -> str:
    t = ph.placeholder_format.type
    return t.name.lower() if t is not None else "other"


def _ratio(w: int, h: int) -> str:
    if not w or not h:
        return "?"
    r = w / h
    for label, value in (("16:9", 16 / 9), ("16:10", 1.6), ("4:3", 4 / 3)):
        if abs(r - value) < 0.02:
            return label
    return f"{r:.2f}:1"


COVER_NAMES = ("title slide", "diapositive de titre", "titre", "title", "couverture", "cover")
CONTENT_NAMES = ("title only", "titre seul", "title and content", "titre et contenu")
DECOR = {"date", "footer", "slide_number"}


def pick_layout(layouts: list[dict[str, Any]], role: str) -> int:
    """Disposition proposée d'office (son rang) : titre centré ou titre + sous-titre pour la
    couverture, un titre seul pour les autres diapositives (le contenu est dessiné par l'export)."""

    def kinds(lay) -> set[str]:
        return set(lay["placeholders"]) - DECOR

    if role == "cover":
        for test in (
            lambda lay: "center_title" in kinds(lay),
            lambda lay: lay["name"].lower() in COVER_NAMES,
            lambda lay: {"title", "subtitle"} <= kinds(lay),
        ):
            for lay in layouts:
                if test(lay):
                    return lay["index"]
        return layouts[0]["index"]
    titled = [lay for lay in layouts if "title" in kinds(lay) and not kinds(lay) & {"center_title", "subtitle"}]
    for wanted in CONTENT_NAMES:
        for lay in titled:
            if lay["name"].lower() == wanted:
                return lay["index"]
    if titled:
        return min(titled, key=lambda lay: len(kinds(lay)))["index"]
    return min(layouts, key=lambda lay: len(kinds(lay)))["index"]


@dataclass
class TemplateUse:
    """Modèle retenu pour un export."""

    name: str
    content: bytes
    info: dict[str, Any]
    cover_layout: int | None = None
    content_layout: int | None = None
    panel: bool = False


def open_presentation(use: TemplateUse):
    """Présentation prête à remplir : masques et dispositions du modèle, sans ses diapositives."""
    from pptx import Presentation

    prs = Presentation(io.BytesIO(normalize(use.content)))
    ids = prs.slides._sldIdLst  # noqa: SLF001 - python-pptx n'expose pas la suppression
    for sld in list(ids):
        prs.part.drop_rel(sld.rId)
        ids.remove(sld)
    return prs


def layout(prs, index: int | None, fallback: int | None):
    layouts = list(prs.slide_layouts)
    for i in (index, fallback, 0):
        if isinstance(i, int) and 0 <= i < len(layouts):
            return layouts[i]
    return layouts[0]


def look_for(use: TemplateUse, app_accent: str):
    """Couleurs et police des autres fichiers (PDF, Excel, rapport) tirées du modèle :
    accent 1 du thème et police du texte, sur la présentation classique."""
    from .themes import ExportTheme, resolve

    accent = use.info.get("colors", {}).get("accent1")
    accent = accent if accent and re.fullmatch(r"#[0-9a-f]{6}", accent) else None
    theme = ExportTheme(key="modele", name=(use.name or "Modèle")[:60], style="classique", accent=accent)
    look = resolve(theme, app_accent)
    font = use.info.get("fonts", {}).get("minor")
    if font and re.fullmatch(r"[\w .\-]{1,60}", font):
        look.font = font
        look.font_css = f'"{font}", {look.font_css}'
    return look
