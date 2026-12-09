"""Lecture des fichiers : on en tire une suite de blocs (titres, éléments de liste, paragraphes, tableaux).

Chaque format a sa lecture, mais toutes rendent la même chose, ce qui permet à l'analyse
de ne pas se soucier de l'origine du texte. Les fichiers Office et OpenDocument sont des
archives ZIP : leur taille une fois décompressée est bornée avant toute lecture, et le XML
passe par defusedxml (pas d'entités externes, pas d'expansion sans fin).
"""

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import PurePath
from typing import Literal

from defusedxml import ElementTree as ET  # noqa: N817

MAX_UNZIPPED = 200 * 1024 * 1024
MAX_ENTRIES = 5000
MAX_RATIO = 200
MAX_ROWS = 20000
MAX_COLS = 60
MAX_PDF_PAGES = 400
MAX_BLOCKS = 50000


class ReadError(Exception):
    """Le fichier ne peut pas être lu ; le message est destiné à l'utilisateur."""


@dataclass
class Block:
    type: Literal["heading", "item", "para", "table"]
    text: str = ""
    level: int = 0  # niveau du titre (1, 2...) ou profondeur dans la liste (0, 1...)
    checked: bool | None = None  # case à cocher : None si l'élément n'en a pas
    rows: list[list[str]] = field(default_factory=list)
    name: str | None = None  # nom de la feuille pour un classeur


@dataclass
class Document:
    format: str
    title: str | None = None
    blocks: list[Block] = field(default_factory=list)


FORMATS = {
    ".xlsx": "Excel",
    ".xlsm": "Excel",
    ".csv": "CSV",
    ".tsv": "CSV",
    ".docx": "Word",
    ".docm": "Word",
    ".odt": "OpenDocument texte",
    ".ods": "OpenDocument classeur",
    ".txt": "texte",
    ".md": "Markdown",
    ".markdown": "Markdown",
    ".text": "texte",
    ".pdf": "PDF",
}
ACCEPT = sorted(FORMATS)


def read(data: bytes, filename: str) -> Document:
    ext = PurePath(filename or "").suffix.lower()
    if not ext:
        ext = _guess(data)
    if ext not in FORMATS:
        raise ReadError(f"format non pris en charge ({ext or 'inconnu'}) ; formats acceptés : {', '.join(ACCEPT)}")
    try:
        if ext in (".xlsx", ".xlsm"):
            doc = _xlsx(data)
        elif ext in (".csv", ".tsv"):
            doc = Document("CSV", blocks=[Block("table", rows=_csv(_decode(data)))])
        elif ext in (".docx", ".docm"):
            doc = _docx(data)
        elif ext == ".odt":
            doc = _odt(data)
        elif ext == ".ods":
            doc = _ods(data)
        elif ext == ".pdf":
            doc = _pdf(data)
        else:
            doc = text_blocks(_decode(data), FORMATS[ext])
    except ReadError:
        raise
    except (zipfile.BadZipFile, ET.ParseError, KeyError) as exc:
        raise ReadError(f"fichier {FORMATS[ext]} illisible ou abîmé ({type(exc).__name__})") from None
    doc.blocks = doc.blocks[:MAX_BLOCKS]
    return doc


def _guess(data: bytes) -> str:
    if data.startswith(b"%PDF"):
        return ".pdf"
    if data.startswith(b"PK"):
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            return ""
        if "word/document.xml" in names:
            return ".docx"
        if "xl/workbook.xml" in names:
            return ".xlsx"
        return ".odt" if "content.xml" in names else ""
    return ".txt"


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig",):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("cp1252", errors="replace")


def _zip(data: bytes) -> zipfile.ZipFile:
    """Archive Office ou OpenDocument, refusée si elle ressemble à une bombe de décompression :
    trop de fichiers, trop gros une fois décompressée, ou un taux de compression anormal."""
    z = zipfile.ZipFile(io.BytesIO(data))
    entries = z.infolist()
    if len(entries) > MAX_ENTRIES:
        raise ReadError("archive anormale (trop de fichiers)")
    if sum(i.file_size for i in entries) > MAX_UNZIPPED:
        raise ReadError("archive trop volumineuse une fois décompressée")
    for i in entries:
        if i.file_size > 1024 * 1024 and i.file_size > MAX_RATIO * max(i.compress_size, 1):
            raise ReadError("archive anormale (taux de compression suspect)")
    return z


def cell(v: object) -> str:
    """Valeur d'une cellule en texte ; les dates restent reconnaissables (format ISO)."""
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == time(0) else v.isoformat(timespec="minutes")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _trim(rows: list[list[str]]) -> list[list[str]]:
    rows = [r[:MAX_COLS] for r in rows[:MAX_ROWS]]
    rows = [r for r in rows if any(c.strip() for c in r)]
    width = max((max((i + 1 for i, c in enumerate(r) if c.strip()), default=0) for r in rows), default=0)
    return [(r + [""] * width)[:width] for r in rows]


