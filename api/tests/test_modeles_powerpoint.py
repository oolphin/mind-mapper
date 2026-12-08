"""Modèles PowerPoint de la société : import contrôlé, gestion, exports construits dessus."""

import copy
import io
import zipfile

import pytest
from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Inches
from sqlalchemy import select

from app.db import get_db
from app.exports import templates
from app.main import app
from app.models import AuditLog

from .conftest import login
from .test_exports import _classeur, _prepare

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
ACCENT = "0b5d3b"
LOGO = "Logo société"


def _modele(slides: int = 1) -> bytes:
    """Petit modèle « maison » : couleur principale verte, polices Georgia / Verdana, logo sur le masque."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    theme = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(theme.blob)
    root.find(f".//{{{A}}}accent1/{{{A}}}srgbClr").set("val", ACCENT.upper())
    root.find(f".//{{{A}}}majorFont/{{{A}}}latin").set("typeface", "Georgia")
    root.find(f".//{{{A}}}minorFont/{{{A}}}latin").set("typeface", "Verdana")
    theme._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)  # noqa: SLF001
    # Une forme dessinée sur une diapositive de brouillon, recopiée dans le masque
    scratch = prs.slides.add_slide(prs.slide_layouts[6])
    logo = scratch.shapes.add_textbox(Inches(11), Inches(6.9), Inches(2), Inches(0.4))
    logo.name = LOGO
    logo.text_frame.text = "MAISON"
    prs.slide_master.shapes._spTree.append(copy.deepcopy(logo._element))  # noqa: SLF001
    sp_id = prs.slides._sldIdLst[0]  # noqa: SLF001
    prs.part.drop_rel(sp_id.rId)
    prs.slides._sldIdLst.remove(sp_id)  # noqa: SLF001
    for _ in range(slides):
        s = prs.slides.add_slide(prs.slide_layouts[0])
        s.shapes.title.text = "Diapositive d'exemple"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _retouche(data: bytes, *, add: dict[str, bytes] | None = None, change: dict[str, bytes] | None = None) -> bytes:
    """Recompose l'archive en ajoutant ou remplaçant des parties."""
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for item in src.infolist():
            z.writestr(item.filename, (change or {}).get(item.filename, src.read(item.filename)))
        for name, raw in (add or {}).items():
            z.writestr(name, raw)
    return out.getvalue()


def test_controle_accepte_un_modele_sain():
    got = templates.inspect(_modele(), "Maison.pptx")
    info = got.info
    assert info["ratio"] == "16:9" and info["slides"] == 1
    assert info["colors"]["accent1"] == f"#{ACCENT}"
    assert info["fonts"] == {"major": "Georgia", "minor": "Verdana"}
    assert info["layouts"][info["cover"]]["placeholders"].count("center_title") == 1
    assert "title" in info["layouts"][info["content"]]["placeholders"]
    assert len(got.sha256) == 64


def test_potx_reconnu_et_normalise():
    data = _modele()
    ct = zipfile.ZipFile(io.BytesIO(data)).read("[Content_Types].xml")
    potx = _retouche(data, change={"[Content_Types].xml": ct.replace(b"presentation.main+xml", b"template.main+xml")})
    info = templates.inspect(potx, "charte.POTX").info
    assert info["layouts"]


@pytest.mark.parametrize(
    ("name", "build", "needle"),
    [
        ("macro.pptm", lambda d: d, ".potx et .pptx"),
        ("texte.pptx", lambda d: b"pas un zip du tout", "pas un modèle PowerPoint"),
        ("macro.pptx", lambda d: _retouche(d, add={"ppt/vbaProject.bin": b"\x00" * 64}), "macros"),
        ("chemin.pptx", lambda d: _retouche(d, add={"../../etc/passwd": b"x"}), "archive anormale"),
        (
            "doctype.pptx",
            lambda d: _retouche(
                d,
                change={
                    "[Content_Types].xml": b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><Types/>',
                },
            ),
            "XML non autorisé",
        ),
        (
            "externe.pptx",
            lambda d: _retouche(
                d,
                change={
                    "ppt/slides/_rels/slide1.xml.rels": zipfile.ZipFile(io.BytesIO(d))
                    .read("ppt/slides/_rels/slide1.xml.rels")
                    .replace(
                        b"</Relationships>",
                        b'<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                        b'relationships/image" Target="http://exemple.invalid/a.png" TargetMode="External"/>'
                        b"</Relationships>",
                    )
                },
            ),
            "extérieur",
        ),
    ],
)
def test_controle_refuse(name, build, needle):
    with pytest.raises(templates.TemplateError) as err:
        templates.inspect(build(_modele()), name)
    assert needle in str(err.value)


