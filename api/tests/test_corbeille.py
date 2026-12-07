"""Corbeille : une tâche ou une intervention supprimée par erreur doit pouvoir revenir sans perte."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.db import get_db
from app.main import app
from app.models import AuditLog, Incident, NodeTrash, Project, Severity

from .conftest import login


async def _db():
    gen = app.dependency_overrides[get_db]()
    return gen, await gen.__anext__()


async def _nodes(client, pid) -> dict:
    return {n["id"]: n for n in (await client.get(f"/api/projects/{pid}/nodes")).json()}


async def _carte(chef, h, pid):
    """Phase > Tâche > Sous-tâche, avec check-list, personnes, dépendance et incident."""

    async def node(parent, title, kind="tache"):
        r = await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": parent, "kind": kind, "title": title}, headers=h
        )
        assert r.status_code == 201, r.text
        return r.json()

    phase = await node(None, "Phase", "phase")
    autre = await node(None, "Autre phase", "phase")
    task = await node(phase["id"], "Basculer le cœur")
    sub = await node(task["id"], "Vérifier les VLAN")
    await chef.post(f"/api/projects/{pid}/nodes/{task['id']}/checklist", json={"label": "Sauvegarde"}, headers=h)
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{sub['id']}/checklist", json={"label": "Ping", "is_blocking": True}, headers=h
    )
    item = r.json()["checklist"][0]
    await chef.put(f"/api/projects/{pid}/checklist/{item['id']}", json={"is_done": True}, headers=h)
    users = {u["email"]: u["id"] for u in (await chef.get("/api/users")).json()}
    await chef.put(
        f"/api/projects/{pid}/nodes/{task['id']}/assignees/{users['tech@exemple.fr']}",
        json={"is_lead": True},
        headers=h,
    )
    await chef.put(f"/api/projects/{pid}/nodes/{sub['id']}/assignees/{users['chef@exemple.fr']}", headers=h)
    r = await chef.post(
        f"/api/projects/{pid}/dependencies", json={"node_id": autre["id"], "depends_on_id": task["id"]}, headers=h
    )
    assert r.status_code == 201
    await chef.put(
        f"/api/projects/{pid}/layout", json={"positions": [{"id": task["id"], "x": 400, "y": 120}]}, headers=h
    )
    gen, db = await _db()
    db.add(Incident(project_id=pid, node_id=uuid.UUID(sub["id"]), severity=Severity.mineur, description="Câble"))
    await db.commit()
    await gen.aclose()
    return phase, autre, task, sub, users


async def test_tache_supprimee_puis_restauree_sans_perte(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    phase, autre, task, sub, users = await _carte(chef, h, pid)
    before = await _nodes(chef, pid)
    deps_before = (await chef.get(f"/api/projects/{pid}/dependencies")).json()

    r = await chef.delete(f"/api/projects/{pid}/nodes/{task['id']}", headers=h)
    assert r.status_code == 200 and r.json()["deleted"] == 2
    trash_id = r.json()["trash_id"]
    assert set(await _nodes(chef, pid)) == {phase["id"], autre["id"]}
    assert (await chef.get(f"/api/projects/{pid}/dependencies")).json() == []

    listing = (await chef.get(f"/api/projects/{pid}/trash")).json()
    assert [(e["id"], e["title"], e["count"], e["deleted_by"]) for e in listing] == [
        (trash_id, "Basculer le cœur", 2, "chef")
    ]

    r = await chef.post(f"/api/projects/{pid}/trash/{trash_id}/restore", headers=h)
    assert r.status_code == 200 and r.json() == {"restored": 2, "notes": []}
    after = await _nodes(chef, pid)
    assert set(after) == set(before)
    for nid, n in before.items():
        a = after[nid]
        for key in ("parent_id", "title", "kind", "status", "x", "y", "is_key_point", "checklist", "assignees"):
            assert a[key] == n[key], (key, a[key], n[key])
    assert after[sub["id"]]["checklist"][0]["is_done"] is True
    assert (await chef.get(f"/api/projects/{pid}/dependencies")).json() == deps_before
    gen, db = await _db()
    assert (await db.execute(select(Incident.node_id))).scalar_one() == uuid.UUID(sub["id"])
    actions = (await db.execute(select(AuditLog.action).where(AuditLog.object_type == "plan_node"))).scalars().all()
    assert "delete" in actions and "restore" in actions
    await gen.aclose()
    # L'entrée a quitté la corbeille ; une seconde restauration est refusée proprement.
    assert (await chef.get(f"/api/projects/{pid}/trash")).json() == []
    assert (await chef.post(f"/api/projects/{pid}/trash/{trash_id}/restore", headers=h)).status_code == 404


async def test_restauration_quand_le_parent_a_disparu(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    phase, autre, task, sub, _ = await _carte(chef, h, pid)
    first = (await chef.delete(f"/api/projects/{pid}/nodes/{task['id']}", headers=h)).json()["trash_id"]
    await chef.delete(f"/api/projects/{pid}/nodes/{phase['id']}", headers=h)
    await chef.delete(f"/api/projects/{pid}/nodes/{autre['id']}", headers=h)

    r = await chef.post(f"/api/projects/{pid}/trash/{first}/restore", headers=h)
    assert r.status_code == 200 and r.json()["restored"] == 2
    assert any("racine" in n for n in r.json()["notes"])
    assert any("Dépendances" in n for n in r.json()["notes"])
    nodes = await _nodes(chef, pid)
    assert nodes[task["id"]]["parent_id"] is None and nodes[task["id"]]["x"] is None
    assert nodes[sub["id"]]["parent_id"] == task["id"]

    # En anglais, les remarques sont traduites.
    r = await chef.delete(f"/api/projects/{pid}/nodes/{task['id']}", headers=h)
    again = r.json()["trash_id"]
    r = await chef.post(f"/api/projects/{pid}/trash/{again}/restore", headers=h | {"Accept-Language": "en"})
    assert r.status_code == 200


async def test_corbeille_des_taches_reservee_aux_editeurs(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, _, task, _, _ = await _carte(chef, h, pid)
    trash_id = (await chef.delete(f"/api/projects/{pid}/nodes/{task['id']}", headers=h)).json()["trash_id"]
    tech, csrf_t = await login("tech")
    assert (await tech.get(f"/api/projects/{pid}/trash")).status_code == 403
    r = await tech.post(f"/api/projects/{pid}/trash/{trash_id}/restore", headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403
    externe, _ = await login("externe")
    assert (await externe.get(f"/api/projects/{pid}/trash")).status_code == 404
    assert (await chef.delete(f"/api/projects/{pid}/trash/{trash_id}", headers=h)).status_code == 204
    assert (await chef.get(f"/api/projects/{pid}/trash")).json() == []


async def test_element_de_check_list_remis_a_sa_place(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    node = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "P"}, headers=h
        )
    ).json()
    for label in ("Un", "Deux", "Trois"):
        r = await chef.post(f"/api/projects/{pid}/nodes/{node['id']}/checklist", json={"label": label}, headers=h)
    deux = r.json()["checklist"][1]
    await chef.delete(f"/api/projects/{pid}/checklist/{deux['id']}", headers=h)
    body = {"id": deux["id"], "label": "Deux", "is_done": True, "position": 1}
    r = await chef.post(f"/api/projects/{pid}/nodes/{node['id']}/checklist", json=body, headers=h)
    assert r.status_code == 201
    items = r.json()["checklist"]
    assert [i["label"] for i in items] == ["Un", "Deux", "Trois"]
    assert items[1]["id"] == deux["id"] and items[1]["is_done"] is True
    r = await chef.post(f"/api/projects/{pid}/nodes/{node['id']}/checklist", json=body, headers=h)
    assert r.status_code == 409


async def test_intervention_a_la_corbeille_puis_restauree(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, _, task, _, _ = await _carte(chef, h, pid)
    nodes_before = await _nodes(chef, pid)

    assert (await chef.delete(f"/api/projects/{pid}?confirm=LYO-REIP", headers=h)).status_code == 204
    assert (await chef.get("/api/projects")).json() == []
    # Plus aucune route ne la sert, même pour l'administrateur.
    admin, csrf_a = await login("admin")
    assert (await chef.get(f"/api/projects/{pid}/nodes")).status_code == 404
    assert (await admin.get(f"/api/projects/{pid}/nodes")).status_code == 404
    assert (await admin.get(f"/api/projects/{pid}/export")).status_code == 404
    # Le code reste réservé tant qu'elle est dans la corbeille.
    r = await chef.post("/api/projects", json={"code": "LYO-REIP", "title": "Doublon", "kind": "mixte"}, headers=h)
    assert r.status_code == 409 and "corbeille" in r.json()["detail"]

    listing = (await chef.get("/api/projects/trash")).json()
    assert [(p["code"], p["deleted_by"]) for p in listing] == [("LYO-REIP", "chef")]
    assert len((await admin.get("/api/projects/trash")).json()) == 1
    # Un technicien ne la voit pas et ne peut pas la restaurer.
    tech, csrf_t = await login("tech")
    assert (await tech.get("/api/projects/trash")).json() == []
    assert (await tech.post(f"/api/projects/{pid}/restore", headers={"X-CSRF-Token": csrf_t})).status_code == 404

    assert (await chef.post(f"/api/projects/{pid}/restore", headers=h)).status_code == 204
    assert [p["code"] for p in (await chef.get("/api/projects")).json()] == ["LYO-REIP"]
    assert await _nodes(chef, pid) == nodes_before
    assert (await chef.get("/api/projects/trash")).json() == []
    assert (await chef.post(f"/api/projects/{pid}/restore", headers=h)).status_code == 404


async def test_purge_manuelle_et_apres_delai(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, _, task, _, _ = await _carte(chef, h, pid)
    await chef.delete(f"/api/projects/{pid}/nodes/{task['id']}", headers=h)
    await chef.delete(f"/api/projects/{pid}?confirm=LYO-REIP", headers=h)
    r = await chef.delete(f"/api/projects/{pid}/purge?confirm=FAUX", headers=h)
    assert r.status_code == 422
    assert (await chef.delete(f"/api/projects/{pid}/purge?confirm=LYO-REIP", headers=h)).status_code == 204
    gen, db = await _db()
    assert (await db.execute(select(Project))).first() is None
    assert (await db.execute(select(NodeTrash))).first() is None
    await gen.aclose()

    # Délai réglé par l'administrateur, purge automatique une fois passé.
    admin, csrf_a = await login("admin")
    r = await admin.put("/api/admin/settings", json={"trash": {"days": 7}}, headers={"X-CSRF-Token": csrf_a})
    assert r.status_code == 200 and r.json()["trash"]["days"] == 7
    assert (await admin.get("/api/settings")).json()["trash_days"] == 7
    assert (
        await admin.put("/api/admin/settings", json={"trash": {"days": 0}}, headers={"X-CSRF-Token": csrf_a})
    ).status_code == 422
    r = await admin.post(
        "/api/projects", json={"code": "OLD", "title": "Ancienne", "kind": "mixte"}, headers={"X-CSRF-Token": csrf_a}
    )
    old = r.json()["id"]
    await admin.delete(f"/api/projects/{old}?confirm=OLD", headers={"X-CSRF-Token": csrf_a})
    listing = (await admin.get("/api/projects/trash")).json()
    purge_at = datetime.fromisoformat(listing[0]["purge_at"])
    assert timedelta(days=6) < purge_at - datetime.now(UTC) <= timedelta(days=7)
    gen, db = await _db()
    await db.execute(update(Project).values(deleted_at=datetime.now(UTC) - timedelta(days=8)))
    await db.commit()
    await gen.aclose()
    assert (await admin.get("/api/projects/trash")).json() == []
    gen, db = await _db()
    assert (await db.execute(select(Project))).first() is None
    await gen.aclose()
