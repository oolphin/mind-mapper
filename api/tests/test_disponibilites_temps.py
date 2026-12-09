"""Disponibilités (congés, astreintes, temps partiel), temps passé et plannings de référence."""

from datetime import UTC, date, datetime, timedelta

from app.routers.baselines import compare

from .conftest import login


async def _me(client) -> str:
    return (await client.get("/api/auth/me")).json()["user"]["id"]


async def _task(client, csrf, pid, title="Bascule cœur", parent=None, minutes=180):
    h = {"X-CSRF-Token": csrf}
    r = await client.post(
        f"/api/projects/{pid}/nodes", json={"parent_id": parent, "kind": "tache", "title": title}, headers=h
    )
    assert r.status_code == 201, r.text
    node = r.json()
    r = await client.patch(
        f"/api/projects/{pid}/nodes/{node['id']}", json={"duration_min": minutes, "version": node["version"]}, headers=h
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_absence_signalee_sur_une_affectation(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    start = datetime(2027, 3, 12, 20, tzinfo=UTC)
    r = await chef.put(
        f"/api/projects/{pid}/window",
        json={"window_start": start.isoformat(), "window_end": (start + timedelta(hours=10)).isoformat()},
        headers=h,
    )
    assert r.status_code == 200
    task = await _task(chef, csrf, pid)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    me_tech = await _me(tech)
    r = await chef.put(f"/api/projects/{pid}/nodes/{task['id']}/assignees/{me_tech}", headers=h)
    assert r.status_code == 200

    # Le technicien pose ses congés lui-même
    r = await tech.post(
        "/api/availability",
        json={
            "user_id": me_tech,
            "kind": "conge",
            "start_at": "2027-03-10T00:00:00Z",
            "end_at": "2027-03-14T00:00:00Z",
            "label": "Vacances au ski",
        },
        headers=ht,
    )
    assert r.status_code == 201, r.text
    period = r.json()
    assert period["can_edit"] and period["label"] == "Vacances au ski"

    # Fin avant le début : refusé
    r = await tech.post(
        "/api/availability",
        json={
            "user_id": me_tech,
            "kind": "conge",
            "start_at": "2027-03-14T00:00:00Z",
            "end_at": "2027-03-10T00:00:00Z",
        },
        headers=ht,
    )
    assert r.status_code == 422

    # Le chef voit le conflit, sans le motif (il n'est pas son manager)
    r = await chef.get(f"/api/projects/{pid}/availability")
    assert r.status_code == 200
    data = r.json()
    assert [c["node_id"] for c in data["conflicts"]] == [task["id"]]
    assert data["conflicts"][0]["kind"] == "conge"
    seen = [p for p in data["periods"] if p["id"] == period["id"]][0]
    assert seen["label"] is None and seen["can_edit"] is False

    # Et ne peut pas la modifier : c'est un compte, pas un intervenant sans connexion
    r = await chef.patch(f"/api/availability/{period['id']}", json={"kind": "absence"}, headers=h)
    assert r.status_code == 403

    # Une astreinte ne fait pas de conflit
    r = await tech.patch(f"/api/availability/{period['id']}", json={"kind": "astreinte"}, headers=ht)
    assert r.status_code == 200 and r.json()["kind"] == "astreinte"
    assert (await chef.get(f"/api/projects/{pid}/availability")).json()["conflicts"] == []

    # Un inconnu ne voit pas ses disponibilités
    ext, _ = await login("externe")
    ids = {p["id"] for p in (await ext.get("/api/availability")).json()["people"]}
    assert me_tech not in ids

    r = await tech.delete(f"/api/availability/{period['id']}", headers=ht)
    assert r.status_code == 204


async def test_intervenant_sans_connexion_gere_par_le_chef(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    r = await chef.post(f"/api/projects/{pid}/people", json={"display_name": "Paul Presta", "email": None}, headers=h)
    assert r.status_code == 201, r.text
    paul = r.json()["id"]
    task = await _task(chef, csrf, pid)
    await chef.put(f"/api/projects/{pid}/nodes/{task['id']}/assignees/{paul}", headers=h)

    # Temps partiel : 4 jours de 6 h
    r = await chef.put(
        f"/api/people/{paul}/work-pattern", json={"hours_per_day": 6, "work_days": [4, 1, 2, 3]}, headers=h
    )
    assert r.status_code == 200 and r.json()["work_days"] == [1, 2, 3, 4]
    people = {p["id"]: p for p in (await chef.get(f"/api/projects/{pid}/availability")).json()["people"]}
    assert people[paul]["can_edit"] and people[paul]["pattern"]["hours_per_day"] == 6
    # Tout vide : retour aux réglages par défaut
    r = await chef.put(f"/api/people/{paul}/work-pattern", json={}, headers=h)
    assert r.status_code == 200 and r.json() is None

    # Le technicien, lui, ne gère pas les disponibilités de Paul
    tech, csrf_t = await login("tech")
    r = await tech.post(
        "/api/availability",
        json={"user_id": paul, "kind": "absence", "start_at": "2027-01-01T00:00:00Z", "end_at": "2027-01-02T00:00:00Z"},
        headers={"X-CSRF-Token": csrf_t},
    )
    assert r.status_code == 403


async def test_temps_passe_prevu_et_reel(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    phase = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "phase", "title": "Nuit"}, headers=h
        )
    ).json()
    task = await _task(chef, csrf, pid, parent=phase["id"], minutes=120)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    me_tech = await _me(tech)
    me_chef = await _me(chef)
    for who in (me_tech, me_chef):
        await chef.put(f"/api/projects/{pid}/nodes/{task['id']}/assignees/{who}", headers=h)

    # Deux saisies le même jour s'additionnent
    day = "2027-03-12"
    r = await tech.post(f"/api/projects/{pid}/nodes/{task['id']}/time", json={"day": day, "minutes": 90}, headers=ht)
    assert r.status_code == 201, r.text
    r = await tech.post(
        f"/api/projects/{pid}/nodes/{task['id']}/time", json={"day": day, "minutes": 30, "note": "Reprise"}, headers=ht
    )
    entry = r.json()
    assert entry["minutes"] == 120 and entry["note"] == "Reprise" and entry["can_edit"]

    # Le technicien ne saisit pas pour le chef ; le chef saisit pour le technicien
    r = await tech.post(
        f"/api/projects/{pid}/nodes/{task['id']}/time", json={"user_id": me_chef, "day": day, "minutes": 10}, headers=ht
    )
    assert r.status_code == 403
    r = await chef.post(
        f"/api/projects/{pid}/nodes/{task['id']}/time",
        json={"user_id": me_chef, "day": day, "minutes": 150},
        headers=h,
    )
    assert r.status_code == 201
    # Le lecteur ne saisit rien
    lec, csrf_l = await login("lecteur")
    r = await lec.post(
        f"/api/projects/{pid}/nodes/{task['id']}/time",
        json={"day": day, "minutes": 10},
        headers={"X-CSRF-Token": csrf_l},
    )
    assert r.status_code == 403

    data = (await chef.get(f"/api/projects/{pid}/time")).json()
    by = {n["node_id"]: n for n in data["nodes"]}
    # Prévu : 2 h × 2 personnes ; la phase additionne
    assert by[task["id"]] == {"node_id": task["id"], "planned_min": 240, "spent_min": 270}
    assert by[phase["id"]]["spent_min"] == 270 and by[phase["id"]]["planned_min"] == 240
    assert data["spent_min"] == 270 and data["can_log_others"] is True

    # Exports
    r = await chef.get(f"/api/projects/{pid}/time.csv?lang=fr")
    assert r.status_code == 200 and r.content.startswith("﻿".encode()) and b"Bascule" in r.content
    r = await chef.get(f"/api/projects/{pid}/time.xlsx?lang=en")
    assert r.status_code == 200 and r.content[:2] == b"PK"

    # Corbeille : le temps reste compté, puis revient sur la tâche restaurée
    r = await chef.delete(f"/api/projects/{pid}/nodes/{task['id']}", headers=h)
    assert r.status_code == 200
    trash_id = r.json()["trash_id"]
    data = (await chef.get(f"/api/projects/{pid}/time")).json()
    assert data["spent_min"] == 270 and data["orphan_min"] == 270
    r = await chef.post(f"/api/projects/{pid}/trash/{trash_id}/restore", headers=h)
    assert r.status_code == 200, r.text
    data = (await chef.get(f"/api/projects/{pid}/time")).json()
    assert data["orphan_min"] == 0
    assert {n["node_id"]: n["spent_min"] for n in data["nodes"]}[task["id"]] == 270

    # Modifier puis supprimer sa saisie
    r = await tech.patch(f"/api/projects/{pid}/time/{entry['id']}", json={"minutes": 60}, headers=ht)
    assert r.status_code == 200 and r.json()["minutes"] == 60
    r = await tech.delete(f"/api/projects/{pid}/time/{entry['id']}", headers=ht)
    assert r.status_code == 204


async def test_feuille_de_temps(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    task = await _task(chef, csrf, pid)
    tech, csrf_t = await login("tech")
    ht = {"X-CSRF-Token": csrf_t}
    me_tech = await _me(tech)
    await chef.put(f"/api/projects/{pid}/nodes/{task['id']}/assignees/{me_tech}", headers=h)

    monday = date(2027, 3, 8)
    q = f"start={monday.isoformat()}&end={(monday + timedelta(days=6)).isoformat()}"
    sheet = (await tech.get(f"/api/people/{me_tech}/timesheet?{q}")).json()
    # La tâche affectée est une ligne prête à remplir
    assert [r["node_id"] for r in sheet["rows"]] == [task["id"]] and sheet["rows"][0]["can_log"]

    r = await tech.put(
        f"/api/people/{me_tech}/timesheet?{q}",
        json={"node_id": task["id"], "day": "2027-03-09", "minutes": 210},
        headers=ht,
    )
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["cells"]["2027-03-09"]["minutes"] == 210 and r.json()["total_min"] == 210
    r = await tech.put(
        f"/api/people/{me_tech}/timesheet?{q}",
        json={"node_id": task["id"], "day": "2027-03-09", "minutes": 0},
        headers=ht,
    )
    assert r.json()["total_min"] == 0

    # Le chef voit la feuille (même intervention) ; un inconnu non
    assert (await chef.get(f"/api/people/{me_tech}/timesheet?{q}")).status_code == 200
    ext, _ = await login("externe")
    assert (await ext.get(f"/api/people/{me_tech}/timesheet?{q}")).status_code == 404
    # Plus de 100 jours : refusé
    assert (await tech.get(f"/api/people/{me_tech}/timesheet?start=2027-01-01&end=2027-06-01")).status_code == 422
    r = await tech.get(f"/api/people/{me_tech}/timesheet.xlsx?{q}")
    assert r.status_code == 200 and r.content[:2] == b"PK"


async def test_reference_de_planning_et_glissements(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    start = datetime(2027, 3, 12, 20, tzinfo=UTC)
    await chef.put(f"/api/projects/{pid}/window", json={"window_start": start.isoformat()}, headers=h)
    a = await _task(chef, csrf, pid, "Sauvegarde", minutes=60)
    b = await _task(chef, csrf, pid, "Bascule", minutes=120)
    await chef.post(f"/api/projects/{pid}/dependencies", json={"node_id": b["id"], "depends_on_id": a["id"]}, headers=h)

    tech, csrf_t = await login("tech")
    r = await tech.post(f"/api/projects/{pid}/baselines", json={"name": "Validé"}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403
    r = await chef.post(
        f"/api/projects/{pid}/baselines", json={"name": "Planning validé", "is_primary": False}, headers=h
    )
    assert r.status_code == 201, r.text
    base = r.json()
    # La première référence est principale d'office
    assert base["is_primary"] and base["tasks"] == 2

    # La sauvegarde prend une heure de plus : la bascule glisse d'autant
    cur = (await chef.get(f"/api/projects/{pid}/nodes")).json()
    a_now = [n for n in cur if n["id"] == a["id"]][0]
    await chef.patch(
        f"/api/projects/{pid}/nodes/{a['id']}", json={"duration_min": 120, "version": a_now["version"]}, headers=h
    )
    c = await _task(chef, csrf, pid, "Recette", minutes=30)
    cmp = (await chef.get(f"/api/projects/{pid}/baselines/{base['id']}/compare")).json()
    by = {i["id"]: i for i in cmp["items"]}
    assert (
        by[b["id"]]["state"] == "moved" and by[b["id"]]["start_delta_min"] == 60 and by[b["id"]]["end_delta_min"] == 60
    )
    assert by[a["id"]]["duration_delta_min"] == 60
    assert by[c["id"]]["state"] == "new"
    assert cmp["end_delta_min"] == 60 and cmp["later"] == 2 and cmp["new"] == 1

    # Deuxième référence, désignée principale : la première ne l'est plus
    r = await chef.post(f"/api/projects/{pid}/baselines", json={"name": "Replanifié"}, headers=h)
    second = r.json()
    listed = {x["id"]: x["is_primary"] for x in (await chef.get(f"/api/projects/{pid}/baselines")).json()}
    assert listed == {base["id"]: False, second["id"]: True}
    r = await chef.patch(
        f"/api/projects/{pid}/baselines/{base['id']}", json={"name": "Initial", "is_primary": True}, headers=h
    )
    assert r.json()["name"] == "Initial" and r.json()["is_primary"]
    assert (await chef.delete(f"/api/projects/{pid}/baselines/{second['id']}", headers=h)).status_code == 204
    assert len((await chef.get(f"/api/projects/{pid}/baselines")).json()) == 1


def test_comparaison_tache_retiree():
    base = [
        {"id": "a", "parent_id": None, "title": "A", "kind": "tache", "level": 0, "start": "2027-01-01T08:00:00+00:00",
         "end": "2027-01-01T09:00:00+00:00", "duration_min": 60},
    ]  # fmt: skip
    lines = compare(base, [])
    assert lines[0]["state"] == "removed" and lines[0]["start"] is None
