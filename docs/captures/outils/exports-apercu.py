"""Aperçus des exports de pilotage pour le wiki (classeur, dossier PDF, présentation).

Construit les trois fichiers sur l'intervention NTE-DC27 du jeu de démonstration, à la date
figée des captures (10 mars 2027, 12 h à Paris), puis les fait dessiner par LibreOffice et
pdftoppm. Il faut donc `soffice` et `pdftoppm` (paquets libreoffice-calc, libreoffice-impress
et poppler-utils) en plus de l'environnement de l'API.

    cd api && PYTHONPATH=. MM_DATABASE_URL=sqlite+aiosqlite:///./vitrine.db \
        .venv/bin/python ../docs/captures/outils/exports-apercu.py
"""

import asyncio
import importlib.util
import shutil
import subprocess  # noqa: S404 - outils locaux, arguments fixes
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image
from sqlalchemy import select

from app.db import SessionLocal
from app.exports import data, pdf, pptx, xlsx
from app.exports.templates import TemplateUse, inspect, look_for, needs_panel
from app.exports.themes import presets
from app.models import Project

OUT = Path(__file__).resolve().parent.parent / "exports"
NOW = datetime(2027, 3, 10, 11, tzinfo=UTC)


def run(*args: str) -> None:
    subprocess.run(args, check=True, capture_output=True, timeout=240)  # noqa: S603


def pages(pdf_file: Path, prefix: Path, dpi: int) -> list[Path]:
    run("pdftoppm", "-r", str(dpi), "-png", str(pdf_file), str(prefix))
    return sorted(prefix.parent.glob(prefix.name + "-*.png"))


def montage(images: list[Path], cols: int, target: Path, gap: int = 18) -> None:
    ims = [Image.open(i).convert("RGB") for i in images]
    w = max(i.width for i in ims)
    h = max(i.height for i in ims)
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w + (cols + 1) * gap, rows * h + (rows + 1) * gap), "#e5e7eb")
    for n, im in enumerate(ims):
        sheet.paste(im, (gap + (n % cols) * (w + gap), gap + (n // cols) * (h + gap)))
    sheet.save(target, optimize=True)


async def main() -> None:
    for tool in ("soffice", "pdftoppm"):
        if not shutil.which(tool):
            sys.exit(f"{tool} est introuvable : installez LibreOffice et poppler-utils.")
    OUT.mkdir(parents=True, exist_ok=True)
    async with SessionLocal() as db:
        project = (await db.execute(select(Project).where(Project.code == "NTE-DC27"))).scalar_one()
        ds = await data.gather(db, project, lang="fr", tz=ZoneInfo("Europe/Paris"), now=NOW)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "classeur.xlsx").write_bytes(xlsx.build(ds))
        (work / "dossier.pdf").write_bytes(pdf.build(ds))
        (work / "presentation.pptx").write_bytes(pptx.build(ds))
        for name in ("classeur.xlsx", "presentation.pptx"):
            run("soffice", "--headless", "--convert-to", "pdf", "--outdir", str(work), str(work / name))

        sheet = pages(work / "classeur.pdf", work / "x", 110)
        Image.open(sheet[0]).save(OUT / "classeur-synthese.png", optimize=True)
        dossier = pages(work / "dossier.pdf", work / "d", 70)
        montage([dossier[i] for i in (0, 2, 3, 4) if i < len(dossier)], 2, OUT / "dossier-pdf.png")
        slides = pages(work / "presentation.pdf", work / "s", 60)
        montage([slides[i] for i in (0, 1, 2, 4, 6, 7) if i < len(slides)], 3, OUT / "presentation.png")

        # Thèmes livrés : couverture et synthèse de chaque thème, deux thèmes par ligne
        shots = []
        for theme in presets():
            async with SessionLocal() as db:
                project = (await db.execute(select(Project).where(Project.code == "NTE-DC27"))).scalar_one()
                themed = await data.gather(
                    db, project, lang="fr", tz=ZoneInfo("Europe/Paris"), now=NOW, export_theme=theme
                )
            deck = work / f"theme-{theme.key}.pptx"
            deck.write_bytes(pptx.build(themed))
            run("soffice", "--headless", "--convert-to", "pdf", "--outdir", str(work), str(deck))
            run(
                "pdftoppm",
                "-r",
                "40",
                "-png",
                "-f",
                "1",
                "-l",
                "2",
                str(deck.with_suffix(".pdf")),
                str(work / f"t-{theme.key}"),
            )
            shots += sorted(work.glob(f"t-{theme.key}-*.png"))
        montage(shots, 4, OUT / "themes-presentation.png", gap=12)

        # Présentation construite sur le modèle fictif de la société « Ardent Réseaux »
        spec = importlib.util.spec_from_file_location("modele_societe", Path(__file__).with_name("modele-societe.py"))
        societe = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(societe)
        deck_bytes = societe.build()
        raw = societe.as_potx(deck_bytes, None)
        got = inspect(raw, "ardent-reseaux.potx")
        use = TemplateUse(name="Ardent Réseaux", content=raw, info=got.info, panel=needs_panel(got.info))
        async with SessionLocal() as db:
            project = (await db.execute(select(Project).where(Project.code == "NTE-DC27"))).scalar_one()
            branded = await data.gather(db, project, lang="fr", tz=ZoneInfo("Europe/Paris"), now=NOW)
        branded.template = use
        branded.look = look_for(use, branded.accent)
        branded.accent = branded.look.accent
        deck = work / "modele-societe.pptx"
        deck.write_bytes(pptx.build(branded))
        run("soffice", "--headless", "--convert-to", "pdf", "--outdir", str(work), str(deck))
        slides = pages(deck.with_suffix(".pdf"), work / "m", 60)
        montage([slides[i] for i in (0, 1, 2, 4, 7, 10) if i < len(slides)], 3, OUT / "modele-societe.png")
    print("Aperçus écrits dans", OUT)


if __name__ == "__main__":
    asyncio.run(main())