# --- Tableurs -----------------------------------------------------------------------------


def _csv(text: str) -> list[list[str]]:
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delim = dialect.delimiter
    except csv.Error:
        delim = max(";,\t|", key=sample.count)
    return _trim([[c.strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=delim)])


def _xlsx(data: bytes) -> Document:
    import openpyxl  # chargé à la demande : seule cette lecture en a besoin

    _zip(data)
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl lève des erreurs très variées sur un fichier abîmé
        raise ReadError(f"classeur Excel illisible ({type(exc).__name__})") from None
    doc = Document("Excel")
    try:
        for ws in wb.worksheets:
            rows: list[list[str]] = []
            for row in ws.iter_rows(values_only=True, max_col=MAX_COLS):
                rows.append([cell(v) for v in row])
                if len(rows) >= MAX_ROWS:
                    break
            rows = _trim(rows)
            if rows:
                doc.blocks.append(Block("table", rows=rows, name=ws.title))
        doc.title = (wb.properties.title or "").strip() or None
    finally:
        wb.close()
    return doc


# --- Word (docx) ----------------------------------------------------------------------------

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
_HEADING_STYLE = re.compile(r"^(heading|titre|überschrift|titulo|título)\s*(\d)$", re.I)


def _docx_styles(z: zipfile.ZipFile) -> dict[str, tuple[str, int | None, int | None]]:
    """styleId → (nom, niveau de plan, profondeur si c'est un style de liste)."""
    out: dict[str, tuple[str, int | None, int | None]] = {}
    if "word/styles.xml" not in z.namelist():
        return out
    root = ET.fromstring(z.read("word/styles.xml"))
    for st in root.iter(f"{W}style"):
        sid = st.get(f"{W}styleId") or ""
        name_el = st.find(f"{W}name")
        name = (name_el.get(f"{W}val") if name_el is not None else sid) or sid
        lvl = None
        ppr = st.find(f"{W}pPr")
        if ppr is not None:
            ol = ppr.find(f"{W}outlineLvl")
            if ol is not None and (ol.get(f"{W}val") or "").isdigit():
                lvl = int(ol.get(f"{W}val")) + 1
        m = _HEADING_STYLE.match(name) or _HEADING_STYLE.match(sid)
        if m and lvl is None:
            lvl = int(m.group(2))
        num = ppr.find(f"{W}numPr") if ppr is not None else None
        depth = None
        if num is not None:
            il = num.find(f"{W}ilvl")
            depth = int(il.get(f"{W}val") or 0) if il is not None else 0
        if m2 := re.match(r"^(list|liste)\b.*?(\d)$", name, re.I):  # « List Bullet 2 » : deuxième niveau
            depth = int(m2.group(2)) - 1
        elif depth is None and re.match(r"^(list|liste)\b", name, re.I):
            depth = 0
        out[sid] = (name, lvl, depth)
    return out


def _docx_text(el) -> str:
    parts: list[str] = []
    for node in el.iter():
        if node.tag == f"{W}t":
            parts.append(node.text or "")
        elif node.tag == f"{W}tab":
            parts.append(" ")
        elif node.tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    return "".join(parts).strip()


def _docx_checkbox(p) -> bool | None:
    for cb in p.iter(f"{W14}checkbox"):
        st = cb.find(f"{W14}checked")
        return st is not None and st.get(f"{W14}val") in ("1", "true")
    return None


