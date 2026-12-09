"""Contrôle des pièces jointes des commentaires.

Règle simple : on n'accepte que des types utiles sur une intervention (captures, PDF,
documents bureautiques, configurations et journaux en texte), reconnus par leur contenu et
pas par ce qu'annonce le navigateur. Tout le reste est refusé : exécutables, scripts, pages
HTML, SVG (qui peut contenir du script), archives, documents à macros.

Le fichier est gardé en base. À la lecture, il est toujours servi en téléchargement
(Content-Disposition: attachment) avec le type reconnu ici, sauf les images matricielles,
affichables directement dans le fil. Rien n'est jamais exécuté ni ouvert par le serveur.
"""

import hashlib
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

MAX_BYTES = 10 * 1024 * 1024
MAX_PER_COMMENT = 5
# Dimension maximale d'une archive bureautique une fois décompressée (bombe zip)
MAX_UNZIPPED = 100 * 1024 * 1024

IMAGES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}
TEXT = {
    "txt": "text/plain",
    "log": "text/plain",
    "cfg": "text/plain",
    "conf": "text/plain",
    "md": "text/plain",
    "csv": "text/csv",
    "json": "text/plain",
    "yaml": "text/plain",
    "yml": "text/plain",
}
OOXML = {
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "word/"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xl/"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "ppt/"),
    "vsdx": ("application/vnd.ms-visio.drawing", "visio/"),
}
ODF = {
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "odg": "application/vnd.oasis.opendocument.graphics",
}
ALLOWED = sorted({*IMAGES, *TEXT, *OOXML, *ODF, "pdf"})


class Refused(ValueError):
    pass


@dataclass
class Checked:
    filename: str
    mime: str
    size: int
    sha256: str
    inline: bool


def clean_name(name: str) -> str:
    """Nom affichable et sûr dans un en-tête : sans chemin, sans caractère de contrôle."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    base = unicodedata.normalize("NFC", base)
    base = re.sub(r"[\x00-\x1f\x7f\"]", "", base).strip().strip(".")
    return base[:200] or "fichier"


def _image_ok(ext: str, data: bytes) -> bool:
    if ext == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext == "gif":
        return data[:6] in (b"GIF87a", b"GIF89a")
    if ext == "webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


def _text_ok(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    for enc in ("utf-8", "cp1252"):
        try:
            data.decode(enc)
            return True
        except UnicodeDecodeError:
            continue
    return False


def _zip(data: bytes) -> zipfile.ZipFile:
    if not data.startswith(b"PK\x03\x04"):
        raise Refused("le contenu ne correspond pas à l'extension")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise Refused("archive illisible") from None
    total = 0
    for info in z.infolist():
        total += info.file_size
        if total > MAX_UNZIPPED:
            raise Refused("document trop gros une fois décompressé")
        if info.filename.startswith("/") or ".." in info.filename.split("/"):
            raise Refused("chemin interdit dans l'archive")
    return z


def _ooxml_ok(ext: str, data: bytes) -> None:
    z = _zip(data)
    names = set(z.namelist())
    if "[Content_Types].xml" not in names or not any(n.startswith(OOXML[ext][1]) for n in names):
        raise Refused("le contenu ne correspond pas à l'extension")
    lowered = {n.lower() for n in names}
    if any(n.endswith("vbaproject.bin") or "activex" in n for n in lowered):
        raise Refused("document avec macros refusé")
    types = z.read("[Content_Types].xml")
    if b"macroEnabled" in types:
        raise Refused("document avec macros refusé")


def _odf_ok(ext: str, data: bytes) -> None:
    z = _zip(data)
    try:
        declared = z.read("mimetype").decode("ascii", "replace").strip()
    except KeyError:
        raise Refused("le contenu ne correspond pas à l'extension") from None
    if declared != ODF[ext]:
        raise Refused("le contenu ne correspond pas à l'extension")
    if any(n.lower().startswith(("basic/", "scripts/")) for n in z.namelist()):
        raise Refused("document avec macros refusé")


def inspect(data: bytes, filename: str) -> Checked:
    """Vérifie le fichier et renvoie son type réel, ou lève Refused avec la raison."""
    if not data:
        raise Refused("fichier vide")
    if len(data) > MAX_BYTES:
        raise Refused("fichier trop volumineux (10 Mo au maximum)")
    name = clean_name(filename)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED:
        raise Refused("type de fichier refusé")
    inline = False
    if ext in IMAGES:
        if not _image_ok(ext, data):
            raise Refused("le contenu ne correspond pas à l'extension")
        mime, inline = IMAGES[ext], True
    elif ext == "pdf":
        if not data.startswith(b"%PDF-"):
            raise Refused("le contenu ne correspond pas à l'extension")
        mime = "application/pdf"
    elif ext in TEXT:
        if not _text_ok(data):
            raise Refused("le contenu ne correspond pas à l'extension")
        mime = TEXT[ext]
    elif ext in OOXML:
        _ooxml_ok(ext, data)
        mime = OOXML[ext][0]
    else:
        _odf_ok(ext, data)
        mime = ODF[ext]
    return Checked(filename=name, mime=mime, size=len(data), sha256=hashlib.sha256(data).hexdigest(), inline=inline)
