from .conftest import login
from .test_suppressions import _tree


async def test_checklist_complete(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, task, _ = await _tree(chef, csrf, pid)
    url = f"/api/projects/{pid}/nodes/{task['id']}/checklist"

    for label in ("Sauvegarde", "Bascule", "Tests"):
        r = await chef.post(url, json={"label": label}, headers=h)
        assert r.status_code == 201
    items = r.json()["checklist"]
    assert [c["label"] for c in items] == ["Sauvegarde", "Bascule", "Tests"]

    # Renommer, rendre bloquant
    r = await chef.patch(
        f"/api/projects/{pid}/checklist/{items[0]['id']}",
        json={"label": "Sauvegarde vérifiée", "is_blocking": True},
        headers=h,
    )
    assert r.json()["checklist"][0] == {**items[0], "label": "Sauvegarde vérifiée", "is_blocking": True}

    # Réordonner
    ids = [items[2]["id"], items[0]["id"], items[1]["id"]]
    r = await chef.put(f"{url}/order", json={"ids": ids}, headers=h)
    assert [c["id"] for c in r.json()["checklist"]] == ids
    assert (await chef.put(f"{url}/order", json={"ids": ids[:2]}, headers=h)).status_code == 422

    # Le technicien coche mais ne modifie pas la structure
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    assert (
        await tech.put(f"/api/projects/{pid}/checklist/{items[1]['id']}", json={"is_done": True}, headers=ht)
    ).status_code == 200
    assert (await tech.post(url, json={"label": "X"}, headers=ht)).status_code == 403
    assert (await tech.delete(f"/api/projects/{pid}/checklist/{items[1]['id']}", headers=ht)).status_code == 403

    r = await chef.delete(f"/api/projects/{pid}/checklist/{items[2]['id']}", headers=h)
    assert [c["label"] for c in r.json()["checklist"]] == ["Sauvegarde vérifiée", "Bascule"]


async def test_modele_de_checklist(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, task, _ = await _tree(chef, csrf, pid)
    models = (await chef.get("/api/settings")).json()["checklists"]
    switch = next(m for m in models if m["key"] == "switch")
    url = f"/api/projects/{pid}/nodes/{task['id']}/checklist"
    r = await chef.post(f"{url}/template", json={"template": "switch"}, headers=h)
    assert r.status_code == 201 and len(r.json()["checklist"]) == switch["count"]
    # Appliqué deux fois : pas de doublon
    r = await chef.post(f"{url}/template", json={"template": "switch"}, headers=h)
    assert len(r.json()["checklist"]) == switch["count"]
    assert (await chef.post(f"{url}/template", json={"template": "inconnu"}, headers=h)).status_code == 404

    # Un modèle créé par l'administrateur
    admin, csrf_a = await login("admin")
    body = {
        "checklists": {
            "items": [
                {
                    "key": "wifi",
                    "label": "Pose d'une borne",
                    "items": [{"label": "Borne fixée"}, {"label": "SSID visible", "is_blocking": True}],
                }
            ]
        }
    }
    assert (await admin.put("/api/admin/settings", json=body, headers={"X-CSRF-Token": csrf_a})).status_code == 200
    r = await chef.post(f"{url}/template", json={"template": "wifi"}, headers=h)
    assert r.json()["checklist"][-1] == {**r.json()["checklist"][-1], "label": "SSID visible", "is_blocking": True}
