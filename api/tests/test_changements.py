"""Demandes de changement : cycle, approbateurs, comité, fenêtres de maintenance et gel, jour J."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app import changes as rules
from app.custom import ChangePolicy

from .conftest import login

START = datetime(2027, 3, 6, 22, 0, tzinfo=UTC)  # un samedi soir


def _iso(dt: datetime) -> str:
    return dt.isoformat()


async def _people(client) -> dict[str, str]:
    return {p["display_name"]: p["id"] for p in (await client.get("/api/users")).json()}


async def _draft(client, h, pid, **fields) -> dict:
    r = await client.post(
        f"/api/projects/{pid}/changes", json={"title": "Bascule du cœur de réseau", **fields}, headers=h
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _plan(client, h, ch, start=START, hours=4, **extra) -> dict:
    r = await client.patch(
        f"/api/changes/{ch['id']}",
        json={
            "version": ch["version"],
            "planned_start": _iso(start),
            "planned_end": _iso(start + timedelta(hours=hours)),
            **extra,
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_cycle_complet(ctx):
    pid = ctx["project"]
    tech, ct = await login("tech")
    ht = {"X-CSRF-Token": ct}
    chef, cc = await login("chef")
    hc = {"X-CSRF-Token": cc}

    # Le lecteur ne crée pas de demande
    lecteur, cl = await login("lecteur")
    r = await lecteur.post(f"/api/projects/{pid}/changes", json={"title": "x"}, headers={"X-CSRF-Token": cl})
    assert r.status_code == 403

    ch = await _draft(tech, ht, pid)
    assert ch["ref"] == "RFC-001" and ch["state"] == "brouillon"
    assert ch["can_edit"] and ch["can_submit"]
    # Sans créneau, on ne soumet pas
    r = await tech.post(f"/api/changes/{ch['id']}/submit", headers=ht)
    assert r.status_code == 422

    ch = await _plan(tech, ht, ch, risk_probability=3, risk_impact=4, reason="Fin de support du cœur actuel")
    assert ch["risk_level"] == "eleve"
    # Par défaut, ce sont les chefs de projet qui approuvent (hors demandeur)
    assert [p["name"] for p in ch["board"]] == ["chef"] and ch["board_source"] == "chefs"

    r = await tech.post(f"/api/changes/{ch['id']}/submit", headers=ht)
    assert r.status_code == 200, r.text
    ch = r.json()
    assert ch["state"] == "soumis" and ch["can_edit"] is False

    # Le chef de projet est prévenu
    inbox = (await chef.get("/api/me/notifications")).json()
    assert inbox["items"][0]["event"] == "change"
    assert "RFC-001" in inbox["items"][0]["title"]

    # Le technicien ne tranche pas sa propre demande
    r = await tech.post(f"/api/changes/{ch['id']}/decision", json={"decision": "approuve"}, headers=ht)
    assert r.status_code == 403
    # Un refus sans motif est refusé
    r = await chef.post(f"/api/changes/{ch['id']}/decision", json={"decision": "refuse"}, headers=hc)
    assert r.status_code == 422
    r = await chef.post(
        f"/api/changes/{ch['id']}/decision", json={"decision": "refuse", "comment": "Pas de test de retour"}, headers=hc
    )
    ch = r.json()
    assert ch["state"] == "refuse" and ch["approvals"][0]["decision"] == "refuse"

    # Revue : nouveau passage, les avis tombent
    r = await tech.post(f"/api/changes/{ch['id']}/revise", json={"comment": "Retour testé en maquette"}, headers=ht)
    ch = r.json()
    assert ch["state"] == "brouillon" and ch["round"] == 2 and ch["approvals"] == []
    ch = (
        await tech.patch(
            f"/api/changes/{ch['id']}", json={"version": ch["version"], "tests": "Ping des passerelles"}, headers=ht
        )
    ).json()
    await tech.post(f"/api/changes/{ch['id']}/submit", headers=ht)
    r = await chef.post(f"/api/changes/{ch['id']}/decision", json={"decision": "approuve"}, headers=hc)
    ch = r.json()
    assert ch["state"] == "approuve"
    # Deuxième avis : refusé
    r = await chef.post(f"/api/changes/{ch['id']}/decision", json={"decision": "approuve"}, headers=hc)
    assert r.status_code == 409

    # Démarrer une tâche fait passer le changement « en cours »
    task = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "tache", "title": "Migrer"}, headers=hc
        )
    ).json()
    r = await tech.post(f"/api/projects/{pid}/nodes/{task['id']}/live", json={"action": "start"}, headers=ht)
    assert r.status_code == 200
    ch = (await tech.get(f"/api/changes/{ch['id']}")).json()
    assert ch["state"] == "en_cours" and ch["started_at"]
    assert ch["history"][-1]["action"] == "start"

    # Un échec demande un bilan
    r = await tech.post(f"/api/changes/{ch['id']}/finish", json={"outcome": "retour_arriere"}, headers=ht)
    assert r.status_code == 422
    r = await tech.post(
        f"/api/changes/{ch['id']}/finish",
        json={"outcome": "retour_arriere", "review": "Perte du BGP, retour à 01:10"},
        headers=ht,
    )
    ch = r.json()
    assert ch["state"] == "termine" and ch["outcome"] == "retour_arriere"

    # Le jour J affiche les changements
    board = (await tech.get(f"/api/projects/{pid}/live")).json()
    assert board["changes"][0]["ref"] == "RFC-001" and board["change_gate"] is False

    # Journal
    from app.models import AuditLog  # noqa: F401  (journal vérifié par le rapport ailleurs)


async def test_changement_standard_pre_approuve(ctx):
    pid = ctx["project"]
    chef, cc = await login("chef")
    hc = {"X-CSRF-Token": cc}
    ch = await _draft(chef, hc, pid, category="standard")
    ch = await _plan(chef, hc, ch)
    ch = (await chef.post(f"/api/changes/{ch['id']}/submit", headers=hc)).json()
    assert ch["state"] == "approuve"
    assert [h["action"] for h in ch["history"]][-2:] == ["submit", "preapproved"]


async def test_approbateurs_designes_et_cab(ctx):
    pid = ctx["project"]
    admin, ca = await login("admin")
    ha = {"X-CSRF-Token": ca}
    ids = await _people(admin)
    chef, cc = await login("chef")
    hc = {"X-CSRF-Token": cc}

    # Comité : l'externe (sans rôle sur l'intervention) et le lecteur, quorum de 2
    r = await admin.put(
        "/api/admin/settings",
        json={"changes": {"cab": [ids["externe"], ids["lecteur"]], "quorum": 2}},
        headers=ha,
    )
    assert r.status_code == 200, r.text
    ch = await _draft(chef, hc, pid)
    ch = await _plan(chef, hc, ch)
    assert ch["board_source"] == "cab" and ch["needed"] == 2
    await chef.post(f"/api/changes/{ch['id']}/submit", headers=hc)

    # Le membre du comité sans rôle voit la demande dans la vue d'ensemble et peut l'approuver
    ext, ce = await login("externe")
    he = {"X-CSRF-Token": ce}
    over = (await ext.get("/api/changes")).json()
    assert over["to_decide"] == 1 and over["items"][0]["id"] == ch["id"]
    # mais pas l'intervention elle-même
    assert (await ext.get(f"/api/projects/{pid}/changes")).status_code == 404
    r = await ext.post(f"/api/changes/{ch['id']}/decision", json={"decision": "approuve"}, headers=he)
    assert r.json()["state"] == "soumis"  # il faut deux avis
    lec, cl = await login("lecteur")
    r = await lec.post(f"/api/changes/{ch['id']}/decision", json={"decision": "approuve"}, headers={"X-CSRF-Token": cl})
    assert r.json()["state"] == "approuve"

    # Approbateurs désignés : ils signent tous
    ch2 = await _draft(chef, hc, pid, title="Changement des bornes wifi")
    ch2 = await _plan(chef, hc, ch2, approvers=[ids["tech"]])
    assert ch2["board_source"] == "designes" and [p["name"] for p in ch2["approvers"]] == ["tech"]
    # Un inconnu de l'intervention et du comité ne peut pas être désigné
    r = await chef.patch(
        f"/api/changes/{ch2['id']}", json={"version": ch2["version"], "approvers": [ids["admin"]]}, headers=hc
    )
    assert r.status_code == 422

    # Un tiers ne voit rien
    r = await ext.get(f"/api/changes/{ch2['id']}")
    assert r.status_code == 404

    # Vue d'ensemble avec une demande planifiée et une sans date : le tri ne doit pas casser
    await _draft(chef, hc, pid, title="Sans date")
    r = await chef.get("/api/changes")
    assert r.status_code == 200, r.text
    assert len(r.json()["items"]) == 3


async def test_gel_et_fenetres(ctx):
    pid = ctx["project"]
    admin, ca = await login("admin")
    ha = {"X-CSRF-Token": ca}
    chef, cc = await login("chef")
    hc = {"X-CSRF-Token": cc}
    tech, ct = await login("tech")

    # Seul l'administrateur crée une fenêtre commune ; le chef de projet, celles de son intervention
    body = {
        "kind": "gel",
        "title": "Gel de fin d'année",
        "starts_at": _iso(START - timedelta(days=1)),
        "ends_at": _iso(START + timedelta(days=3)),
    }
    assert (await chef.post("/api/changes/windows", json=body, headers=hc)).status_code == 403
    r = await admin.post("/api/changes/windows", json=body, headers=ha)
    assert r.status_code == 201, r.text
    gel = r.json()
    r = await tech.post("/api/changes/windows", json={**body, "project_id": str(pid)}, headers={"X-CSRF-Token": ct})
    assert r.status_code == 403
    weekly = {
        "project_id": str(pid),
        "kind": "maintenance",
        "title": "Créneau du mardi soir",
        "starts_at": "2027-03-02T21:00:00+00:00",
        "ends_at": "2027-03-03T02:00:00+00:00",
        "weekly": True,
    }
    r = await chef.post("/api/changes/windows", json=weekly, headers=hc)
    assert r.status_code == 201, r.text

    ch = await _draft(chef, hc, pid)
    ch = await _plan(chef, hc, ch)
    codes = {i["code"]: i["blocking"] for i in ch["issues"]}
    assert codes == {"gel": True, "hors_fenetre": False}
    r = await chef.post(f"/api/changes/{ch['id']}/submit", headers=hc)
    assert r.status_code == 409 and "gel" in r.json()["detail"]

    # Un changement urgent passe malgré le gel, avec un avertissement
    ch = (
        await chef.patch(f"/api/changes/{ch['id']}", json={"version": ch["version"], "category": "urgent"}, headers=hc)
    ).json()
    assert {i["code"]: i["blocking"] for i in ch["issues"]}["gel"] is False
    r = await chef.post(f"/api/changes/{ch['id']}/submit", headers=hc)
    assert r.status_code == 200 and r.json()["state"] == "soumis"

    # Dans le créneau du mardi, trois semaines plus tard : rien à redire
    ch2 = await _draft(chef, hc, pid, title="Mise à jour des firewalls")
    ch2 = await _plan(chef, hc, ch2, start=datetime(2027, 3, 23, 22, 0, tzinfo=UTC), hours=3)
    assert ch2["issues"] == []

    # Calendrier : la fenêtre hebdomadaire se répète, le gel apparaît
    cal = (
        await chef.get(
            "/api/changes-calendar",
            params={"start": "2027-03-01T00:00:00Z", "end": "2027-03-31T00:00:00Z"},
        )
    ).json()
    assert sum(1 for s in cal["slots"] if s["kind"] == "maintenance") == 5
    assert any(s["kind"] == "gel" for s in cal["slots"])
    assert {c["ref"] for c in cal["changes"]} == {"RFC-001", "RFC-002"}

    # Le gel se retire
    assert (await admin.delete(f"/api/changes/windows/{gel['id']}", headers=ha)).status_code == 204


async def test_jour_j_attend_un_changement_approuve(ctx):
    pid = ctx["project"]
    admin, ca = await login("admin")
    await admin.put("/api/admin/settings", json={"changes": {"gate_dayj": True}}, headers={"X-CSRF-Token": ca})
    chef, cc = await login("chef")
    hc = {"X-CSRF-Token": cc}
    task = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "tache", "title": "Migrer"}, headers=hc
        )
    ).json()
    r = await chef.post(f"/api/projects/{pid}/nodes/{task['id']}/live", json={"action": "start"}, headers=hc)
    assert r.status_code == 409
    assert (await chef.get(f"/api/projects/{pid}/live")).json()["change_gate"] is True
    ch = await _draft(chef, hc, pid, category="standard")
    ch = await _plan(chef, hc, ch)
    await chef.post(f"/api/changes/{ch['id']}/submit", headers=hc)
    r = await chef.post(f"/api/projects/{pid}/nodes/{task['id']}/live", json={"action": "start"}, headers=hc)
    assert r.status_code == 200


async def test_prerempli_depuis_l_intervention(ctx):
    pid = ctx["project"]
    chef, cc = await login("chef")
    hc = {"X-CSRF-Token": cc}
    await chef.put(
        f"/api/projects/{pid}/window",
        json={"window_start": _iso(START), "window_end": _iso(START + timedelta(hours=6))},
        headers=hc,
    )
    node = (
        await chef.post(
            f"/api/projects/{pid}/nodes", json={"parent_id": None, "kind": "tache", "title": "Bascule DHCP"}, headers=hc
        )
    ).json()
    r = await chef.patch(
        f"/api/projects/{pid}/nodes/{node['id']}",
        json={"version": node["version"], "rollback_plan": "Rallumer l'ancien DHCP", "rollback_min": 15},
        headers=hc,
    )
    assert r.status_code == 200, r.text
    ch = await _draft(chef, hc, pid)
    assert ch["planned_start"].startswith("2027-03-06T22:00")
    assert "Rallumer l'ancien DHCP" in ch["rollback"] and "15 min" in ch["rollback"]
    assert "Serveurs" in ch["services"]
    # Sans préremplissage : vide
    ch2 = await _draft(chef, hc, pid, prefill=False)
    assert ch2["rollback"] is None and ch2["planned_start"] is None


def test_occurrences_hebdomadaires():
    w = SimpleNamespace(
        starts_at=datetime(2027, 1, 5, 21, tzinfo=UTC),
        ends_at=datetime(2027, 1, 6, 2, tzinfo=UTC),
        weekly=True,
        until=datetime(2027, 2, 1, tzinfo=UTC),
    )
    hits = rules.occurrences(w, datetime(2027, 1, 1, tzinfo=UTC), datetime(2027, 3, 1, tzinfo=UTC))
    assert [h[0].day for h in hits] == [5, 12, 19, 26]
    # Une plage qui commence au milieu d'un créneau le compte
    hits = rules.occurrences(w, datetime(2027, 1, 13, 1, tzinfo=UTC), datetime(2027, 1, 13, 3, tzinfo=UTC))
    assert len(hits) == 1 and hits[0][0].day == 12


def test_prevenance_et_chevauchement():
    policy = ChangePolicy(lead_days=5)
    now = datetime(2027, 3, 1, tzinfo=UTC)
    ch = SimpleNamespace(
        id=1,
        project_id=1,
        number=1,
        category="normal",
        state="brouillon",
        submitted_at=None,
        planned_start=now + timedelta(days=2),
        planned_end=now + timedelta(days=2, hours=2),
    )
    other = SimpleNamespace(
        id=2,
        project_id=1,
        number=2,
        state="approuve",
        planned_start=now + timedelta(days=2, hours=1),
        planned_end=now + timedelta(days=2, hours=5),
    )
    issues = rules.check_slot(ch, [], [other], policy, when=now)
    assert {i.code for i in issues} == {"prevenance", "chevauchement"}
    assert next(i for i in issues if i.code == "chevauchement").detail == "RFC-002"
    assert rules.risk_level(1, 3) == "faible" and rules.risk_level(5, 5) == "critique"
