from .conftest import login
from .test_suppressions import _tree


async def test_positions_et_retour_automatique(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, _ = await _tree(chef, csrf, pid)
    assert next(p for p in (await chef.get("/api/projects")).json() if p["id"] == str(pid))["can_edit"] is True

    tech, csrf_t = await login("tech")
    assert next(p for p in (await tech.get("/api/projects")).json() if p["id"] == str(pid))["can_edit"] is False
    body = {"positions": [{"id": child["id"], "x": 400.5, "y": -120}]}
    assert (
        await tech.put(f"/api/projects/{pid}/layout", json=body, headers={"X-CSRF-Token": csrf_t})
    ).status_code == 403

    assert (await chef.put(f"/api/projects/{pid}/layout", json=body, headers=h)).status_code == 204
    nodes = {n["id"]: n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    assert (nodes[child["id"]]["x"], nodes[child["id"]]["y"]) == (400.5, -120)
    assert nodes[root["id"]]["x"] is None

    bad = {"positions": [{"id": "00000000-0000-0000-0000-000000000000", "x": 1, "y": 1}]}
    assert (await chef.put(f"/api/projects/{pid}/layout", json=bad, headers=h)).status_code == 404

    assert (await chef.delete(f"/api/projects/{pid}/layout", headers=h)).status_code == 204
    nodes = {n["id"]: n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    assert nodes[child["id"]]["x"] is None


async def test_rattachement_par_glisser(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    other = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "Autre"}, headers=h
        )
    ).json()

    # Pas de boucle : une tâche ne va pas sous sa propre sous-tâche
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{child['id']}/move",
        json={"version": child["version"], "parent_id": sub["id"]},
        headers=h,
    )
    assert r.status_code == 422

    tech, csrf_t = await login("tech")
    r = await tech.post(
        f"/api/projects/{pid}/nodes/{child['id']}/move",
        json={"version": child["version"], "parent_id": other["id"]},
        headers={"X-CSRF-Token": csrf_t},
    )
    assert r.status_code == 403

    r = await chef.post(
        f"/api/projects/{pid}/nodes/{child['id']}/move",
        json={"version": child["version"], "parent_id": other["id"]},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["parent_id"] == other["id"]
    nodes = {n["id"]: n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    assert nodes[sub["id"]]["parent_id"] == child["id"]  # la sous-tâche suit
    # Version périmée refusée, puis détachement à la racine
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{child['id']}/move",
        json={"version": child["version"], "parent_id": None},
        headers=h,
    )
    assert r.status_code == 409
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{child['id']}/move",
        json={"version": child["version"] + 1, "parent_id": None},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["parent_id"] is None


async def test_dependances(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    a, b, c = await _tree(chef, csrf, pid)
    url = f"/api/projects/{pid}/dependencies"

    assert (await chef.post(url, json={"node_id": a["id"], "depends_on_id": a["id"]}, headers=h)).status_code == 422
    assert (await chef.post(url, json={"node_id": b["id"], "depends_on_id": a["id"]}, headers=h)).status_code == 201
    assert (await chef.post(url, json={"node_id": b["id"], "depends_on_id": a["id"]}, headers=h)).status_code == 409
    assert (await chef.post(url, json={"node_id": c["id"], "depends_on_id": b["id"]}, headers=h)).status_code == 201
    # a -> b -> c : faire attendre a sur c bouclerait
    r = await chef.post(url, json={"node_id": a["id"], "depends_on_id": c["id"]}, headers=h)
    assert r.status_code == 422 and "boucle" in r.json()["detail"]

    tech, csrf_t = await login("tech")
    assert len((await tech.get(url)).json()) == 2
    r = await tech.post(url, json={"node_id": a["id"], "depends_on_id": c["id"]}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403

    assert (await chef.delete(f"{url}/{c['id']}/{b['id']}", headers=h)).status_code == 204
    assert (await chef.delete(f"{url}/{c['id']}/{b['id']}", headers=h)).status_code == 404
    # La suppression d'une tâche emporte ses liens
    assert (await chef.delete(f"/api/projects/{pid}/nodes/{a['id']}", headers=h)).status_code == 200
    assert (await chef.get(url)).json() == []


async def test_plusieurs_personnes_sur_une_tache(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, child, _ = await _tree(chef, csrf, pid)
    people = {p["display_name"]: p["id"] for p in (await chef.get("/api/users")).json()}
    a = (await chef.post(f"/api/projects/{pid}/people", json={"display_name": "Alice Presta"}, headers=h)).json()["id"]
    b = (await chef.post(f"/api/projects/{pid}/people", json={"display_name": "Bruno Presta"}, headers=h)).json()["id"]
    url = f"/api/projects/{pid}/nodes/{child['id']}/assignees"

    assert (await chef.put(f"{url}/{a}", headers=h)).status_code == 200
    r = await chef.put(f"{url}/{b}", json={"is_lead": True}, headers=h)
    assert r.status_code == 200
    assert {(x["user_id"], x["is_lead"]) for x in r.json()["assignees"]} == {(a, False), (b, True)}
    # Un seul responsable : le passer à Alice le retire à Bruno
    r = await chef.put(f"{url}/{a}", json={"is_lead": True}, headers=h)
    assert r.json()["assignees"][0] == {"user_id": a, "is_lead": True}
    assert {x["user_id"]: x["is_lead"] for x in r.json()["assignees"]}[b] is False
    # Ajouter deux fois la même personne ne la duplique pas
    assert len((await chef.put(f"{url}/{a}", headers=h)).json()["assignees"]) == 2

    tech, csrf_t = await login("tech")
    assert (await tech.put(f"{url}/{a}", headers={"X-CSRF-Token": csrf_t})).status_code == 403
    assert (await chef.put(f"{url}/00000000-0000-0000-0000-000000000000", headers=h)).status_code == 404

    r = await chef.delete(f"{url}/{b}", headers=h)
    assert r.status_code == 200 and [x["user_id"] for x in r.json()["assignees"]] == [a]
    assert (await chef.delete(f"{url}/{b}", headers=h)).status_code == 404
    assert people  # annuaire lisible


async def test_reclasser_parmi_les_soeurs(ctx):
    """Vue Arbre : une tâche se range à un rang précis, chez son parent ou chez un autre."""
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    made = []
    for title in ("B", "C", "D"):
        r = await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": root["id"], "kind": "tache", "title": title}, headers=h
        )
        made.append(r.json())

    async def order(parent):
        nodes = (await chef.get(f"/api/projects/{pid}/nodes")).json()
        return [
            n["title"]
            for n in sorted((n for n in nodes if n["parent_id"] == parent), key=lambda n: (n["position"], n["title"]))
        ]

    before = await order(root["id"])
    d = made[2]
    # D remonte en tête, sans changer de parent ; sa tuile garde sa place sur la carte
    await chef.put(f"/api/projects/{pid}/layout", json={"positions": [{"id": d["id"], "x": 10, "y": 20}]}, headers=h)
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{d['id']}/move",
        json={"version": d["version"], "parent_id": root["id"], "index": 0},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["position"] == 0
    assert await order(root["id"]) == ["D", *[t for t in before if t != "D"]]
    assert (r.json()["x"], r.json()["y"]) == (10, 20)

    # D passe sous la tâche existante, en deuxième position
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{d['id']}/move",
        json={"version": r.json()["version"], "parent_id": child["id"], "index": 1},
        headers=h,
    )
    assert r.status_code == 200
    assert await order(child["id"]) == [sub["title"], "D"]
    assert r.json()["x"] is None

    # Rang trop grand : en dernier ; rang négatif refusé
    r2 = await chef.post(
        f"/api/projects/{pid}/nodes/{d['id']}/move",
        json={"version": r.json()["version"], "parent_id": root["id"], "index": 99},
        headers=h,
    )
    assert (await order(root["id"]))[-1] == "D"
    bad = await chef.post(
        f"/api/projects/{pid}/nodes/{d['id']}/move",
        json={"version": r2.json()["version"], "parent_id": root["id"], "index": -1},
        headers=h,
    )
    assert bad.status_code == 422
