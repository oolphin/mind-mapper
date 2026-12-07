import json

from .conftest import login
from .test_transfert import _projet_complet


async def _modele(chef, h, pid, **extra):
    body = {"name": "Re-IP d'un site", "description": "Bascule d'un site en une nuit", **extra}
    r = await chef.post(f"/api/projects/{pid}/template", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


async def test_enregistrer_et_reutiliser(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    await _projet_complet(chef, h, pid, ctx["plan"])
    nodes = (await chef.get(f"/api/projects/{pid}/nodes")).json()
    task = next(n for n in nodes if n["checklist"])
    r = await chef.put(f"/api/projects/{pid}/checklist/{task['checklist'][0]['id']}", json={"is_done": True}, headers=h)
    task = r.json()
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{task['id']}", json={"status": "termine", "version": task["version"]}, headers=h
    )
    assert r.status_code == 200, r.text

    # Le technicien ne peut pas enregistrer de modèle
    tech, csrf_t = await login("tech")
    r = await tech.post(f"/api/projects/{pid}/template", json={"name": "Non"}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403

    t = await _modele(chef, h, pid)
    assert t["tasks"] == 3 and t["checklist_items"] == 2 and t["dependencies"] == 1
    assert t["people"] == 0 and t["plans"] == 1 and t["mappings"] == 1
    assert t["source_code"] == "LYO-REIP" and t["created_by"] == "chef" and t["can_manage"] is True

    # Même nom refusé
    r = await chef.post(f"/api/projects/{pid}/template", json={"name": "Re-IP d'un site"}, headers=h)
    assert r.status_code == 409

    # Tout le monde voit la bibliothèque, seul l'auteur (ou un admin) la gère
    listed = (await tech.get("/api/templates")).json()
    assert [x["name"] for x in listed] == ["Re-IP d'un site"] and listed[0]["can_manage"] is False
    r = await tech.delete(f"/api/templates/{t['id']}", headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403

    # Le technicien crée une intervention depuis le modèle : il en devient chef de projet
    r = await tech.post(
        f"/api/templates/{t['id']}/use",
        json={"code": "NTE-REIP", "title": "Re-IP du site de Nantes"},
        headers={"X-CSRF-Token": csrf_t},
    )
    assert r.status_code == 201, r.text
    new = r.json()["id"]
    projects = {p["code"]: p for p in (await tech.get("/api/projects")).json()}
    assert projects["NTE-REIP"]["can_edit"] is True
    nodes = (await tech.get(f"/api/projects/{new}/nodes")).json()
    assert len(nodes) == 3
    assert all(n["status"] == "a_faire" for n in nodes)
    assert all(not c["is_done"] for n in nodes for c in n["checklist"])
    assert all(n["assignees"] == [] for n in nodes)
    assert len((await tech.get(f"/api/projects/{new}/dependencies")).json()) == 1
    mappings = (await tech.get(f"/api/projects/{new}/addressing")).json()
    assert mappings[0]["status"] == "a_faire" and mappings[0]["new_ip"] == "10.69.20.5"

    # Code déjà pris
    r = await tech.post(
        f"/api/templates/{t['id']}/use", json={"code": "NTE-REIP", "title": "Encore"}, headers={"X-CSRF-Token": csrf_t}
    )
    assert r.status_code == 409


async def test_personnes_et_echeances(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    # Intervention d'origine : fenêtre de nuit, une tâche prévue deux heures après le début
    r = await chef.post(
        "/api/projects",
        json={
            "code": "MOD-ORIG",
            "title": "Intervention d'origine",
            "kind": "reip",
            "window_start": "2026-03-07T20:00:00+00:00",
            "window_end": "2026-03-08T06:00:00+00:00",
            "with_template": False,
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    phase = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "Nuit"}, headers=h
        )
    ).json()
    task = (
        await chef.post(
            f"/api/projects/{pid}/nodes",
            json={"parent_id": phase["id"], "kind": "tache", "title": "Bascule"},
            headers=h,
        )
    ).json()
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{task['id']}",
        json={"due_at": "2026-03-07T22:00:00+00:00", "version": task["version"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    paul = (await chef.post(f"/api/projects/{pid}/people", json={"display_name": "Paul Câbleur"}, headers=h)).json()
    await chef.put(f"/api/projects/{pid}/nodes/{task['id']}/assignees/{paul['id']}", json={"is_lead": True}, headers=h)

    t = await _modele(chef, h, pid, include_people=True, include_addressing=False)
    assert t["people"] >= 2 and t["plans"] == 0 and t["has_schedule"] is True and t["kind"] == "reip"

    r = await chef.post(
        f"/api/templates/{t['id']}/use",
        json={"code": "BDX-REIP", "title": "Re-IP de Bordeaux", "window_start": "2027-01-15T19:00:00+00:00"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    new = r.json()["id"]
    nodes = (await chef.get(f"/api/projects/{new}/nodes")).json()
    copy = next(n for n in nodes if n["title"] == "Bascule")
    assert copy["due_at"].startswith("2027-01-15T21:00")
    assert len(copy["assignees"]) == 1 and copy["assignees"][0]["is_lead"] is True

    # Sans date de début, pas d'échéance inventée
    r = await chef.post(f"/api/templates/{t['id']}/use", json={"code": "SANS-DATE", "title": "Sans date"}, headers=h)
    nodes = (await chef.get(f"/api/projects/{r.json()['id']}/nodes")).json()
    assert all(n["due_at"] is None for n in nodes)


async def test_partage_par_fichier(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    await _projet_complet(chef, h, pid, ctx["plan"])
    t = await _modele(chef, h, pid)

    r = await chef.get(f"/api/templates/{t['id']}/export")
    assert r.status_code == 200
    assert "modele-Re-IP_d_un_site.json" in r.headers["content-disposition"]
    fichier = r.json()
    assert fichier["format"] == "mind-mapper-modele" and fichier["content"]["format"] == "mind-mapper-projet"

    # Renommer puis réimporter le fichier : le nom d'origine est de nouveau libre
    r = await chef.patch(f"/api/templates/{t['id']}", json={"name": "Ancien nom", "description": None}, headers=h)
    assert r.status_code == 200 and r.json()["description"] is None
    payload = json.dumps(fichier)
    r = await chef.post("/api/templates/import?check=true", content=payload, headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "name": "Re-IP d'un site",
        "name_taken": False,
        "description": "Bascule d'un site en une nuit",
        "tasks": 3,
        "checklist_items": 2,
        "dependencies": 1,
        "people": 0,
        "plans": 1,
        "mappings": 1,
        "deliverables": 0,
    }
    r = await chef.post("/api/templates/import", content=payload, headers=h)
    assert r.status_code == 201, r.text
    assert (await chef.post("/api/templates/import", content=payload, headers=h)).status_code == 409
    r = await chef.post("/api/templates/import?name=Copie", content=payload, headers=h)
    assert r.status_code == 201

    # Un export d'intervention s'importe aussi comme modèle
    export = (await chef.get(f"/api/projects/{pid}/export")).text
    r = await chef.post("/api/templates/import?name=Depuis+un+export", content=export, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["people"] >= 2

    # Fichiers refusés, avec la raison
    r = await chef.post("/api/templates/import", content="pas du json", headers=h)
    assert r.status_code == 422
    r = await chef.post("/api/templates/import", content=json.dumps({"format": "autre"}), headers=h)
    assert "ni un modèle" in r.json()["detail"]["problems"][0]
    futur = {**fichier, "version": 99}
    r = await chef.post("/api/templates/import", content=json.dumps(futur), headers={**h, "Accept-Language": "en"})
    assert "newer than this installation" in r.json()["detail"]["problems"][0]
    casse = {**fichier, "content": {**fichier["content"], "nodes": [{"ref": "n1", "parent": "zz", "kind": "tache"}]}}
    r = await chef.post("/api/templates/import", content=json.dumps(casse), headers=h)
    assert r.status_code == 422

    # Suppression par l'auteur
    names = {x["name"]: x["id"] for x in (await chef.get("/api/templates")).json()}
    assert set(names) == {"Ancien nom", "Re-IP d'un site", "Copie", "Depuis un export"}
    assert (await chef.delete(f"/api/templates/{names['Copie']}", headers=h)).status_code == 204
    admin, csrf_a = await login("admin")
    r = await admin.delete(f"/api/templates/{names['Ancien nom']}", headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 204
    assert len((await chef.get("/api/templates")).json()) == 2
