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
    assert t["checklist"] == [] and t["checklist_columns"] is None

    # La check-list suit, colonnes comprises, pour la cocher depuis « Mes tâches »
    body = {
        "columns": ["Serveur", "IP"],
        "items": [{"label": "srv1", "cells": ["srv1", "10.0.0.1"]}, {"label": "srv2", "cells": ["srv2", "10.0.0.2"]}],
    }
    r = await chef.post(f"/api/projects/{pid}/nodes/{sub['id']}/checklist/paste", json=body, headers=h)
    assert r.status_code == 201, r.text
    t = (await tech.get("/api/me/tasks")).json()[0]
    assert t["checklist_columns"] == ["Serveur", "IP"]
    assert [c["cells"] for c in t["checklist"]] == [["srv1", "10.0.0.1"], ["srv2", "10.0.0.2"]]
    assert (t["items_done"], t["items_total"]) == (0, 2)
    item = t["checklist"][1]["id"]
    r = await tech.put(
        f"/api/projects/{pid}/checklist/{item}", json={"is_done": True}, headers={"X-CSRF-Token": csrf_t}
    )
    assert r.status_code == 200, r.text
    t = (await tech.get("/api/me/tasks")).json()[0]
    assert [c["is_done"] for c in t["checklist"]] == [False, True] and t["items_done"] == 1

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


async def test_accueil(ctx):
    from datetime import UTC, datetime, timedelta

    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    tech, csrf_t = await login("tech")
    me_tech = (await tech.get("/api/auth/me")).json()["user"]["id"]
    now = datetime.now(UTC)
    week = {"start": (now - timedelta(days=3)).isoformat(), "end": (now + timedelta(days=4)).isoformat()}

    # Une tâche en retard, une à venir cette semaine, une terminée maintenant
    for node, due in ((sub, now - timedelta(days=1)), (child, now + timedelta(days=2))):
        r = await chef.put(f"/api/projects/{pid}/nodes/{node['id']}/assignees/{me_tech}", headers=h)
        assert r.status_code == 200, r.text
        body = {"version": r.json()["version"], "due_at": due.isoformat()}
        r = await chef.patch(f"/api/projects/{pid}/nodes/{node['id']}", json=body, headers=h)
        assert r.status_code == 200, r.text

    home = (await chef.get("/api/me/home", params=week)).json()
    tech_row = next(p for p in home["people"] if p["user_id"] == me_tech)
    assert (tech_row["overdue"], tech_row["upcoming"], tech_row["completed"]) == (1, 1, 0)

    t = next(x for x in (await tech.get("/api/me/tasks")).json() if x["id"] == sub["id"])
    assert t["finished_at"] is None
    r = await tech.patch(
        f"/api/projects/{pid}/nodes/{sub['id']}",
        json={"version": t["version"], "status": "termine"},
        headers={"X-CSRF-Token": csrf_t},
    )
    assert r.status_code == 200, r.text
    t = next(x for x in (await tech.get("/api/me/tasks")).json() if x["id"] == sub["id"])
    assert t["finished_at"] is not None

    home = (await tech.get("/api/me/home", params=week)).json()
    assert home["completed_by_me"] == 1
    assert all(p["user_id"] != me_tech for p in home["people"]), "je ne figure pas dans mes collaborateurs"
    home = (await chef.get("/api/me/home", params=week)).json()
    tech_row = next(p for p in home["people"] if p["user_id"] == me_tech)
    assert (tech_row["overdue"], tech_row["upcoming"], tech_row["completed"]) == (0, 1, 1)

    # Période hors de la semaine : la tâche terminée ne compte plus
    later = {"start": (now + timedelta(days=10)).isoformat(), "end": (now + timedelta(days=17)).isoformat()}
    people = (await chef.get("/api/me/home", params=later)).json()["people"]
    tech_row = next(p for p in people if p["user_id"] == me_tech)
    assert tech_row["completed"] == 0

    # Période invalide ou trop longue
    bad = [
        {"start": week["end"], "end": week["start"]},
        {"start": now.isoformat(), "end": (now + timedelta(days=90)).isoformat()},
        {"start": "2027-01-01T00:00:00", "end": "2027-01-08T00:00:00"},
    ]
    for params in bad:
        assert (await chef.get("/api/me/home", params=params)).status_code == 422
