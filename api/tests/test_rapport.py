import io

from pypdf import PdfReader

from app import report

from .conftest import login
from .test_transfert import _projet_complet


def _texte(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


async def _coche(chef, h, pid):
    nodes = (await chef.get(f"/api/projects/{pid}/nodes")).json()
    task = next(n for n in nodes if n["checklist"])
    item = task["checklist"][0]
    r = await chef.put(f"/api/projects/{pid}/checklist/{item['id']}", json={"is_done": True}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def test_apercu_du_rapport(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    await _projet_complet(chef, h, pid, ctx["plan"])
    task = await _coche(chef, h, pid)
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{task['id']}", json={"status": "bloque", "version": task["version"]}, headers=h
    )
    assert r.status_code == 200, r.text

    r = await chef.get(f"/api/projects/{pid}/report")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["can_edit"] is True
    assert data["progress"]["items"] == 2 and data["progress"]["items_done"] == 1
    assert data["progress"]["phases"][0]["title"] == "Phase"
    # Qui a coché, et quand
    items = data["checklists"][0]["items"]
    assert items[0]["done_by"] == "chef" and items[0]["done_at"]
    assert items[1]["done_by"] is None
    # Écarts relevés tout seuls : tâche bloquée
    assert "Tâche" in data["deviations"]["blocked"]
    assert data["addressing"]["mappings"][0]["hostname"] == "SRV-01"
    actions = [e["action"] for e in data["journal"]["entries"]]
    assert "Case cochée" in actions and "Tâche ajoutée" in actions

    # Le lecteur voit l'aperçu sans pouvoir modifier ; un non-membre ne voit rien
    lecteur, csrf_l = await login("lecteur")
    assert (await lecteur.get(f"/api/projects/{pid}/report")).json()["can_edit"] is False
    r = await lecteur.put(f"/api/projects/{pid}/report", json={"summary": "x"}, headers={"X-CSRF-Token": csrf_l})
    assert r.status_code == 403
    externe, _ = await login("externe")
    assert (await externe.get(f"/api/projects/{pid}/report")).status_code == 404
    assert (await externe.get(f"/api/projects/{pid}/report.pdf")).status_code == 404

    # En anglais, les libellés du journal suivent
    r = await chef.get(f"/api/projects/{pid}/report", headers={"Accept-Language": "en"})
    assert "Item ticked" in [e["action"] for e in r.json()["journal"]["entries"]]


async def test_textes_verrou_et_conflit(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    url = f"/api/projects/{pid}/report"
    body = {
        "summary": "  Bascule réussie.  ",
        "deviations": "Une baie arrivée en retard.",
        "recommendations": "",
        "signed_by_client": "M. Martin",
        "version": 0,
    }
    r = await chef.put(url, json=body, headers=h)
    assert r.status_code == 200, r.text
    rep = r.json()["report"]
    assert rep["summary"] == "Bascule réussie." and rep["recommendations"] is None and rep["version"] == 1

    # Deux personnes en même temps : la seconde est prévenue
    assert (await chef.put(url, json=body, headers=h)).status_code == 409

    # Verrouillé, plus rien ne bouge, sauf le déverrouillage
    r = await chef.put(url, json={**body, "version": 1, "locked": True}, headers=h)
    assert r.json()["report"]["locked"] is True
    r = await chef.put(url, json={**body, "summary": "autre", "version": 2, "locked": True}, headers=h)
    assert r.status_code == 409
    r = await chef.put(url, json={"summary": "effacé ?", "version": 2, "locked": False}, headers=h)
    assert r.status_code == 200
    rep = r.json()["report"]
    assert rep["locked"] is False and rep["summary"] == "Bascule réussie."


async def test_pdf(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    await _projet_complet(chef, h, pid, ctx["plan"])
    await _coche(chef, h, pid)
    await chef.put(
        f"/api/projects/{pid}/report",
        json={"summary": "Tout s'est bien passé <b>sans</b> HTML.", "deviations": "Retard d'une heure.", "version": 0},
        headers=h,
    )
    # Le lecteur aussi peut télécharger le rapport
    lecteur, _ = await login("lecteur")
    r = await lecteur.get(f"/api/projects/{pid}/report.pdf")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    assert 'filename="rapport-intervention-LYO-REIP-' in r.headers["content-disposition"]
    text = _texte(r.content)
    for expected in ("Rapport d'intervention", "Re-IP du site de Lyon", "Sauvegarde", "SRV-01", "10.69.20.5"):
        assert expected in text, expected
    assert "<b>sans</b>" in text  # le texte saisi est échappé, jamais interprété

    r = await lecteur.get(f"/api/projects/{pid}/report.pdf?lang=en")
    assert r.status_code == 200
    assert 'filename="intervention-report-LYO-REIP-' in r.headers["content-disposition"]
    assert "Intervention report" in _texte(r.content)

    # Heures dans le fuseau du navigateur ; un fuseau inconnu retombe sur UTC
    r = await lecteur.get(f"/api/projects/{pid}/report.pdf?tz=Europe/Paris")
    assert "heures de Europe/Paris" in _texte(r.content)
    r = await lecteur.get(f"/api/projects/{pid}/report.pdf?tz=Mars/Olympus")
    assert "heures de UTC" in _texte(r.content)


async def test_couleurs_de_la_personnalisation(ctx):
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    r = await admin.put(
        "/api/admin/settings",
        json={"branding": {"app_name": "Réseaux & Co", "accent": "#0f766e", "logo": None}},
        headers=h,
    )
    assert r.status_code == 200, r.text
    r = await admin.get(f"/api/projects/{ctx['project']}/report.pdf")
    assert r.status_code == 200
    assert "Réseaux & Co" in _texte(r.content)


def test_page_sans_ressource_exterieure():
    data = {
        "lang": "fr",
        "generated_at": "2026-12-07T10:00:00+00:00",
        "project": {
            "code": "X",
            "title": '<img src="http://exemple.invalid/x.png">',
            "kind": "mixte",
            "kind_label": "Autre",
            "status": "a_faire",
            "window_start": None,
            "window_end": None,
            "rollback_deadline": None,
            "leads": [],
        },
        "report": {
            "summary": None,
            "deviations": None,
            "recommendations": None,
            "signed_by_client": None,
            "signed_at": None,
            "locked": False,
            "version": 0,
        },
        "progress": {
            "tasks": 0,
            "done": 0,
            "percent": 0,
            "by_status": {"a_faire": 0},
            "items": 0,
            "items_done": 0,
            "items_percent": 0,
            "phases": [],
        },
        "deviations": {"blocked": [], "late": [], "keypoints": [], "blocking_items": [], "rollback": []},
        "incidents": [],
        "checklists": [],
        "addressing": {"plans": [], "mappings": []},
        "journal": {"total": 0, "entries": []},
    }
    page = report.render_html(data, app_name="MM", accent="#ff2e7e", logo=None, statuses={})
    assert "<img src=" not in page and "&lt;img" in page
    try:
        report._only_data_urls("file:///etc/passwd")
    except ValueError:
        pass
    else:
        raise AssertionError("un fichier local ne doit pas être lu")
    assert report.render_pdf(page).startswith(b"%PDF")


def test_encre_lisible():
    # Un accent très clair est assombri pour les chiffres écrits sur fond blanc
    ink = report._ink("#ffe066")
    assert (1.05) / (report._lum(ink) + 0.05) >= 4.5
