import json

from .conftest import login
from .test_suppressions import _tree


async def test_registres_saisie_et_droits(ctx):
    pid = ctx["project"]
    url = f"/api/projects/{pid}/entries"
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    assert (await chef.get(url)).json() == []

    # Un risque reçoit des valeurs par défaut sensées
    r = await chef.post(url, json={"kind": "risque", "title": "Coupure électrique"}, headers=h)
    assert r.status_code == 201, r.text
    risk = r.json()
    assert (risk["score_a"], risk["score_b"], risk["state"], risk["category"]) == (3, 3, "ouvert", "menace")

    r = await chef.patch(
        f"{url}/{risk['id']}", json={"version": risk["version"], "score_a": 5, "owner": "Camille"}, headers=h
    )
    assert r.status_code == 200 and r.json()["score_a"] == 5 and r.json()["owner"] == "Camille"
    # Version périmée : refus
    r = await chef.patch(f"{url}/{risk['id']}", json={"version": risk["version"], "score_b": 1}, headers=h)
    assert r.status_code == 409

    # Valeurs hors registre refusées
    for bad in (
        {"kind": "risque", "title": "x", "state": "soumis"},
        {"kind": "swot", "title": "x", "category": "menace"},
        {"kind": "partie_prenante", "title": "x", "score_a": 6},
        {"kind": "inconnu", "title": "x"},
    ):
        assert (await chef.post(url, json=bad, headers=h)).status_code == 422, bad

    # Applications et dépendances
    db_ = (
        await chef.post(url, json={"kind": "application", "title": "PostgreSQL", "category": "base"}, headers=h)
    ).json()
    app = (await chef.post(url, json={"kind": "application", "title": "ERP", "links": [db_["id"]]}, headers=h)).json()
    assert app["links"] == [db_["id"]]
    r = await chef.patch(f"{url}/{db_['id']}", json={"version": db_["version"], "links": [db_["id"]]}, headers=h)
    assert r.status_code == 422
    r = await chef.post(url, json={"kind": "risque", "title": "x", "links": [db_["id"]]}, headers=h)
    assert r.status_code == 422
    # Supprimer la base retire le lien de l'ERP
    assert (await chef.delete(f"{url}/{db_['id']}", headers=h)).status_code == 204
    erp = next(e for e in (await chef.get(url, params={"kind": "application"})).json() if e["title"] == "ERP")
    assert erp["links"] == []

    # Le technicien lit, mais ne modifie pas ; un non-membre ne voit rien
    tech, csrf_t = await login("tech")
    assert len((await tech.get(url)).json()) == 2
    r = await tech.post(url, json={"kind": "swot", "title": "Équipe rodée"}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403
    externe, _ = await login("externe")
    assert (await externe.get(url)).status_code == 404

    # En anglais, les refus sont traduits
    r = await chef.post(
        url, json={"kind": "swot", "title": "x", "category": "urgent"}, headers={**h, "Accept-Language": "en"}
    )
    assert r.json()["detail"] == "Unknown category for this register"


async def test_moscow_et_export(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, child, _ = await _tree(chef, csrf, pid)
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{child['id']}", json={"version": child["version"], "moscow": "must"}, headers=h
    )
    assert r.status_code == 200 and r.json()["moscow"] == "must"
    bad = await chef.patch(
        f"/api/projects/{pid}/nodes/{child['id']}", json={"version": r.json()["version"], "moscow": "may"}, headers=h
    )
    assert bad.status_code == 422

    url = f"/api/projects/{pid}/entries"
    base = (await chef.post(url, json={"kind": "application", "title": "Annuaire"}, headers=h)).json()
    await chef.post(url, json={"kind": "application", "title": "Messagerie", "links": [base["id"]]}, headers=h)
    await chef.post(url, json={"kind": "changement", "title": "Bascule DNS", "state": "approuve"}, headers=h)

    data = (await chef.get(f"/api/projects/{pid}/export")).json()
    assert {n["title"]: n["moscow"] for n in data["nodes"]}["Tâche"] == "must"
    refs = {e["title"]: e["ref"] for e in data["entries"]}
    mail = next(e for e in data["entries"] if e["title"] == "Messagerie")
    assert mail["links"] == [refs["Annuaire"]]

    r = await chef.post("/api/projects/import", content=json.dumps(data), headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["entries"] == 3
    new = r.json()["id"]
    copy = (await chef.get(f"/api/projects/{new}/entries")).json()
    ids = {e["title"]: e["id"] for e in copy}
    assert next(e for e in copy if e["title"] == "Messagerie")["links"] == [ids["Annuaire"]]
    assert next(e for e in copy if e["title"] == "Bascule DNS")["state"] == "approuve"
    nodes = (await chef.get(f"/api/projects/{new}/nodes")).json()
    assert {n["title"]: n["moscow"] for n in nodes}["Tâche"] == "must"

    # Un fichier avec une étape inconnue est refusé, sans rien créer
    data["entries"][0]["state"] = "perdu"
    r = await chef.post("/api/projects/import?check=true", content=json.dumps(data), headers=h)
    assert r.status_code == 422