def test_bombe_zip_refusee():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", b"<Types/>")
        z.writestr("ppt/media/vide.xml", b"0" * (60 * 1024 * 1024))
    with pytest.raises(templates.TemplateError, match="archive anormale"):
        templates.inspect(out.getvalue(), "bombe.pptx")


async def _importe(admin, csrf, data: bytes, filename="Charte Maison.pptx"):
    return await admin.post(
        f"/api/admin/export-templates?filename={filename}",
        content=data,
        headers={"X-CSRF-Token": csrf, "Content-Type": "application/octet-stream"},
    )


async def test_gestion_et_droits(ctx):
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    chef, csrf_chef = await login("chef")

    # Seul un administrateur importe
    r = await chef.post(
        "/api/admin/export-templates?filename=a.pptx", content=_modele(), headers={"X-CSRF-Token": csrf_chef}
    )
    assert r.status_code in (401, 403)

    r = await _importe(admin, csrf, _modele())
    assert r.status_code == 201, r.text
    tpl = r.json()[0]
    assert tpl["name"] == "Charte Maison" and tpl["info"]["fonts"]["minor"] == "Verdana"
    tid = tpl["id"]

    # Tout utilisateur connecté voit la liste (pour le bouton Exporter)
    assert [x["id"] for x in (await chef.get("/api/export-templates")).json()] == [tid]

    # Renommer, choisir les dispositions, le panneau
    r = await admin.put(
        f"/api/admin/export-templates/{tid}",
        json={"name": "Charte 2027", "cover_layout": 0, "content_layout": 5, "panel": True},
        headers=h,
    )
    assert r.status_code == 200, r.text
    got = r.json()[0]
    assert (got["name"], got["cover_layout"], got["content_layout"], got["panel"]) == ("Charte 2027", 0, 5, True)
    r = await admin.put(f"/api/admin/export-templates/{tid}", json={"content_layout": 99}, headers=h)
    assert r.status_code == 422
    r = await admin.put(f"/api/admin/export-templates/{tid}", json={"auto_layouts": True}, headers=h)
    assert r.json()[0]["content_layout"] is None
    assert (await chef.put(f"/api/admin/export-templates/{tid}", json={"name": "x"}, headers=h)).status_code in (
        401,
        403,
    )

    # Remplacer le fichier : refusé s'il contient des macros, accepté sinon
    bad = _retouche(_modele(), add={"ppt/vbaProject.bin": b"\x00" * 64})
    r = await admin.put(
        f"/api/admin/export-templates/{tid}/file?filename=b.pptx", content=bad, headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 422 and "macros" in r.json()["detail"]
    r = await admin.put(
        f"/api/admin/export-templates/{tid}/file?filename=nouvelle.pptx",
        content=_modele(slides=3),
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200 and r.json()[0]["filename"] == "nouvelle.pptx"
    assert r.json()[0]["info"]["slides"] == 3

    # Télécharger l'original
    r = await admin.get(f"/api/admin/export-templates/{tid}/file")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert (await chef.get(f"/api/admin/export-templates/{tid}/file")).status_code in (401, 403)

    # Un fichier vide et un fichier trop gros sont refusés
    assert (await _importe(admin, csrf, b"")).status_code == 422
    big = await _importe(admin, csrf, b"0" * (templates.MAX_BYTES + 10))
    assert big.status_code == 413

    # Défaut des exports sur le modèle, puis suppression : le défaut revient à un thème
    themes = (await admin.get("/api/admin/settings")).json()["exports"]
    themes["default"] = f"modele:{tid}"
    r = await admin.put("/api/admin/settings", json={"exports": themes}, headers=h)
    assert r.status_code == 200 and r.json()["exports"]["default"] == f"modele:{tid}"
    r = await admin.delete(f"/api/admin/export-templates/{tid}", headers=h)
    assert r.status_code == 200 and r.json() == []
    assert (await admin.get("/api/admin/settings")).json()["exports"]["default"] == "classique"

    gen = app.dependency_overrides[get_db]()
    db = await gen.__anext__()
    actions = set((await db.execute(select(AuditLog.action).where(AuditLog.action.like("export_template%")))).scalars())
    await gen.aclose()
    assert {
        "export_template_add",
        "export_template_update",
        "export_template_replace",
        "export_template_delete",
    } <= actions


def _noms_masque(prs) -> set[str]:
    return {sh.name for sh in prs.slide_master.shapes}


async def test_exports_construits_sur_le_modele(ctx):
    pid, chef, h, _ = await _prepare(ctx)
    admin, csrf = await login("admin")
    r = await _importe(admin, csrf, _modele(slides=2))
    tid = r.json()[0]["id"]

    r = await chef.post(f"/api/projects/{pid}/exports/pptx", json={"template": tid}, headers=h)
    assert r.status_code == 200, r.text
    prs = Presentation(io.BytesIO(r.content))
    assert LOGO in _noms_masque(prs)  # masque de la société gardé
    assert prs.slide_width == Inches(13.333)
    titles = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    assert "Diapositive d'exemple" not in titles  # exemples retirés
    assert len(prs.slides) > 4
    # Les zones vides du modèle sont retirées, les polices viennent du thème du modèle
    for slide in prs.slides:
        for ph in slide.placeholders:
            assert ph.text_frame.text.strip(), (slide.slide_layout.name, ph.name)
            for p in ph.text_frame.paragraphs:
                assert all(run.font.name is None for run in p.runs)

    # Même chose avec la clé de choix « modele:<id> » et en GET
    r = await chef.get(f"/api/projects/{pid}/exports/pptx?theme=modele:{tid}")
    assert r.status_code == 200 and LOGO in _noms_masque(Presentation(io.BytesIO(r.content)))

    # Excel et PDF prennent la couleur principale du modèle
    r = await chef.post(f"/api/projects/{pid}/exports/xlsx", json={"template": tid}, headers=h)
    assert r.status_code == 200, r.text
    ws = _classeur(r.content)["Synthèse"]
    colors = {
        (c.fill.fgColor.rgb or "").lower()[-6:] for row in ws.iter_rows(min_row=1, max_row=12) for c in row if c.fill
    }
    assert ACCENT in colors
    r = await chef.post(f"/api/projects/{pid}/exports/pdf", json={"template": tid}, headers=h)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    r = await chef.get(f"/api/projects/{pid}/report.pdf?theme=modele:{tid}")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"

    # Modèle par défaut : utilisé quand on ne choisit rien ; un thème choisi passe devant
    themes = (await admin.get("/api/admin/settings")).json()["exports"]
    themes["default"] = f"modele:{tid}"
    assert (
        await admin.put("/api/admin/settings", json={"exports": themes}, headers={"X-CSRF-Token": csrf})
    ).status_code == 200
    r = await chef.get(f"/api/projects/{pid}/exports/pptx")
    assert LOGO in _noms_masque(Presentation(io.BytesIO(r.content)))
    r = await chef.get(f"/api/projects/{pid}/exports/pptx?theme=nuit")
    assert LOGO not in _noms_masque(Presentation(io.BytesIO(r.content)))

    # Modèle inconnu : l'export se fait quand même, sur le thème par défaut
    r = await chef.post(
        f"/api/projects/{pid}/exports/pptx", json={"template": "00000000-0000-0000-0000-000000000000"}, headers=h
    )
    assert r.status_code == 200

    gen = app.dependency_overrides[get_db]()
    db = await gen.__anext__()
    rows = (await db.execute(select(AuditLog.after).where(AuditLog.action == "export_pptx"))).scalars()
    assert "modele:Charte Maison" in {a.get("theme") for a in rows}
    await gen.aclose()
