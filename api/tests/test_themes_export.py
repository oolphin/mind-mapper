"""Thèmes de présentation des fichiers exportés : réglages, contrastes, PowerPoint, PDF, Excel et rapport."""

import io
import random

import pytest
from pptx import Presentation
from pydantic import ValidationError
from sqlalchemy import select

from app.db import get_db
from app.exports.themes import ExportTheme, ExportThemes, check_contrast, contrast, presets, readable_on, resolve
from app.main import app
from app.models import AuditLog

from .conftest import login
from .test_exports import _classeur, _prepare


def test_contrastes_des_themes_livres():
    for theme in presets():
        look = resolve(theme, "#ff2e7e")
        c = check_contrast(look)
        for key, value in c.items():
            assert value >= 4.5, (theme.key, key, value)


def test_texte_toujours_lisible_sur_une_couleur():
    rnd = random.Random(7)  # noqa: S311 - tirage reproductible pour un test
    for _ in range(400):
        bg = "#" + "".join(f"{rnd.randrange(256):02x}" for _ in range(3))
        assert contrast(readable_on([bg]), bg) >= 4.5, bg


def test_couleur_de_texte_imposee_remplacee_si_illisible():
    theme = ExportTheme(key="x", name="X", style="uni", background="#fefefe", text="#f0f0f0")
    look = resolve(theme, "#2563eb")
    assert look.text_forced and look.text != "#f0f0f0"
    assert contrast(look.text, "#fefefe") >= 4.5
    ok = resolve(ExportTheme(key="y", name="Y", style="uni", background="#0f172a", text="#fde68a"), "#2563eb")
    assert ok.text == "#fde68a" and not ok.text_forced


def test_validation():
    with pytest.raises(ValidationError):
        ExportTheme(key="x", name="X", surface="#111111")  # fond du contenu sombre
    with pytest.raises(ValidationError):
        ExportTheme(key="Pas une clé", name="X")
    with pytest.raises(ValidationError):
        ExportThemes(items=[ExportTheme(key="a", name="A"), ExportTheme(key="a", name="B")])
    with pytest.raises(ValidationError):
        ExportThemes(items=[])
    # Un défaut inconnu retombe sur le premier thème
    assert ExportThemes(items=[ExportTheme(key="a", name="A")], default="zz").default == "a"


async def test_reglages_et_droits(ctx):
    lecteur, _ = await login("lecteur")
    pub = (await lecteur.get("/api/settings")).json()
    assert [t["key"] for t in pub["exports"]["items"]][:2] == ["classique", "nuit"]
    assert pub["exports"]["default"] == "classique"

    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    items = pub["exports"]["items"] + [
        {
            "key": "charte",
            "name": "Charte client",
            "style": "degrade",
            "background": "#7C3AED",
            "background2": "#DB2777",
            "direction": "horizontal",
            "accent": "#7c3aed",
            "font": "georgia",
        }
    ]
    r = await admin.put("/api/admin/settings", json={"exports": {"items": items, "default": "charte"}}, headers=h)
    assert r.status_code == 200, r.text
    saved = r.json()["exports"]
    assert saved["default"] == "charte" and saved["items"][-1]["background"] == "#7c3aed"
    assert "exports" in r.json()["customized"]

    bad = {"exports": {"items": [{"key": "x", "name": "X", "surface": "#000000"}], "default": "x"}}
    assert (await admin.put("/api/admin/settings", json=bad, headers=h)).status_code == 422
    # Un lecteur ne modifie pas les thèmes
    assert (await lecteur.put("/api/admin/settings", json={"exports": saved})).status_code in (401, 403)

    r = await admin.delete("/api/admin/settings/exports", headers=h)
    assert r.status_code == 200 and r.json()["exports"]["default"] == "classique"


def _fond(prs) -> set[str]:
    """Couleurs de fond des diapositives (fond uni) ou 'degrade'."""
    out = set()
    for slide in prs.slides:
        fill = slide.background.fill
        if fill.type == 1:  # MSO_FILL.SOLID
            out.add(str(fill.fore_color.rgb).lower())
        elif fill.type == 3:  # MSO_FILL.GRADIENT
            out.add("degrade")
    return out


def _polices(prs) -> set[str]:
    names = set()
    for slide in prs.slides:
        for sh in slide.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    names.update(r.font.name for r in p.runs if r.font.name)
    return names


async def test_powerpoint_selon_le_theme(ctx):
    pid, chef, h, _ = await _prepare(ctx)
    r = await chef.post(f"/api/projects/{pid}/exports/pptx", json={"theme": "nuit"}, headers=h)
    assert r.status_code == 200, r.text
    prs = Presentation(io.BytesIO(r.content))
    assert "0f172a" in _fond(prs)

    custom = {
        "key": "essai",
        "name": "Essai",
        "style": "degrade",
        "background": "#065f46",
        "background2": "#0ea5e9",
        "font": "verdana",
    }
    r = await chef.post(f"/api/projects/{pid}/exports/pptx", json={"theme_custom": custom}, headers=h)
    assert r.status_code == 200, r.text
    prs = Presentation(io.BytesIO(r.content))
    assert _fond(prs) == {"degrade"}
    assert _polices(prs) == {"Verdana"}

    # Classique par défaut : fond blanc, police d'origine
    r = await chef.get(f"/api/projects/{pid}/exports/pptx")
    prs = Presentation(io.BytesIO(r.content))
    assert "degrade" not in _fond(prs) and _polices(prs) == {"Calibri"}

    # Thème inconnu : celui par défaut
    assert (await chef.get(f"/api/projects/{pid}/exports/pptx?theme=inconnu")).status_code == 200

    # Ajustement à l'export coupé par l'administrateur
    admin, csrf = await login("admin")
    themes = (await admin.get("/api/admin/settings")).json()["exports"]
    themes["allow_custom"] = False
    r = await admin.put("/api/admin/settings", json={"exports": themes}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    r = await chef.post(f"/api/projects/{pid}/exports/pptx", json={"theme_custom": custom}, headers=h)
    assert r.status_code == 403


async def test_pdf_excel_et_rapport_selon_le_theme(ctx):
    pid, chef, h, _ = await _prepare(ctx)
    r = await chef.post(f"/api/projects/{pid}/exports/pdf", json={"theme": "ocean"}, headers=h)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"

    r = await chef.post(f"/api/projects/{pid}/exports/xlsx", json={"theme": "corail"}, headers=h)
    assert r.status_code == 200, r.text
    wb = _classeur(r.content)
    ws = wb["Synthèse"]
    assert ws["B2"].fill.fgColor.rgb.lower().endswith("fff7ed")  # couleur 1 de « Diagonale corail »
    assert ws["M2"].fill.fgColor.rgb.lower().endswith("ea580c")  # couleur 2 sur le bord droit
    assert ws["B2"].font.name == "Trebuchet MS"

    r = await chef.get(f"/api/projects/{pid}/report.pdf?theme=nuit")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"

    gen = app.dependency_overrides[get_db]()
    db = await gen.__anext__()
    rows = (
        await db.execute(select(AuditLog.after).where(AuditLog.action.in_(("export_pdf", "export_xlsx", "report_pdf"))))
    ).scalars()
    assert {"ocean", "corail", "nuit"} <= {a.get("theme") for a in rows}
    await gen.aclose()
