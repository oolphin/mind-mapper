from .conftest import login


async def test_intervention_migration_societe_avec_carte_de_depart(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    body = {"code": "FUSION-2027", "title": "Fusion des SI du groupe", "kind": "societe"}
    p = (await chef.post("/api/projects", json=body, headers=h)).json()
    assert p["kind"] == "societe"
    nodes = (await chef.get(f"/api/projects/{p['id']}/nodes")).json()
    titles = {n["title"] for n in nodes}
    assert {"Cadrage", "Migration", "Clôture", "Migration des comptes et de la messagerie"} <= titles
    assert not any("re-IP" in t for t in titles)

    vide = {"code": "VIDE", "title": "Sans modèle", "kind": "serveurs", "with_template": False}
    p2 = (await chef.post("/api/projects", json=vide, headers=h)).json()
    assert (await chef.get(f"/api/projects/{p2['id']}/nodes")).json() == []

    r = await chef.post("/api/projects", json={"code": "X1", "title": "Type inconnu", "kind": "inconnu"}, headers=h)
    assert r.status_code == 422