def _docx(data: bytes) -> Document:
    z = _zip(data)
    styles = _docx_styles(z)
    body = ET.fromstring(z.read("word/document.xml")).find(f"{W}body")
    doc = Document("Word")
    if body is None:
        return doc

    def para(p) -> None:
        text = _docx_text(p)
        checked = _docx_checkbox(p)
        if not text:
            return
        ppr = p.find(f"{W}pPr")
        sid, ilvl, numbered, outline = "", None, False, None
        if ppr is not None:
            ps = ppr.find(f"{W}pStyle")
            sid = ps.get(f"{W}val") if ps is not None else ""
            num = ppr.find(f"{W}numPr")
            if num is not None:
                numbered = True
                il = num.find(f"{W}ilvl")
                ilvl = int(il.get(f"{W}val") or 0) if il is not None else None
            ol = ppr.find(f"{W}outlineLvl")
            if ol is not None and (ol.get(f"{W}val") or "").isdigit():
                outline = int(ol.get(f"{W}val")) + 1
        name, lvl, list_depth = styles.get(sid, (sid, None, None))
        lvl = outline or lvl
        depth = ilvl if ilvl is not None else (list_depth or 0)
        if name.lower() in ("title", "titre") and doc.title is None:
            doc.title = text
        elif lvl and lvl <= 9:
            doc.blocks.append(Block("heading", text, level=lvl))
        elif numbered or list_depth is not None:
            doc.blocks.append(Block("item", text, level=depth, checked=checked))
        elif checked is not None:
            doc.blocks.append(Block("item", text, level=0, checked=checked))
        else:
            doc.blocks.extend(text_blocks(text, "Word").blocks)

    def table(t) -> None:
        rows = []
        for tr in t.findall(f"{W}tr"):
            rows.append([_docx_text(tc) for tc in tr.findall(f"{W}tc")])
        rows = _trim(rows)
        if rows:
            doc.blocks.append(Block("table", rows=rows))

    def walk(parent) -> None:
        for el in parent:
            if el.tag == f"{W}p":
                para(el)
            elif el.tag == f"{W}tbl":
                table(el)
            elif el.tag == f"{W}sdt":  # contrôle de contenu (cases à cocher, blocs...)
                content = el.find(f"{W}sdtContent")
                if content is not None:
                    walk(content)

    walk(body)
    return doc


# --- OpenDocument (odt, ods) ------------------------------------------------------------------

TXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
TBL = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
OFF = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"


def _odf_text(el) -> str:
    parts: list[str] = []

    def rec(e) -> None:
        if e.text:
            parts.append(e.text)
        for c in e:
            if c.tag == f"{TXT}s":
                parts.append(" " * int(c.get(f"{TXT}c") or 1))
            elif c.tag == f"{TXT}tab":
                parts.append(" ")
            elif c.tag == f"{TXT}line-break":
                parts.append("\n")
            else:
                rec(c)
            if c.tail:
                parts.append(c.tail)

    rec(el)
    return "".join(parts).strip()


def _odf_table(t) -> list[list[str]]:
    rows: list[list[str]] = []
    for tr in t.iter(f"{TBL}table-row"):
        rep_rows = min(int(tr.get(f"{TBL}number-rows-repeated") or 1), 50)
        row: list[str] = []
        for tc in tr:
            if tc.tag not in (f"{TBL}table-cell", f"{TBL}covered-table-cell"):
                continue
            rep = min(int(tc.get(f"{TBL}number-columns-repeated") or 1), MAX_COLS)
            value = tc.get(f"{OFF}date-value") or "\n".join(_odf_text(p) for p in tc.findall(f"{TXT}p"))
            row.extend([value.strip()] * rep)
            if len(row) >= MAX_COLS:
                break
        if any(row):
            rows.extend([row] * rep_rows)
        if len(rows) >= MAX_ROWS:
            break
    return _trim(rows)


def _odf_body(data: bytes):
    z = _zip(data)
    root = ET.fromstring(z.read("content.xml"))
    body = root.find(f"{OFF}body")
    if body is None:
        raise ReadError("document OpenDocument vide")
    return body


def _odt(data: bytes) -> Document:
    doc = Document("OpenDocument texte")
    text = _odf_body(data).find(f"{OFF}text")
    if text is None:
        return doc

    def walk(parent, depth: int) -> None:
        for el in parent:
            if el.tag == f"{TXT}h":
                t = _odf_text(el)
                if t:
                    doc.blocks.append(Block("heading", t, level=int(el.get(f"{TXT}outline-level") or 1)))
            elif el.tag == f"{TXT}p":
                t = _odf_text(el)
                if t:
                    doc.blocks.extend(text_blocks(t, "texte").blocks)
            elif el.tag == f"{TXT}list":
                for li in el.findall(f"{TXT}list-item"):
                    for sub in li:
                        if sub.tag in (f"{TXT}p", f"{TXT}h"):
                            t = _odf_text(sub)
                            if t:
                                b = text_blocks(t, "texte").blocks
                                checked = b[0].checked if b and b[0].type == "item" else None
                                label = b[0].text if b and b[0].type == "item" else t
                                doc.blocks.append(Block("item", label, level=depth, checked=checked))
                        elif sub.tag == f"{TXT}list":
                            walk([sub], depth + 1)
            elif el.tag == f"{TBL}table":
                rows = _odf_table(el)
                if rows:
                    doc.blocks.append(Block("table", rows=rows, name=el.get(f"{TBL}name")))
            elif el.tag == f"{TXT}section":
                walk(el, depth)

    walk(text, 0)
    return doc


def _ods(data: bytes) -> Document:
    doc = Document("OpenDocument classeur")
    sheet = _odf_body(data).find(f"{OFF}spreadsheet")
    for t in sheet.findall(f"{TBL}table") if sheet is not None else []:
        rows = _odf_table(t)
        if rows:
            doc.blocks.append(Block("table", rows=rows, name=t.get(f"{TBL}name")))
    return doc


