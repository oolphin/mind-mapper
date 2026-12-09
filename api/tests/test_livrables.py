"""Livrables : modèles d'origine, édition, rendu des champs, PDF et Word, versions livrées."""

import io

from docx import Document
from pypdf import PdfReader

from app.deliverables.context import Ctx, Table
from app.deliverables.render import parse, render, runs

from .conftest import login


async def _setup(pid):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    phase = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "Bascule"}, headers=h
        )
    ).json()
    task = (
        await chef.post(
            f"/api/projects/{pid}/nodes",
            json={"parent_id": phase["id"], "kind": "tache", "title": "Migrer le DHCP"},
            headers=h,
        )
    ).json()
    await chef.patch(
        f"/api/projects/{pid}/nodes/{task['id']}",
        json={"version": task["version"], "rollback_plan": "Rallumer l'ancien serveur DHCP", "rollback_min": 20},
        headers=h,
    )
    return chef, h


async def _template(client, kind="dat", lang="fr") -> dict:
    rows = (await client.get("/api/doc-templates")).json()
    return next(t for t in rows if t["kind"] == kind and t["lang"] == lang)


async def test_modeles_d_origine_et_administration(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    rows = (await chef.get("/api/doc-templates")).json()
    keys = {t["builtin"] for t in rows}
    assert {"dat:fr", "dex:fr", "retour_arriere:fr", "rfc:fr", "dat:en"} <= keys
    # Deuxième lecture : pas de doublon
    assert len((await chef.get("/api/doc-templates")).json()) == len(rows)
    dat = await _template(chef)
    # Le chef de projet ne modifie pas les modèles
    r = await chef.patch(f"/api/doc-templates/{dat['id']}", json={"version": dat["version"], "body": "x"}, headers=h)
    assert r.status_code == 403

    admin, ca = await login("admin")
    ha = {"X-CSRF-Token": ca}
    r = await admin.patch(
        f"/api/doc-templates/{dat['id']}",
        json={"version": dat["version"], "body": "# Notre DAT\n\n{{projet.titre}}", "lang": "en"},
        headers=ha,
    )
    t = r.json()
    assert t["modified"] is True and t["lang"] == "fr"  # la langue d'un modèle d'origine ne change pas
    assert (await admin.delete(f"/api/doc-templates/{dat['id']}", headers=ha)).status_code == 409
    t = (await admin.post(f"/api/doc-templates/{dat['id']}/reset", headers=ha)).json()
    assert t["modified"] is False and "{{tableau:adressage}}" in t["body"]

    r = await admin.post(
        "/api/doc-templates",
        json={"kind": "autre", "name": "Note de bascule", "body": "# Note\n\nBonjour {{projet.chefs}}"},
        headers=ha,
    )
    assert r.status_code == 201
    mine = r.json()
    assert (await admin.delete(f"/api/doc-templates/{mine['id']}", headers=ha)).status_code == 204

    fields = (await chef.get("/api/doc-templates/fields")).json()
    assert any(f["key"] == "tableau:adressage" and f["kind"] == "bloc" for f in fields)


async def test_livrable_rempli_pdf_word_et_version_livree(ctx):
    pid = ctx["project"]
    chef, h = await _setup(pid)
    tpl = await _template(chef, "retour_arriere")
    r = await chef.post(f"/api/projects/{pid}/docs", json={"template_id": tpl["id"]}, headers=h)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "brouillon" and doc["doc_version"] == "0.1"

    # Le technicien lit mais n'écrit pas
    tech, ct = await login("tech")
    assert (await tech.get(f"/api/projects/{pid}/docs")).json()["can_edit"] is False
    r = await tech.patch(
        f"/api/projects/{pid}/docs/{doc['id']}",
        json={"version": doc["version"], "title": "x"},
        headers={"X-CSRF-Token": ct},
    )
    assert r.status_code == 403

    prev = (await chef.get(f"/api/projects/{pid}/docs/{doc['id']}/preview", params={"tz": "Europe/Paris"})).json()
    assert prev["unknown"] == []
    tables = [b for b in prev["blocks"] if b["t"] == "table"]
    rollback = tables[0]
    assert rollback["r"][0][1] == "Migrer le DHCP" and "Rallumer" in rollback["r"][0][2]
    assert rollback["r"][0][3] == "20 min"

    # Texte retouché pour l'intervention, avec un champ inconnu signalé
    r = await chef.patch(
        f"/api/projects/{pid}/docs/{doc['id']}",
        json={
            "version": doc["version"],
            "body": "# Retour\n\n{{projet.code}} {{projet.inconnu}}\n\n{{tableau:adressage}}",
        },
        headers=h,
    )
    doc = r.json()
    prev = (await chef.get(f"/api/projects/{pid}/docs/{doc['id']}/preview")).json()
    assert prev["unknown"] == ["projet.inconnu"]
    assert prev["blocks"][1]["x"].startswith("LYO-REIP")
    assert prev["blocks"][2]["r"][0][:3] == ["Serveurs", "192.168.10.0/24", "10.69.20.0/24"]
    # On ne livre pas un document avec un champ inconnu
    r = await chef.post(f"/api/projects/{pid}/docs/{doc['id']}/deliver", json={}, headers=h)
    assert r.status_code == 422

    body = "# Retour\n\n**{{projet.code}}** : {{projet.titre}}\n\n- point un\n  - sous-point\n\n{{tableau:adressage}}"
    doc = (
        await chef.patch(
            f"/api/projects/{pid}/docs/{doc['id']}", json={"version": doc["version"], "body": body}, headers=h
        )
    ).json()

    r = await chef.get(f"/api/projects/{pid}/docs/{doc['id']}/file", params={"format": "pdf"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    assert "LYO-REIP" in text and "10.69.20.0/24" in text

    r = await chef.get(f"/api/projects/{pid}/docs/{doc['id']}/file", params={"format": "docx", "theme": "nuit"})
    assert r.status_code == 200 and "LYO-REIP" in r.headers["content-disposition"]
    word = Document(io.BytesIO(r.content))
    heads = [p.text for p in word.paragraphs if p.style.name.startswith("Heading")]
    assert heads == ["Retour"]
    assert any(p.style.name == "List Bullet 2" for p in word.paragraphs)
    cells = [c.text for t in word.tables for row in t.rows for c in row.cells]
    assert "10.69.20.0/24" in cells

    # Livraison : version figée
    r = await chef.post(
        f"/api/projects/{pid}/docs/{doc['id']}/deliver",
        json={"doc_version": "1.0", "note": "Remis au client"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["status"] == "livre" and doc["revisions"][0]["doc_version"] == "1.0"
    # Le texte bouge ensuite : la version livrée ne change pas
    await chef.patch(
        f"/api/projects/{pid}/docs/{doc['id']}", json={"version": doc["version"], "body": "# Autre"}, headers=h
    )
    r = await chef.get(f"/api/projects/{pid}/docs/{doc['id']}/file", params={"format": "docx", "revision": 1})
    word = Document(io.BytesIO(r.content))
    assert [p.text for p in word.paragraphs if p.style.name.startswith("Heading")] == ["Retour"]
    assert "v1.0" in r.headers["content-disposition"]
    r = await chef.get(f"/api/projects/{pid}/docs/{doc['id']}/file", params={"format": "pdf", "revision": 9})
    assert r.status_code == 404

    # Un étranger à l'intervention ne voit rien
    ext, _ = await login("externe")
    assert (await ext.get(f"/api/projects/{pid}/docs")).status_code == 404

    assert (await chef.delete(f"/api/projects/{pid}/docs/{doc['id']}", headers=h)).status_code == 204


async def test_fiche_de_changement(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    ch = (
        await chef.post(f"/api/projects/{pid}/changes", json={"title": "Bascule", "prefill": False}, headers=h)
    ).json()
    await chef.patch(
        f"/api/changes/{ch['id']}",
        json={"version": ch["version"], "description": "Première ligne\n\n- étape 1\n- étape 2", "risk_impact": 4},
        headers=h,
    )
    tpl = await _template(chef, "rfc")
    doc = (
        await chef.post(f"/api/projects/{pid}/docs", json={"template_id": tpl["id"], "change_id": ch["id"]}, headers=h)
    ).json()
    assert doc["change_ref"] == "RFC-001"
    prev = (await chef.get(f"/api/projects/{pid}/docs/{doc['id']}/preview")).json()
    assert prev["unknown"] == []
    first = prev["blocks"][1]
    assert first["t"] == "table" and ["Référence", "RFC-001"] in first["r"]
    assert any(b["t"] == "ul" and b["items"][0][1] == "étape 1" for b in prev["blocks"])

    # Aperçu d'un modèle en cours d'écriture, sur une intervention visible
    r = await chef.post(
        "/api/doc-templates/preview",
        json={"body": "{{changement.ref}} · {{date}}", "project_id": str(pid), "change_id": ch["id"]},
        headers=h,
    )
    assert r.json()["blocks"][0]["x"].startswith("RFC-001 · ")


def test_rendu_markdown():
    ctx = Ctx(lang="fr", values={"projet.titre": "A {{date}} B"}, texts={"x": ""})
    ctx.tables["tableau:t"] = Table(["Col"], [["v"]])
    out = render("# Titre\n{{projet.titre}} et {{x}}\n\n{{tableau:t}}\n\n1. un\n2. deux\n\n> note\n---", ctx)
    kinds = [b["t"] for b in out.blocks]
    assert kinds == ["h", "p", "table", "ol", "quote", "hr"]
    # Une valeur qui contient « {{ » n'est pas relue comme un champ
    assert out.blocks[1]["x"] == "A {{date}} B et —"
    assert parse("| a | b |\n|---|---|\n| 1 |")[0]["r"] == [["1", ""]]
    assert runs("x **g** *i* `c`") == [("", "x "), ("b", "g"), ("", " "), ("i", "i"), ("", " "), ("c", "c")]
