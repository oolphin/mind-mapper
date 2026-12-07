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


async def test_liste_collee(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, task, _ = await _tree(chef, csrf, pid)
    url = f"/api/projects/{pid}/nodes/{task['id']}/checklist"
    await chef.post(url, json={"label": "Sauvegarde"}, headers=h)

    items = [
        {"label": "sauvegarde"},  # déjà là : ignoré
        {"label": "  Couper   le lien  "},
        {"label": "Brancher le switch", "is_done": True},
        {"label": "Tester le ping", "is_blocking": True},
        {"label": "Couper le lien"},  # doublon dans la liste elle-même
    ]
    r = await chef.post(f"{url}/paste", json={"items": items}, headers=h)
    assert r.status_code == 201
    got = r.json()["checklist"]
    assert [c["label"] for c in got] == ["Sauvegarde", "Couper le lien", "Brancher le switch", "Tester le ping"]
    assert [c["is_done"] for c in got] == [False, False, True, False]
    assert got[3]["is_blocking"] is True

    assert (await chef.post(f"{url}/paste", json={"items": []}, headers=h)).status_code == 422
    tech, csrf_t = await login("tech")
    assert (await tech.post(f"{url}/paste", json={"items": items}, headers={"X-CSRF-Token": csrf_t})).status_code == 403


async def test_liste_depuis_un_fichier(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf, "Content-Type": "application/octet-stream"}
    url = f"/api/projects/{pid}/checklist/read"

    texte = "Avant la bascule :\n- Prévenir le support\n* [x] Sauvegarder la conf\n1. Couper le lien\n".encode()
    r = await chef.post(url, params={"filename": "liste.txt"}, content=texte, headers=h)
    assert r.status_code == 200
    lines = r.json()["lines"]
    points = [ln for ln in lines if not ln["heading"]]
    assert [ln["label"] for ln in points] == ["Prévenir le support", "Sauvegarder la conf", "Couper le lien"]
    assert [ln["done"] for ln in points] == [False, True, False]

    csv = "Action;Fait\nCâbler;x\nTester;\n".encode()
    r = await chef.post(url, params={"filename": "liste.csv"}, content=csv, headers=h)
    assert r.json()["sheets"][0]["rows"] == [["Action", "Fait"], ["Câbler", "x"], ["Tester", ""]]

    r = await chef.post(url, params={"filename": "x.exe"}, content=b"MZ", headers=h)
    assert r.status_code == 422
    tech, csrf_t = await login("tech")
    r = await tech.post(url, params={"filename": "a.txt"}, content=b"a", headers={**h, "X-CSRF-Token": csrf_t})
    assert r.status_code == 403
