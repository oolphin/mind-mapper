"""Chronologie, chemin critique et plan de retour arrière."""

from datetime import UTC, datetime

from .conftest import login

T0 = "2026-12-12T22:00:00+00:00"


async def _add(c, h, pid, title, kind="tache", parent=None):
    r = await c.post(f"/api/projects/{pid}/nodes", json={"parent_id": parent, "kind": kind, "title": title}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


async def _patch(c, h, pid, node, **changes):
    r = await c.patch(
        f"/api/projects/{pid}/nodes/{node['id']}", json={"version": node["version"], **changes}, headers=h
    )
    assert r.status_code == 200, r.text
    return r.json()


async def _dep(c, h, pid, node, before):
    r = await c.post(
        f"/api/projects/{pid}/dependencies", json={"node_id": node["id"], "depends_on_id": before["id"]}, headers=h
    )
    assert r.status_code == 201, r.text


async def _plan(c, h, pid):
    """Préparation (sauvegarde 30 min, doc 20 min) puis bascule (coupure 15 min, re-IP 90 min, tests 30 min)."""
    r = await c.put(
        f"/api/projects/{pid}/window",
        json={"window_start": T0, "window_end": "2026-12-13T02:00:00+00:00", "rollback_deadline": None},
        headers=h,
    )
    assert r.status_code == 200, r.text
    prep = await _add(c, h, pid, "Préparation", "phase")
    bascule = await _add(c, h, pid, "Bascule", "phase")
    save = await _patch(
        c,
        h,
        pid,
        await _add(c, h, pid, "Sauvegarde", parent=prep["id"]),
        duration_min=30,
        rollback_plan="Rien à défaire",
        rollback_min=0,
    )
    doc = await _patch(c, h, pid, await _add(c, h, pid, "Doc", parent=prep["id"]), duration_min=20)
    cut = await _patch(
        c,
        h,
        pid,
        await _add(c, h, pid, "Coupure", parent=bascule["id"]),
        duration_min=15,
        rollback_plan="Rallumer les ports",
        rollback_min=10,
    )
    reip = await _patch(
        c, h, pid, await _add(c, h, pid, "Re-IP", parent=bascule["id"]), duration_min=90, is_no_return=True
    )
    tests = await _patch(c, h, pid, await _add(c, h, pid, "Tests", parent=bascule["id"]), duration_min=30)
    await _dep(c, h, pid, bascule, prep)  # toute la bascule attend toute la préparation
    await _dep(c, h, pid, reip, cut)
    await _dep(c, h, pid, tests, reip)
    return {"prep": prep, "bascule": bascule, "save": save, "doc": doc, "cut": cut, "reip": reip, "tests": tests}


def _at(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


async def test_planning_chemin_critique_et_retour_arriere(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    n = await _plan(chef, h, pid)

    r = await chef.get(f"/api/projects/{pid}/schedule")
    assert r.status_code == 200, r.text
    s = r.json()
    items = {i["id"]: i for i in s["items"]}
    t0 = _at(T0)
    # Préparation en parallèle : la sauvegarde (30 min) fixe la fin de la phase.
    assert _at(items[n["save"]["id"]]["start"]) == t0
    assert items[n["save"]["id"]]["critical"] is True
    assert items[n["doc"]["id"]]["critical"] is False and items[n["doc"]["id"]]["slack_min"] == 10
    # La bascule démarre après la préparation, puis enchaîne coupure, re-IP, tests.
    assert (_at(items[n["cut"]["id"]]["start"]) - t0).seconds == 30 * 60
    assert (_at(s["end"]) - t0).seconds == (30 + 15 + 90 + 30) * 60
    assert s["critical_path"] == [n[k]["id"] for k in ("save", "cut", "reip", "tests")]
    assert items[n["bascule"]["id"]]["critical"] is True
    assert s["overrun_min"] == 0 and s["warnings"] == ["rollback_missing"]

    # Point de non-retour : au début du re-IP. Avant lui : coupure, doc, sauvegarde, dans l'ordre inverse.
    nr = s["no_return"]
    assert _at(nr["at"]) == _at("2026-12-12T22:45:00+00:00")
    assert [x["title"] for x in nr["rollback"]] == ["Coupure", "Sauvegarde", "Doc"]
    assert nr["rollback_min"] == 10 and nr["missing"] == 1
    assert _at(nr["decision_limit"]) == _at("2026-12-13T01:50:00+00:00")

    # Échéance trop tôt et fenêtre trop courte : signalées.
    await _patch(chef, h, pid, n["tests"], due_at="2026-12-13T00:30:00+00:00")
    r = await chef.put(
        f"/api/projects/{pid}/window",
        json={
            "window_start": T0,
            "window_end": "2026-12-13T00:00:00+00:00",
            "rollback_deadline": "2026-12-12T22:30:00+00:00",
        },
        headers=h,
    )
    assert r.status_code == 200
    s = (await chef.get(f"/api/projects/{pid}/schedule")).json()
    assert s["overrun_min"] == 45
    assert s["late"] == [{"id": n["tests"]["id"], "title": "Tests", "minutes": 15}]
    assert {"overrun", "late", "no_return_after_deadline", "rollback_missing"} <= set(s["warnings"])


async def test_recaler_sur_maintenant(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    n = await _plan(chef, h, pid)
    await _patch(chef, h, pid, n["save"], status="termine")
    await _patch(chef, h, pid, n["doc"], status="termine")
    # Fenêtre déjà commencée : recalé sur l'heure actuelle, ce qui reste ne démarre pas avant maintenant.
    r = await chef.put(f"/api/projects/{pid}/window", json={"window_start": "2020-01-01T22:00:00+00:00"}, headers=h)
    assert r.status_code == 200
    prevu = (await chef.get(f"/api/projects/{pid}/schedule")).json()
    assert prevu["from_now"] is False
    s = (await chef.get(f"/api/projects/{pid}/schedule?from_now=true")).json()
    assert s["from_now"] is True
    items = {i["id"]: i for i in s["items"]}
    now = _at(s["now"])
    assert _at(items[n["cut"]["id"]]["start"]) >= now
    assert items[n["save"]["id"]]["critical"] is False
    assert items[n["reip"]["id"]]["critical"] is True
    assert _at(s["end"]) >= now


async def test_droits_et_valeurs(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    node = await _add(chef, h, pid, "Tâche")
    # Durée absurde refusée
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{node['id']}", json={"version": node["version"], "duration_min": -5}, headers=h
    )
    assert r.status_code == 422
    # Fenêtre à l'envers refusée
    r = await chef.put(
        f"/api/projects/{pid}/window",
        json={"window_start": T0, "window_end": "2026-12-12T21:00:00+00:00"},
        headers=h,
    )
    assert r.status_code == 422

    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    assert (await tech.get(f"/api/projects/{pid}/schedule")).status_code == 200
    # Le technicien suit l'avancement mais ne change ni le planning ni le retour arrière.
    r = await tech.patch(
        f"/api/projects/{pid}/nodes/{node['id']}", json={"version": node["version"], "is_no_return": True}, headers=ht
    )
    assert r.status_code == 403
    assert (await tech.put(f"/api/projects/{pid}/window", json={}, headers=ht)).status_code == 403
    externe, _ = await login("externe")
    assert (await externe.get(f"/api/projects/{pid}/schedule")).status_code == 404

    # Sans durée : une heure estimée, signalée.
    s = (await chef.get(f"/api/projects/{pid}/schedule")).json()
    assert s["items"][0]["estimated"] is True and s["items"][0]["duration_min"] == 60
    assert "estimated" in s["warnings"]


async def test_boucle_par_les_phases(ctx):
    """A attend B (phases), et une tâche de B attend une tâche de A : signalé, sans planter."""
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    a = await _add(chef, h, pid, "A", "phase")
    b = await _add(chef, h, pid, "B", "phase")
    a1 = await _add(chef, h, pid, "a1", parent=a["id"])
    b1 = await _add(chef, h, pid, "b1", parent=b["id"])
    await _dep(chef, h, pid, a, b)
    await _dep(chef, h, pid, b1, a1)
    s = (await chef.get(f"/api/projects/{pid}/schedule")).json()
    assert "loop" in s["warnings"]
    assert len(s["items"]) == 4


async def test_export_et_corbeille_gardent_le_planning(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    node = await _patch(
        chef,
        h,
        pid,
        await _add(chef, h, pid, "Bascule"),
        duration_min=45,
        rollback_plan="Remettre l'ancienne IP",
        rollback_min=20,
        is_no_return=True,
        start_at="2026-12-12T23:00:00+00:00",
    )
    exp = (await chef.get(f"/api/projects/{pid}/export")).json()
    x = next(n for n in exp["nodes"] if n["title"] == "Bascule")
    assert (x["duration_min"], x["rollback_min"], x["is_no_return"]) == (45, 20, True)
    assert x["rollback_plan"] == "Remettre l'ancienne IP"

    r = await chef.delete(f"/api/projects/{pid}/nodes/{node['id']}", headers=h)
    assert r.status_code == 200, r.text
    trash_id = r.json()["trash_id"]
    r = await chef.post(f"/api/projects/{pid}/trash/{trash_id}/restore", headers=h)
    assert r.status_code == 200, r.text
    back = next(n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json() if n["id"] == node["id"])
    assert (back["duration_min"], back["rollback_min"], back["is_no_return"]) == (45, 20, True)
    assert _at(back["start_at"]) == _at("2026-12-12T23:00:00+00:00")


async def test_preparation_et_cloture_hors_fenetre(ctx):
    """La préparation des jours d'avant n'est pas à défaire ; la clôture prévue après ne compte pas en dépassement."""
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    await chef.put(
        f"/api/projects/{pid}/window",
        json={"window_start": T0, "window_end": "2026-12-13T02:00:00+00:00"},
        headers=h,
    )
    cablage = await _patch(
        chef, h, pid, await _add(chef, h, pid, "Câblage"), start_at="2026-12-05T08:00:00+00:00", duration_min=480
    )
    coupure = await _patch(chef, h, pid, await _add(chef, h, pid, "Coupure"), duration_min=30, rollback_min=10)
    bascule = await _patch(chef, h, pid, await _add(chef, h, pid, "Bascule"), duration_min=60, is_no_return=True)
    plans = await _patch(
        chef, h, pid, await _add(chef, h, pid, "Livraison des plans"), start_at="2026-12-14T09:00:00+00:00"
    )
    await _dep(chef, h, pid, coupure, cablage)
    await _dep(chef, h, pid, bascule, coupure)
    s = (await chef.get(f"/api/projects/{pid}/schedule")).json()
    items = {i["id"]: i for i in s["items"]}
    assert _at(items[cablage["id"]]["start"]) == _at("2026-12-05T08:00:00+00:00")
    assert _at(s["start"]) == _at("2026-12-05T08:00:00+00:00")
    assert _at(items[coupure["id"]]["start"]) == _at(T0)
    assert [r["title"] for r in s["no_return"]["rollback"]] == ["Coupure"]
    assert s["overrun_min"] == 0 and "overrun" not in s["warnings"]
    assert _at(s["end"]) == _at(items[plans["id"]]["end"])
    # La fin qui compte est celle de la bascule : c'est elle que le chemin critique explique.
    assert _at(s["work_end"]) == _at(items[bascule["id"]]["end"])
    assert items[plans["id"]]["critical"] is False
    assert s["critical_path"] == [coupure["id"], bascule["id"]]
