"""Modules facultatifs : coûts et portefeuille."""

from .conftest import login
from .test_suppressions import _tree


async def _enable(costs: bool = True, portfolio: bool = True, **cost_opts):
    admin, csrf = await login("admin")
    body = {"modules": {"costs": {"enabled": costs, **cost_opts}, "portfolio": {"enabled": portfolio}}}
    r = await admin.put("/api/admin/settings", json=body, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    return admin, csrf


async def _users(admin):
    return {u["email"]: u["id"] for u in (await admin.get("/api/admin/users")).json()}


async def test_modules_coupes_par_defaut(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    s = (await chef.get("/api/settings")).json()
    assert s["modules"] == {"costs": False, "portfolio": False, "currency": "EUR", "costs_visible_to": "chefs"}
    assert (await chef.get(f"/api/projects/{pid}/costs")).status_code == 404
    assert (await chef.get("/api/portfolio")).status_code == 404
    # Aucune trace des montants dans la carte
    root, _, _ = await _tree(chef, csrf, pid)
    assert "cost_planned" not in root and "budget" not in (await chef.get("/api/projects")).json()[0]


async def test_calcul_des_couts(ctx):
    pid = ctx["project"]
    admin, csrf_a = await _enable(default_rate=40, currency="xof")
    ids = await _users(admin)
    # Taux du chef réglé par l'administrateur ; le technicien prend le taux par défaut
    r = await admin.put(
        f"/api/admin/rates/{ids['chef@exemple.fr']}", json={"rate": 60}, headers={"X-CSRF-Token": csrf_a}
    )
    assert r.status_code == 200 and r.json()["rate"] == 60
    assert (await admin.get("/api/settings")).json()["modules"]["currency"] == "XOF"

    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    # Sous-tâche de 2 h confiée au chef et au technicien : 2 × 60 + 2 × 40 = 200 prévus
    await chef.patch(f"/api/projects/{pid}/nodes/{sub['id']}", json={"duration_min": 120, "version": 1}, headers=h)
    for who in ("chef@exemple.fr", "tech@exemple.fr"):
        await chef.put(f"/api/projects/{pid}/nodes/{sub['id']}/assignees/{ids[who]}", json={}, headers=h)
    # La tâche maître a une durée aussi : elle n'est pas comptée (ses sous-tâches le sont déjà)
    await chef.patch(f"/api/projects/{pid}/nodes/{child['id']}", json={"duration_min": 600, "version": 1}, headers=h)
    # Matériel sur la phase
    r = await chef.put(
        f"/api/projects/{pid}/nodes/{root['id']}/costs", json={"cost_planned": 1000, "cost_actual": 1200.5}, headers=h
    )
    assert r.status_code == 200, r.text
    assert r.json()["planned_total"] == 1200 and r.json()["actual_total"] == 1200.5

    r = await chef.put(f"/api/projects/{pid}/budget", json={"budget": 1300}, headers=h)
    assert r.status_code == 200
    c = (await chef.get(f"/api/projects/{pid}/costs")).json()
    assert c["currency"] == "XOF" and c["can_edit"]
    t = c["totals"]
    assert t["planned"] == 1200 and t["labour_planned"] == 200 and t["fixed_actual"] == 1200.5
    # Rien de passé encore sur la sous-tâche : réel = 1200.5, prévision = 1200.5 + 200 > budget
    assert t["forecast"] == 1400.5 and t["state"] == "depasse"
    # Sous-tâche terminée sans temps saisi : le temps prévu compte comme passé
    node = next(n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json() if n["id"] == sub["id"])
    await chef.patch(
        f"/api/projects/{pid}/nodes/{sub['id']}", json={"status": "termine", "version": node["version"]}, headers=h
    )
    c = (await chef.get(f"/api/projects/{pid}/costs")).json()
    n = {x["id"]: x for x in c["nodes"]}[sub["id"]]
    assert n["hours_assumed"] and n["labour_actual"] == 200
    # Temps passé : la feuille de temps est la seule source. 3 h pour le chef, 3 h pour le technicien,
    # chacun à son taux : 3 × 60 + 3 × 40 = 300.
    for who in ("chef@exemple.fr", "tech@exemple.fr"):
        r = await chef.post(
            f"/api/projects/{pid}/nodes/{sub['id']}/time",
            json={"user_id": ids[who], "day": "2027-03-12", "minutes": 180},
            headers=h,
        )
        assert r.status_code == 201, r.text
    c = (await chef.get(f"/api/projects/{pid}/costs")).json()
    n = {x["id"]: x for x in c["nodes"]}[sub["id"]]
    assert n["labour_actual"] == 300 and not n["hours_assumed"] and n["spent_min"] == 360
    assert n["hours_planned"] == 4 and n["hours_actual"] == 6
    # Le temps ne se saisit plus dans les coûts : le champ est ignoré
    r = await chef.put(f"/api/projects/{pid}/nodes/{sub['id']}/costs", json={"spent_min": 5}, headers=h)
    assert r.status_code == 200 and r.json()["spent_min"] == 360
    people = {p["name"]: p for p in (await chef.get(f"/api/projects/{pid}/costs")).json()["people"]}
    assert people["chef"]["rate"] == 60 and not people["chef"]["default_rate"]
    assert people["tech"]["rate"] == 40 and people["tech"]["default_rate"]

    # Montant négatif refusé
    bad = await chef.put(f"/api/projects/{pid}/nodes/{sub['id']}/costs", json={"cost_actual": -5}, headers=h)
    assert bad.status_code == 422


async def test_droits_sur_les_couts(ctx):
    pid = ctx["project"]
    admin, csrf_a = await _enable()
    tech, csrf_t = await login("tech")
    # Réservés aux chefs de projet d'origine
    assert (await tech.get(f"/api/projects/{pid}/costs")).status_code == 403
    r = await tech.put(f"/api/projects/{pid}/budget", json={"budget": 10}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403
    assert (await tech.get("/api/admin/rates")).status_code == 403
    externe, _ = await login("externe")
    assert (await externe.get(f"/api/projects/{pid}/costs")).status_code == 404
    # Ouverts à tous les membres : lecture seule pour le technicien
    await _enable(visible_to="membres")
    r = await tech.get(f"/api/projects/{pid}/costs")
    assert r.status_code == 200 and not r.json()["can_edit"]


async def test_portefeuille(ctx):
    pid = ctx["project"]
    await _enable(costs=False)
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    created = await chef.post("/api/projects", json={"code": "PAR-01", "title": "Paris", "kind": "mixte"}, headers=h)
    assert created.status_code == 201
    node = next(n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json() if n["id"] == sub["id"])
    await chef.patch(
        f"/api/projects/{pid}/nodes/{sub['id']}", json={"status": "bloque", "version": node["version"]}, headers=h
    )
    p = (await chef.get("/api/portfolio")).json()
    assert p["currency"] is None
    items = {i["code"]: i for i in p["items"]}
    assert set(items) == {"LYO-REIP", "PAR-01"}
    assert items["LYO-REIP"]["health"] == "rouge" and "bloque" in items["LYO-REIP"]["reasons"]
    assert items["LYO-REIP"]["costs"] is None
    assert items["PAR-01"]["health"] == "vert" and items["PAR-01"]["leads"] == ["chef"]
    # Le lecteur ne voit que ce à quoi il a accès
    lecteur, _ = await login("lecteur")
    assert [i["code"] for i in (await lecteur.get("/api/portfolio")).json()["items"]] == ["LYO-REIP"]

    # Avec les coûts : visibles du chef de projet, pas du lecteur
    await _enable()
    await chef.put(f"/api/projects/{pid}/budget", json={"budget": 500}, headers=h)
    items = {i["code"]: i for i in (await chef.get("/api/portfolio")).json()["items"]}
    assert items["LYO-REIP"]["costs"]["budget"] == 500
    assert (await lecteur.get("/api/portfolio")).json()["items"][0]["costs"] is None


async def test_export_garde_les_couts(ctx):
    pid = ctx["project"]
    await _enable()
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, _, _ = await _tree(chef, csrf, pid)
    await chef.put(f"/api/projects/{pid}/budget", json={"budget": 2500}, headers=h)
    await chef.put(f"/api/projects/{pid}/nodes/{root['id']}/costs", json={"cost_planned": 99.9}, headers=h)
    data = (await chef.get(f"/api/projects/{pid}/export")).json()
    assert data["project"]["budget"] == 2500
    assert any(n.get("cost_planned") == 99.9 for n in data["nodes"])
    assert all("spent_min" not in n for n in data["nodes"])


async def test_import_ancien_temps_passe(ctx):
    """Un fichier exporté avec l'ancien champ « temps passé » des coûts : repris en saisies."""
    pid = ctx["project"]
    admin, _ = await _enable(default_rate=50)
    me = (await _users(admin))["chef@exemple.fr"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, _, sub = await _tree(chef, csrf, pid)
    await chef.put(f"/api/projects/{pid}/nodes/{sub['id']}/assignees/{me}", json={}, headers=h)
    await chef.post(f"/api/projects/{pid}/nodes/{sub['id']}/time", json={"day": "2027-03-10", "minutes": 30}, headers=h)
    data = (await chef.get(f"/api/projects/{pid}/export")).json()
    assert [(t["day"], t["minutes"]) for t in data["time"]] == [("2027-03-10", 30)]
    # Réimport tel quel : la feuille de temps suit
    data["project"]["code"] = "COPIE-1"
    r = await chef.post("/api/projects/import", json=data, headers=h)
    assert r.status_code == 201, r.text
    copy = r.json()["id"]
    assert (await chef.get(f"/api/projects/{copy}/time")).json()["spent_min"] == 30
    # Ancien format : plus de lignes, un temps global de 26 h sur la tâche
    ref = next(n["ref"] for n in data["nodes"] if n["title"] == sub["title"])
    data["time"] = []
    for n in data["nodes"]:
        if n["ref"] == ref:
            n["spent_min"] = 26 * 60
            n["due_at"] = "2027-03-12T10:00:00+00:00"
    data["project"]["code"] = "COPIE-2"
    r = await chef.post("/api/projects/import", json=data, headers=h)
    assert r.status_code == 201, r.text
    copy = r.json()["id"]
    got = (await chef.get(f"/api/projects/{copy}/time")).json()
    assert sorted((e["day"], e["minutes"]) for e in got["entries"]) == [("2027-03-11", 120), ("2027-03-12", 1440)]
    c = (await chef.get(f"/api/projects/{copy}/costs")).json()
    assert c["totals"]["labour_actual"] == 26 * 50


async def test_rapport_avec_les_couts(ctx):
    from app import report

    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    assert (await chef.get(f"/api/projects/{pid}/report")).json()["costs"] is None
    await _enable()
    root, _, _ = await _tree(chef, csrf, pid)
    await chef.put(f"/api/projects/{pid}/budget", json={"budget": 1000}, headers=h)
    await chef.put(f"/api/projects/{pid}/nodes/{root['id']}/costs", json={"cost_actual": 250}, headers=h)
    data = (await chef.get(f"/api/projects/{pid}/report")).json()
    assert data["costs"]["totals"]["consumed_pct"] == 25
    html = report.render_html(data, statuses={}, app_name="Mind Mapper", accent="#123456", logo=None)
    assert "Coûts" in html and "250,00" in html
    # Le technicien lit le rapport, sans les montants
    tech, _ = await login("tech")
    assert (await tech.get(f"/api/projects/{pid}/report")).json()["costs"] is None


async def test_exports_avec_les_couts(ctx):
    import io

    from openpyxl import load_workbook
    from pptx import Presentation

    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, _ = await _tree(chef, csrf, pid)
    # Module coupé : pas de feuille Coûts
    book = load_workbook(io.BytesIO((await chef.get(f"/api/projects/{pid}/exports/xlsx")).content))
    assert "Coûts" not in book.sheetnames
    await _enable()
    await chef.put(f"/api/projects/{pid}/budget", json={"budget": 800}, headers=h)
    await chef.put(
        f"/api/projects/{pid}/nodes/{child['id']}/costs", json={"cost_planned": 300, "cost_actual": 120}, headers=h
    )
    book = load_workbook(io.BytesIO((await chef.get(f"/api/projects/{pid}/exports/xlsx")).content))
    ws = book["Coûts"]
    values = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
    assert "Tâche" in str(values) and any(isinstance(v, str) and v.startswith("=SUM(") for v in values)
    deck = Presentation(io.BytesIO((await chef.get(f"/api/projects/{pid}/exports/pptx")).content))
    texts = [sh.text_frame.text for sl in deck.slides for sh in sl.shapes if sh.has_text_frame]
    assert any("Coûts" in x for x in texts)
    # Le technicien exporte sans les montants
    tech, _ = await login("tech")
    book = load_workbook(io.BytesIO((await tech.get(f"/api/projects/{pid}/exports/xlsx")).content))
    assert "Coûts" not in book.sheetnames


async def test_pdf_avec_les_couts(ctx):
    pid = ctx["project"]
    await _enable()
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, _, _ = await _tree(chef, csrf, pid)
    await chef.put(f"/api/projects/{pid}/nodes/{root['id']}/costs", json={"cost_planned": 50}, headers=h)
    for url in (f"/api/projects/{pid}/exports/pdf", f"/api/projects/{pid}/report.pdf"):
        r = await chef.get(url)
        assert r.status_code == 200 and r.content[:4] == b"%PDF", url
