from .conftest import PASSWORD, login


async def _tree(client, csrf, pid):
    h = {"X-CSRF-Token": csrf}
    root = (
        await client.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "Phase"}, headers=h
        )
    ).json()
    child = (
        await client.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": root["id"], "kind": "tache", "title": "Tâche"}, headers=h
        )
    ).json()
    sub = (
        await client.post(
            f"/api/projects/{pid}/nodes",
            json={"parent_id": child["id"], "kind": "tache", "title": "Sous-tâche"},
            headers=h,
        )
    ).json()
    return root, child, sub


async def test_suppression_tache_et_sous_taches(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    root, child, sub = await _tree(chef, csrf, pid)

    tech, csrf_t = await login("tech")
    assert (
        await tech.delete(f"/api/projects/{pid}/nodes/{child['id']}", headers={"X-CSRF-Token": csrf_t})
    ).status_code == 403

    r = await chef.delete(f"/api/projects/{pid}/nodes/{child['id']}", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["deleted"] == 2 and r.json()["trash_id"]
    ids = {n["id"] for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    assert root["id"] in ids and child["id"] not in ids and sub["id"] not in ids


async def test_suppression_intervention_avec_confirmation(ctx):
    pid = ctx["project"]
    tech, csrf_t = await login("tech")
    assert (
        await tech.delete(f"/api/projects/{pid}?confirm=LYO-REIP", headers={"X-CSRF-Token": csrf_t})
    ).status_code == 403

    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    r = await chef.delete(f"/api/projects/{pid}?confirm=MAUVAIS", headers=h)
    assert r.status_code == 422 and "LYO-REIP" in r.json()["detail"]["problems"][0]
    assert (await chef.delete(f"/api/projects/{pid}?confirm=LYO-REIP", headers=h)).status_code == 204
    assert (await chef.get("/api/projects")).json() == []


async def test_intervenant_cree_a_la_volee_puis_acces(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, child, _ = await _tree(chef, csrf, pid)

    r = await chef.post(f"/api/projects/{pid}/people", json={"display_name": "Karim (prestataire)"}, headers=h)
    assert r.status_code == 201 and r.json()["has_login"] is False and r.json()["email"] is None
    person = r.json()
    # Adresse déjà prise : refus
    r = await chef.post(
        f"/api/projects/{pid}/people", json={"display_name": "Xavier", "email": "tech@exemple.fr"}, headers=h
    )
    assert r.status_code == 409
    # Un lecteur ne peut pas en créer
    lecteur, csrf_l = await login("lecteur")
    r = await lecteur.post(
        f"/api/projects/{pid}/people", json={"display_name": "Yann"}, headers={"X-CSRF-Token": csrf_l}
    )
    assert r.status_code == 403

    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{child['id']}",
        json={"version": child["version"], "user_id": person["id"]},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["assignees"] == [{"user_id": person["id"], "is_lead": True}]
    assert any(p["id"] == person["id"] for p in (await chef.get("/api/users")).json())
    # Pas membre d'une intervention tant qu'il n'a pas d'accès
    r = await chef.put(f"/api/projects/{pid}/members", json={"user_id": person["id"], "role": "technicien"}, headers=h)
    assert r.status_code == 409

    admin, csrf_a = await login("admin")
    ha = {"X-CSRF-Token": csrf_a}
    r = await admin.post(f"/api/admin/users/{person['id']}/grant-access", json={}, headers=ha)
    assert r.status_code == 422
    r = await admin.post(f"/api/admin/users/{person['id']}/grant-access", json={"email": "karim@presta.fr"}, headers=ha)
    assert r.status_code == 200 and r.json()["user"]["has_login"] is True
    karim, _ = await login("karim@presta.fr", r.json()["temporary_password"])
    assert (await karim.get("/api/auth/me")).json()["user"]["must_change_password"] is True


async def test_suppression_compte(ctx):
    pid = ctx["project"]
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    users = {u["email"]: u for u in (await admin.get("/api/admin/users")).json()}

    assert (await admin.delete(f"/api/admin/users/{users['admin@exemple.fr']['id']}", headers=h)).status_code == 409
    chef, csrf_c = await login("chef")
    assert (
        await chef.delete(f"/api/admin/users/{users['tech@exemple.fr']['id']}", headers={"X-CSRF-Token": csrf_c})
    ).status_code == 403

    # Le technicien a une tâche : elle redevient non affectée
    _, child, _ = await _tree(chef, csrf_c, pid)
    tech_id = users["tech@exemple.fr"]["id"]
    await chef.patch(
        f"/api/projects/{pid}/nodes/{child['id']}",
        json={"version": child["version"], "user_id": tech_id},
        headers={"X-CSRF-Token": csrf_c},
    )

    assert (await admin.delete(f"/api/admin/users/{tech_id}", headers=h)).status_code == 204
    emails = {u["email"] for u in (await admin.get("/api/admin/users")).json()}
    assert "tech@exemple.fr" not in emails
    assert all(m["user_id"] != tech_id for m in (await chef.get(f"/api/projects/{pid}/members")).json())
    node = next(n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json() if n["id"] == child["id"])
    assert node["assignees"] == []
    r = await admin.post("/api/auth/login", json={"email": "tech@exemple.fr", "password": PASSWORD})
    assert r.status_code == 401
    # L'adresse est libérée
    r = await admin.post(
        "/api/admin/users", json={"email": "tech@exemple.fr", "display_name": "Nouveau tech"}, headers=h
    )
    assert r.status_code == 201
