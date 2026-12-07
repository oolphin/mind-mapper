from .conftest import login
from .test_suppressions import _tree


async def test_mes_taches(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    tech, csrf_t = await login("tech")
    me_tech = (await tech.get("/api/auth/me")).json()["user"]["id"]

    # Rien de confié : liste vide
    assert (await tech.get("/api/me/tasks")).json() == []

    r = await chef.put(f"/api/projects/{pid}/nodes/{sub['id']}/assignees/{me_tech}", json={"is_lead": True}, headers=h)
    assert r.status_code == 200, r.text
    tasks = (await tech.get("/api/me/tasks")).json()
    assert [t["id"] for t in tasks] == [sub["id"]]
    t = tasks[0]
    assert t["project_code"] == "LYO-REIP"
    assert t["path"] == [root["title"], child["title"]]
    assert t["is_lead"] is True and t["can_status"] is True

    # Le statut se change ensuite par la route habituelle, avec la version rendue
    r = await tech.patch(
        f"/api/projects/{pid}/nodes/{sub['id']}",
        json={"version": t["version"], "status": "en_cours"},
        headers={"X-CSRF-Token": csrf_t},
    )
    assert r.status_code == 200
    assert (await tech.get("/api/me/tasks")).json()[0]["status"] == "en_cours"

    # Intervention à la corbeille : ses tâches disparaissent de la liste
    r = await chef.delete(f"/api/projects/{pid}", params={"confirm": "LYO-REIP"}, headers=h)
    assert r.status_code == 204
    assert (await tech.get("/api/me/tasks")).json() == []


async def test_limites_du_tableau(ctx):
    pid = ctx["project"]
    url = f"/api/projects/{pid}/board"
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    assert (await chef.get(url)).json() == {"wip": {}}

    r = await chef.put(url, json={"wip": {"en_cours": 3, "a_faire": None}}, headers=h)
    assert r.status_code == 200 and r.json() == {"wip": {"en_cours": 3}}
    assert (await chef.get(url)).json() == {"wip": {"en_cours": 3}}

    for bad in ({"en_cours": 0}, {"en_cours": 1000}, {"inconnu": 2}):
        assert (await chef.put(url, json={"wip": bad}, headers=h)).status_code == 422

    # Les limites valent pour toute l'équipe : le technicien les voit mais ne les change pas
    tech, csrf_t = await login("tech")
    assert (await tech.get(url)).json() == {"wip": {"en_cours": 3}}
    r = await tech.put(url, json={"wip": {"en_cours": 9}}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403

    # Un non-membre ne voit rien
    ext, _ = await login("externe")
    assert (await ext.get(url)).status_code == 404


async def test_limites_suivent_l_export(ctx):
    import json

    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    await chef.put(f"/api/projects/{pid}/board", json={"wip": {"en_cours": 4}}, headers=h)
    data = (await chef.get(f"/api/projects/{pid}/export")).json()
    assert data["project"]["board"] == {"wip": {"en_cours": 4}}
    new = (await chef.post("/api/projects/import", content=json.dumps(data), headers=h)).json()["id"]
    assert (await chef.get(f"/api/projects/{new}/board")).json() == {"wip": {"en_cours": 4}}

    # Un fichier d'avant la vue Tableau s'importe toujours, sans limite
    data["project"].pop("board")
    new = (await chef.post("/api/projects/import", content=json.dumps(data), headers=h)).json()["id"]
    assert (await chef.get(f"/api/projects/{new}/board")).json() == {"wip": {}}