# --- PDF ----------------------------------------------------------------------------------


def _pdf(data: bytes) -> Document:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ReadError("PDF protégé par mot de passe : enregistrez-le sans protection puis réessayez")
        pages = []
        for page in reader.pages[:MAX_PDF_PAGES]:
            pages.append(page.extract_text() or "")
        title = (reader.metadata.title if reader.metadata else None) or None
    except ReadError:
        raise
    except (PdfReadError, ValueError, TypeError, KeyError, RecursionError) as exc:
        raise ReadError(f"PDF illisible ({type(exc).__name__})") from None
    text = "\n".join(pages)
    if not text.strip():
        raise ReadError("ce PDF ne contient pas de texte (document scanné ?) : il faudrait d'abord le passer en OCR")
    doc = text_blocks(text, "PDF")
    doc.title = doc.title or (title.strip() if isinstance(title, str) and title.strip() else None)
    return doc


# --- Texte brut et Markdown -----------------------------------------------------------------

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_NUM_HEADING = re.compile(r"^((?:\d{1,2}\.){1,5}\d{0,2})\.?\s+(\S.*)$")
_BULLET = re.compile(r"^([-*+•◦▪‣–—·o])\s+(.*)$")
_ORDERED = re.compile(r"^(\d{1,3}|[a-zA-Z])[.)]\s+(.*)$")
_CHECK = re.compile(r"^(?:\[( |x|X|v|✓|✔)\]|(☐|☑|☒|✅|□|■))\s*(.*)$")
_SETEXT = re.compile(r"^(=+|-+)\s*$")


def _checkbox(text: str) -> tuple[str, bool | None]:
    m = _CHECK.match(text)
    if not m:
        return text, None
    mark = m.group(1) if m.group(1) is not None else m.group(2)
    return m.group(3).strip(), mark not in (" ", "☐", "□")


def text_blocks(text: str, fmt: str) -> Document:
    """Découpe un texte en blocs : titres Markdown ou numérotés (1.2.3), listes, cases, paragraphes."""
    doc = Document(fmt)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    # Un texte collé depuis un tableur (colonnes séparées par des tabulations) est un tableau.
    filled = [ln for ln in lines if ln.strip()]
    if len(filled) >= 2 and sum("\t" in ln for ln in filled) >= 0.8 * len(filled):
        doc.blocks.append(Block("table", rows=_trim([[c.strip() for c in ln.split("\t")] for ln in filled])))
        return doc
    # « 1. Préparation » n'est un titre que si le texte a aussi des sous-parties « 1.2 » ; sinon c'est une liste.
    outline = any(re.match(r"^\s*\d{1,2}\.\d", ln) for ln in lines)
    prev: Block | None = None
    for raw in lines:
        if not raw.strip():
            prev = None
            continue
        expanded = raw.replace("\t", "    ")
        indent = len(expanded) - len(expanded.lstrip(" "))
        line = expanded.strip()
        if _SETEXT.match(line) and prev is not None and prev.type == "para":
            prev.type, prev.level = "heading", 1 if line[0] == "=" else 2
            prev = None
            continue
        if m := _MD_HEADING.match(line):
            prev = Block("heading", m.group(2).strip(), level=len(m.group(1)))
        elif (m := _NUM_HEADING.match(line)) and (outline or "." in m.group(1).rstrip(".")):
            depth = len([p for p in m.group(1).split(".") if p])
            prev = Block("heading", m.group(2).strip(), level=depth)
        elif (m := _BULLET.match(line)) or (m := _ORDERED.match(line)):
            label, checked = _checkbox(m.group(2).strip())
            prev = Block("item", label, level=indent // 2, checked=checked)
        elif _CHECK.match(line):
            label, checked = _checkbox(line)
            prev = Block("item", label, level=indent // 2, checked=checked)
        elif _looks_like_heading(line):
            prev = Block("heading", line.rstrip(":").strip(), level=1 if line.isupper() else 0)
        else:
            if prev is not None and prev.type == "para" and not indent:
                prev.text += " " + line
                continue
            prev = Block("para", line)
        doc.blocks.append(prev)
    return doc


def _looks_like_heading(line: str) -> bool:
    """Ligne courte en capitales, ou qui se termine par deux-points : on la traite comme un titre.

    Le niveau 0 signifie « sous le titre en cours » ; l'analyse le résout.
    """
    letters = [c for c in line if c.isalpha()]
    if len(line) > 90 or len(letters) < 3:
        return False
    if line.isupper() and len(line) <= 70:
        return True
    return line.endswith(":") and len(line) <= 80
