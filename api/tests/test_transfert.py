import json

from .conftest import login
from .test_suppressions import _tree


async def _projet_complet(chef, h, pid, plan):
    root, task, sub = await _tree(chef, h["X-CSRF-Token"], pid)
    people = {p["display_name"]: p["id"] for p in (await chef.get("/api/users")).json()}
    r = await chef.post(f"/api/projects/{pid}/people", json={"display_name": "Paul Câbleur"}, headers=h)
    paul = r.json()["id"]
    await chef.put(
        f"/api/projects/{pid}/nodes/{task['id']}/assignees/{people['tech']}", json={"is_lead": True}, headers=h
    )
    await chef.put(f"/api/projects/{pid}/nodes/{task['id']}/assignees/{paul}", json={}, headers=h)
    url = f"/api/projects/{pid}/nodes/{task['id']}/checklist"
    await chef.post(url, json={"label": "Sauvegarde", "is_blocking": True}, headers=h)
    await chef.post(url, json={"label": "Bascule"}, headers=h)
    await chef.post(
        f"/api/projects/{pid}/dependencies", json={"node_id": sub["id"], "depends_on_id": root["id"]}, headers=h
    )
    await chef.put(
        f"/api/projects/{pid}/layout", json={"positions": [{"id": root["id"], "x": 12.5, "y": -40}]}, headers=h
    )
    r = await chef.post(
        f"/api/projects/{pid}/addressing",
        json={
            "hostname": "srv-01",
            "kind": "serveur",
            "subnet_plan_id": str(plan),
            "old_ip": "192.168.10.5",
            "new_ip": "10.69.20.5",
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    return people["tech"], paul


async def test_export_puis_import(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    tech_id, paul = await _projet_complet(chef, h, pid, ctx["plan"])

    # Le technicien et les non-membres ne peuvent pas exporter
    tech, csrf_t = await login("tech")
    assert (await tech.get(f"/api/projects/{pid}/export")).status_code == 403
    externe, _ = await login("externe")
    assert (await externe.get(f"/api/projects/{pid}/export")).status_code == 404

    r = await chef.get(f"/api/projects/{pid}/export")
    assert r.status_code == 200
    assert 'filename="mind-mapper-LYO-REIP.json"' in r.headers["content-disposition"]
    data = r.json()
    assert data["format"] == "mind-mapper-projet" and data["version"] == 1
    assert len(data["nodes"]) == 3 and len(data["dependencies"]) == 1
    assert {p["display_name"] for p in data["people"]} >= {"chef", "tech", "lecteur", "Paul Câbleur"}
    assert data["plans"][0]["new_cidr"] == "10.69.20.0/24"
    assert data["mappings"][0]["old_ip"] == "192.168.10.5"
    assert "id" not in data["project"] and "password_hash" not in json.dumps(data)

    # Vérification à blanc : rien n'est créé
    before = len((await chef.get("/api/projects")).json())
    r = await chef.post("/api/projects/import?check=true", content=json.dumps(data), headers=h)
    assert r.status_code == 200 and r.json()["check"] is True
    assert r.json()["code"] == "LYO-REIP-2"
    assert len((await chef.get("/api/projects")).json()) == before

    # Import sur une « autre installation » : une personne inconnue ici devient intervenant
    data["people"].append(
        {"ref": "zz", "display_name": "Inès Réseau", "email": "ines@ailleurs.fr", "role": "technicien"}
    )
    data["nodes"][0]["assignees"].append({"person": "zz"})
    r = await tech.post("/api/projects/import", content=json.dumps(data), headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["code"] == "LYO-REIP-2" and out["tasks"] == 3 and out["checklist_items"] == 2
    assert out["people_created"] == 1 and out["mappings"] == 1
    new = out["id"]

    # L'importateur est chef de projet de la copie, les comptes retrouvés gardent leur rôle
    members = {m["display_name"]: m["role"] for m in (await tech.get(f"/api/projects/{new}/members")).json()}
    assert members["tech"] == "chef_projet" and members["chef"] == "chef_projet" and members["lecteur"] == "lecteur"
    assert "Inès Réseau" not in members  # intervenant sans connexion : affecté, pas membre

    nodes = (await tech.get(f"/api/projects/{new}/nodes")).json()
    by_title = {n["title"]: n for n in nodes}
    tache = by_title["Tâche"]
    assert [c["label"] for c in tache["checklist"]] == ["Sauvegarde", "Bascule"]
    assert tache["checklist"][0]["is_blocking"] is True
    assert [(a["user_id"], a["is_lead"]) for a in tache["assignees"]] == [(tech_id, True), (paul, False)]
    assert by_title["Sous-tâche"]["parent_id"] == tache["id"]
    assert by_title["Phase"]["x"] == 12.5
    deps = (await tech.get(f"/api/projects/{new}/dependencies")).json()
    assert deps == [{"node_id": by_title["Sous-tâche"]["id"], "depends_on_id": by_title["Phase"]["id"]}]
    maps = (await tech.get(f"/api/projects/{new}/addressing")).json()
    assert maps[0]["new_ip"] == "10.69.20.5" and maps[0]["hostname"] == "SRV-01"

    # Le même Paul est retrouvé (même nom, sans adresse) : pas de doublon au second import
    r = await chef.post("/api/projects/import", content=json.dumps(data), headers=h)
    assert r.json()["code"] == "LYO-REIP-3" and r.json()["people_created"] == 0

    # L'export puis l'import de la copie redonne le même contenu
    again = (await tech.get(f"/api/projects/{new}/export")).json()
    assert [n["title"] for n in again["nodes"]] == [n["title"] for n in data["nodes"]]


async def test_import_refuse_les_fichiers_douteux(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}

    async def post(body):
        content = body if isinstance(body, str) else json.dumps(body)
        return await chef.post("/api/projects/import", content=content, headers=h)

    base = {"format": "mind-mapper-projet", "version": 1, "project": {"code": "TEST", "title": "Essai"}}
    assert (await post("pas du json")).status_code == 422
    assert (await post({**base, "format": "autre"})).status_code == 422
    r = await post({**base, "version": 99})
    assert r.status_code == 422 and "plus récent" in r.json()["detail"]["problems"][0]
    boucle = {
        **base,
        "nodes": [
            {"ref": "a", "parent": "b", "kind": "tache", "title": "A"},
            {"ref": "b", "parent": "a", "kind": "tache", "title": "B"},
        ],
    }
    assert (await post(boucle)).status_code == 422
    orphelin = {**base, "nodes": [{"ref": "a", "kind": "tache", "title": "A", "assignees": [{"person": "x"}]}]}
    assert (await post(orphelin)).status_code == 422
    assert (await post({**base, "plans": [{"ref": "p", "label": "L", "new_cidr": "pas-un-reseau"}]})).status_code == 422
    # Sans jeton CSRF, refusé
    assert (await chef.post("/api/projects/import", content=json.dumps(base))).status_code == 403
    # Type inconnu ici : remplacé par « mixte », champs inconnus ignorés
    r = await post({**base, "project": {**base["project"], "kind": "inexistant"}, "plus_tard": 1})
    assert r.status_code == 201 and "mixte" in r.json()["notes"][0]


async def test_import_livrables_incidents_rapport(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    body = {
        "format": "mind-mapper-projet",
        "version": 1,
        "project": {"code": "PAR-FW", "title": "Remplacement des pare-feu", "kind": "securite"},
        "people": [{"ref": "u1", "display_name": "chef", "email": "CHEF@exemple.fr", "role": "chef_projet"}],
        "nodes": [{"ref": "n1", "kind": "phase", "title": "Bascule"}],
        "deliverables": [{"kind": "matrice_flux", "title": "Matrice des flux", "status": "valide", "owner": "u1"}],
        "incidents": [{"node": "n1", "severity": "majeur", "description": "Règle oubliée"}],
        "report": {"summary": "Bascule réussie", "locked": True},
    }
    r = await chef.post("/api/projects/import", content=json.dumps(body), headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["people_matched"] == 1 and r.json()["deliverables"] == 1 and r.json()["incidents"] == 1
    data = (await chef.get(f"/api/projects/{r.json()['id']}/export")).json()
    assert data["deliverables"][0]["owner"] == data["people"][0]["ref"]
    assert data["incidents"][0]["node"] == data["nodes"][0]["ref"]
    assert data["report"]["summary"] == "Bascule réussie"
