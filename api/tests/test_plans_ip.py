from .conftest import login


async def test_plans_creation_modification_suppression(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    url = f"/api/projects/{pid}/addressing/plans"

    # Erreurs de saisie expliquées
    r = await chef.post(url, json={"label": "Serveurs", "new_cidr": "10.0.20.5/24"}, headers=h)
    assert r.status_code == 422 and "10.0.20.0/24" in r.json()["detail"]["problems"][0]
    r = await chef.post(
        url, json={"label": "Serveurs", "new_cidr": "10.0.20.0/24", "new_gateway": "10.0.21.1"}, headers=h
    )
    assert r.status_code == 422 and "hors de" in r.json()["detail"]["problems"][0]

    body = {"label": "VLAN 30 Caméras", "new_cidr": "10.0.30.0/24", "new_vlan": 30, "new_gateway": "10.0.30.1"}
    r = await chef.post(url, json=body, headers=h)
    assert r.status_code == 201
    plan = next(p for p in r.json() if p["label"] == "VLAN 30 Caméras")
    assert plan["old_cidr"] is None and plan["equipments"] == 0
    assert (await chef.post(url, json=body, headers=h)).status_code == 409

    lecteur, csrf_l = await login("lecteur")
    assert (await lecteur.post(url, json={**body, "label": "X"}, headers={"X-CSRF-Token": csrf_l})).status_code == 403

    r = await chef.put(
        f"{url}/{plan['id']}", json={**body, "new_cidr": "10.0.30.0/23", "new_gateway": "10.0.31.254"}, headers=h
    )
    assert r.status_code == 200
    assert next(p for p in r.json() if p["id"] == plan["id"])["new_cidr"] == "10.0.30.0/23"

    # Un équipement sans ancienne IP (nouveau VLAN), puis le plan ne peut plus être supprimé
    eq = {"hostname": "cam-01", "kind": "autre", "subnet_plan_id": plan["id"], "new_ip": "10.0.30.20"}
    r = await chef.post(f"/api/projects/{pid}/addressing", json=eq, headers=h)
    assert r.status_code == 201
    row = next(m for m in r.json() if m["hostname"] == "CAM-01")
    assert row["old_ip"] == "" and row["issues"] == []
    assert (await chef.delete(f"{url}/{plan['id']}", headers=h)).status_code == 409

    # Modification puis suppression de l'équipement
    r = await chef.put(f"/api/projects/{pid}/addressing/{row['id']}", json={**eq, "new_ip": "10.0.30.30"}, headers=h)
    assert next(m for m in r.json() if m["id"] == row["id"])["new_ip"] == "10.0.30.30"
    r = await chef.put(f"/api/projects/{pid}/addressing/{row['id']}", json={**eq, "new_ip": "10.0.99.1"}, headers=h)
    assert r.status_code == 422
    r = await chef.delete(f"/api/projects/{pid}/addressing/{row['id']}", headers=h)
    assert all(m["id"] != row["id"] for m in r.json())
    assert (await chef.delete(f"{url}/{plan['id']}", headers=h)).status_code == 200


async def test_import_csv_tout_ou_rien(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    plans = f"/api/projects/{pid}/addressing/plans"
    await chef.post(plans, json={"label": "Users", "old_cidr": "192.168.1.0/24", "new_cidr": "10.9.10.0/24"}, headers=h)
    url = f"/api/projects/{pid}/addressing/import"

    bad = (
        "equipement;type;plan;ancienne_ip;nouvelle_ip\n"
        "pc-01;poste;Users;192.168.1.10;10.9.10.10\n"
        "pc-02;poste;Inconnu;;10.9.10.11\n"
        "pc-03;poste;Users;192.168.1.12;10.9.10.10\n"
    )
    r = await chef.post(url, json={"csv": bad}, headers=h)
    problems = r.json()["detail"]["problems"]
    assert r.status_code == 422 and len(problems) == 2
    assert "Inconnu" in problems[0] and "doublon" in problems[1]
    before = len((await chef.get(f"/api/projects/{pid}/addressing")).json())

    good = (
        "\ufeffEquipement,Type,Plan,Ancienne IP,Nouvelle IP\r\n"
        "pc-01,poste,users,192.168.1.10,10.9.10.10\r\n"
        "imp-01,imprimante,Users,192.168.1.50,10.9.10.50\r\n"
    )
    r = await chef.post(url, json={"csv": good}, headers=h)
    assert r.status_code == 201 and len(r.json()) == before + 2
    assert {m["hostname"] for m in r.json()} >= {"PC-01", "IMP-01"}

    r = await chef.post(url, json={"csv": "nom;adresse\nx;1.1.1.1"}, headers=h)
    assert r.status_code == 422 and "en-tête" in r.json()["detail"]["problems"][0]
