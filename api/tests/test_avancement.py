import json

from .conftest import login
from .test_suppressions import _tree


async def test_poids_des_taches(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    assert child["weight"] == 1

    url = f"/api/projects/{pid}/nodes/{child['id']}"
    r = await chef.patch(url, json={"version": child["version"], "weight": 3}, headers=h)
    assert r.status_code == 200 and r.json()["weight"] == 3
    version = r.json()["version"]

    # Bornes : 0 (la tâche ne compte pas) à 10
    for bad in (-1, 11):
        assert (await chef.patch(url, json={"version": version, "weight": bad}, headers=h)).status_code == 422

    # Le poids touche à la structure : le technicien ne peut pas le changer
    tech, csrf_t = await login("tech")
    r = await tech.patch(url, json={"version": version, "weight": 5}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403

    # Il suit la tâche dans l'export et revient à l'import
    data = (await chef.get(f"/api/projects/{pid}/export")).json()
    assert next(n for n in data["nodes"] if n["title"] == "Tâche")["weight"] == 3
    new = (await chef.post("/api/projects/import", content=json.dumps(data), headers=h)).json()["id"]
    copied = (await chef.get(f"/api/projects/{new}/nodes")).json()
    assert next(n for n in copied if n["title"] == "Tâche")["weight"] == 3

    # Un ancien fichier, sans poids, donne le poids par défaut
    for n in data["nodes"]:
        n.pop("weight", None)
    new = (await chef.post("/api/projects/import", content=json.dumps(data), headers=h)).json()["id"]
    assert {n["weight"] for n in (await chef.get(f"/api/projects/{new}/nodes")).json()} == {1}

    # Et il revient tel quel d'un passage par la corbeille
    trash_id = (await chef.delete(url, headers=h)).json()["trash_id"]
    assert (await chef.post(f"/api/projects/{pid}/trash/{trash_id}/restore", headers=h)).status_code == 200
    nodes = {n["id"]: n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    assert nodes[child["id"]]["weight"] == 3
    assert nodes[sub["id"]]["weight"] == 1
