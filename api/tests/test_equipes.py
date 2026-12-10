"""Équipes autonomes : accès aux interventions par l'équipe, tâches partagées, fiche d'un membre."""

from .conftest import login
from .test_suppressions import _tree


async def _me(client) -> str:
    return (await client.get("/api/auth/me")).json()["user"]["id"]


async def _team(client, csrf, name="Réseau Lyon"):
    r = await client.post("/api/teams", json={"name": name, "color": "#3366CC"}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 201, r.text
    return r.json()


async def test_equipe_donne_acces_a_ses_interventions(ctx):
    pid = ctx["project"]
    ext, csrf_e = await login("externe")
    he = {"X-CSRF-Token": csrf_e}
    team = await _team(ext, csrf_e)
    assert team["my_role"] == "manager" and team["can_manage"] and team["color"] == "#3366cc"
    assert team["members"] == 1 and team["managers"] == ["externe"]
    # Même nom, casse près : refusé
    assert (await ext.post("/api/teams", json={"name": "réseau  lyon"}, headers=he)).status_code == 409

    # Sans lien, l'intervention reste invisible
    assert (await ext.get("/api/projects")).json() == []
    assert (await ext.get(f"/api/projects/{pid}/nodes")).status_code == 404

    chef, csrf_c = await login("chef")
    hc = {"X-CSRF-Token": csrf_c}
    # Un technicien ne rattache pas d'équipe : c'est la gestion des membres
    tech, csrf_t = await login("tech")
    r = await tech.put(f"/api/projects/{pid}/teams", json={"team_id": team["id"]}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403

    # Équipe associée en lecture
    r = await chef.put(f"/api/projects/{pid}/teams", json={"team_id": team["id"], "role": "lecteur"}, headers=hc)
    assert r.status_code == 200, r.text
    assert r.json()[0]["owner"] is False and r.json()[0]["role"] == "lecteur"
    projects = (await ext.get("/api/projects")).json()
    assert [p["id"] for p in projects] == [str(pid)] and projects[0]["can_edit"] is False
    assert (await ext.get(f"/api/projects/{pid}/nodes")).status_code == 200
    r = await ext.post(f"/api/projects/{pid}/nodes", json={"kind": "phase", "title": "Essai"}, headers=he)
    assert r.status_code == 403

    # Équipe propriétaire : son manager pilote l'intervention
    r = await chef.put(
        f"/api/projects/{pid}/teams", json={"team_id": team["id"], "role": "lecteur", "owner": True}, headers=hc
    )
    assert r.status_code == 200
    assert (await ext.get("/api/projects")).json()[0]["can_edit"] is True
    r = await ext.post(f"/api/projects/{pid}/nodes", json={"kind": "phase", "title": "Essai"}, headers=he)
    assert r.status_code == 201

    # Un intervenant sans connexion entre dans l'équipe, mais ne peut pas la manager
    r = await ext.post(f"/api/teams/{team['id']}/people", json={"display_name": "Paul Presta"}, headers=he)
    assert r.status_code == 201 and r.json()["has_login"] is False
    paul = r.json()["id"]
    r = await ext.put(f"/api/teams/{team['id']}/members", json={"user_id": paul, "role": "manager"}, headers=he)
    assert r.status_code == 422

    # Le technicien rejoint l'équipe comme simple membre : il ne gère pas ses membres
    me_tech = await _me(tech)
    r = await ext.put(f"/api/teams/{team['id']}/members", json={"user_id": me_tech}, headers=he)
    assert r.status_code == 200
    # Un compte qui se connecte reçoit une invitation : il n'est membre qu'après l'avoir acceptée
    assert [i["display_name"] for i in r.json()["invitations"]] == ["tech"]
    assert "tech" not in {m["display_name"] for m in r.json()["member_list"]}
    invites = (await tech.get("/api/me/team-invitations")).json()
    assert [(i["team_name"], i["invited_by"]) for i in invites] == [("Réseau Lyon", "externe")]
    r = await tech.post(f"/api/teams/{team['id']}/invitations/accept", headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 200, r.text
    detail = (await ext.get(f"/api/teams/{team['id']}")).json()
    assert detail["invitations"] == []
    assert {m["display_name"]: m["role"] for m in detail["member_list"]} == {
        "externe": "manager",
        "Paul Presta": "membre",
        "tech": "membre",
    }
    assert detail["project_list"][0]["owner"] is True
    r = await tech.put(
        f"/api/teams/{team['id']}/members", json={"user_id": paul, "role": "membre"}, headers={"X-CSRF-Token": csrf_t}
    )
    assert r.status_code == 403
    # Son rôle direct (technicien) reste au-dessus du lecteur donné par l'équipe
    assert (await tech.get("/api/projects")).json()[0]["can_check"] is True

    # Le dernier manager ne part pas tant qu'il reste du monde
    me_ext = await _me(ext)
    assert (await ext.delete(f"/api/teams/{team['id']}/members/{me_ext}", headers=he)).status_code == 409
    r = await ext.put(f"/api/teams/{team['id']}/members", json={"user_id": me_ext, "role": "membre"}, headers=he)
    assert r.status_code == 409

    # Équipe retirée de l'intervention : l'accès disparaît avec elle
    r = await chef.delete(f"/api/projects/{pid}/teams/{team['id']}", headers=hc)
    assert r.status_code == 200 and r.json() == []
    assert (await ext.get(f"/api/projects/{pid}/nodes")).status_code == 404

    # Suppression : le nom est demandé en confirmation
    url = f"/api/teams/{team['id']}"
    assert (
        await tech.delete(url, params={"confirm": "Réseau Lyon"}, headers={"X-CSRF-Token": csrf_t})
    ).status_code == 403
    assert (await ext.delete(url, params={"confirm": "autre"}, headers=he)).status_code == 422
    assert (await ext.delete(url, params={"confirm": "réseau lyon"}, headers=he)).status_code == 204
    assert (await ext.get("/api/teams")).json() == []


async def test_intervention_creee_pour_une_equipe(ctx):
    tech, csrf = await login("tech")
    h = {"X-CSRF-Token": csrf}
    team = await _team(tech, csrf, "Systèmes")
    ext, csrf_e = await login("externe")
    other = await _team(ext, csrf_e, "Autre équipe")
    body = {"code": "SYS-01", "title": "Migration AD", "kind": "serveurs", "with_template": False}
    # Pas membre de l'équipe : refusé
    r = await tech.post("/api/projects", json={**body, "team_id": other["id"]}, headers=h)
    assert r.status_code == 422
    r = await tech.post("/api/projects", json={**body, "team_id": team["id"]}, headers=h)
    assert r.status_code == 201, r.text
    links = (await tech.get(f"/api/projects/{r.json()['id']}/teams")).json()
    assert links == [
        {
            "team_id": team["id"],
            "name": "Systèmes",
            "color": "#3366cc",
            "owner": True,
            "role": "technicien",
            "members": 1,
        }
    ]
    detail = (await tech.get(f"/api/teams/{team['id']}")).json()
    assert [p["code"] for p in detail["project_list"]] == ["SYS-01"]
    # Le détail d'une équipe reste réservé à ses membres
    assert (await ext.get(f"/api/teams/{team['id']}")).status_code == 404


async def test_tache_partagee_avec_une_autre_equipe(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    ext, csrf_e = await login("externe")
    team = await _team(ext, csrf_e, "Wifi")

    r = await chef.put(f"/api/projects/{pid}/nodes/{child['id']}/teams/{team['id']}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["teams"] == [{"team_id": team["id"]}]
    # L'équipe a été associée à l'intervention : son manager voit la tâche
    links = (await chef.get(f"/api/projects/{pid}/teams")).json()
    assert links[0]["owner"] is False and links[0]["role"] == "technicien"
    nodes = (await ext.get(f"/api/projects/{pid}/nodes")).json()
    assert any(n["id"] == child["id"] and n["teams"] for n in nodes)
    tasks = (await ext.get(f"/api/teams/{team['id']}")).json()["tasks"]
    assert [(t["title"], t["can_open"]) for t in tasks] == [("Tâche", True)]
    # Le technicien ne confie pas de tâche (structure de la carte)
    tech, csrf_t = await login("tech")
    r = await tech.put(f"/api/projects/{pid}/nodes/{sub['id']}/teams/{team['id']}", headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403

    # Corbeille et restauration : l'équipe revient avec la tâche
    r = await chef.delete(f"/api/projects/{pid}/nodes/{child['id']}", headers=h)
    trash_id = r.json()["trash_id"]
    assert (await ext.get(f"/api/teams/{team['id']}")).json()["tasks"] == []
    r = await chef.post(f"/api/projects/{pid}/trash/{trash_id}/restore", headers=h)
    assert r.status_code == 200, r.text
    nodes = {n["id"]: n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    assert nodes[child["id"]]["teams"] == [{"team_id": team["id"]}]

    r = await chef.delete(f"/api/projects/{pid}/nodes/{child['id']}/teams/{team['id']}", headers=h)
    assert r.status_code == 200 and r.json()["teams"] == []
    assert (
        await chef.delete(f"/api/projects/{pid}/nodes/{child['id']}/teams/{team['id']}", headers=h)
    ).status_code == 404


async def test_fiche_d_un_membre_selon_le_lien(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    _, child, _ = await _tree(chef, csrf, pid)
    tech, csrf_t = await login("tech")
    me_tech = await _me(tech)
    await chef.put(f"/api/projects/{pid}/nodes/{child['id']}/assignees/{me_tech}", json={"is_lead": True}, headers=h)

    # Même intervention : fiche partagée, sans l'adresse
    r = await chef.get(f"/api/people/{me_tech}")
    assert r.status_code == 200, r.text
    card = r.json()
    assert card["access"] == "shared" and card["email"] is None
    assert [(p["code"], p["role"], p["can_open"], p["tasks"]) for p in card["projects"]] == [
        ("LYO-REIP", "technicien", True, 1)
    ]
    assert card["tasks"][0]["title"] == "Tâche" and card["tasks"][0]["is_lead"] is True

    # Aucun lien : la fiche n'existe pas pour lui
    ext, csrf_e = await login("externe")
    assert (await ext.get(f"/api/people/{me_tech}")).status_code == 404

    # Devenu son manager : il voit tout, même l'intervention où il n'a pas accès
    team = await _team(ext, csrf_e, "Support")
    await ext.put(f"/api/teams/{team['id']}/members", json={"user_id": me_tech}, headers={"X-CSRF-Token": csrf_e})
    # Tant que l'invitation n'est pas acceptée, il ne voit rien de plus
    assert (await ext.get(f"/api/people/{me_tech}")).status_code == 404
    await tech.post(f"/api/teams/{team['id']}/invitations/accept", headers={"X-CSRF-Token": csrf_t})
    card = (await ext.get(f"/api/people/{me_tech}")).json()
    assert card["access"] == "full" and card["email"] == "tech@exemple.fr"
    assert [(p["code"], p["can_open"]) for p in card["projects"]] == [("LYO-REIP", False)]
    assert card["teams"] == [{"id": team["id"], "name": "Support", "color": "#3366cc", "role": "membre"}]
    assert card["tasks"][0]["can_open"] is False

    # Le technicien voit son manager (même équipe), sans plus
    me_ext = await _me(ext)
    card = (await tech.get(f"/api/people/{me_ext}")).json()
    assert card["access"] == "shared" and card["projects"] == []
    # Le lecteur n'a aucun lien avec lui
    lecteur, _ = await login("lecteur")
    assert (await lecteur.get(f"/api/people/{me_ext}")).status_code == 404

    # Intervenant sans connexion affecté à une tâche : visible des membres de l'intervention
    r = await chef.post(f"/api/projects/{pid}/people", json={"display_name": "Sous-traitant"}, headers=h)
    presta = r.json()["id"]
    await chef.put(f"/api/projects/{pid}/nodes/{child['id']}/assignees/{presta}", headers=h)
    card = (await lecteur.get(f"/api/people/{presta}")).json()
    assert card["has_login"] is False and card["projects"][0]["role"] is None
    assert (await lecteur.get("/api/people/00000000-0000-0000-0000-000000000000")).status_code == 404


async def test_accueil_montre_mon_equipe(ctx):
    ext, csrf_e = await login("externe")
    team = await _team(ext, csrf_e, "Exploitation")
    tech, csrf_t = await login("tech")
    me_tech = await _me(tech)
    await ext.put(f"/api/teams/{team['id']}/members", json={"user_id": me_tech}, headers={"X-CSRF-Token": csrf_e})
    await tech.post(f"/api/teams/{team['id']}/invitations/accept", headers={"X-CSRF-Token": csrf_t})
    params = {"start": "2026-12-07T00:00:00+01:00", "end": "2026-12-14T00:00:00+01:00"}
    people = (await ext.get("/api/me/home", params=params)).json()["people"]
    assert [(p["display_name"], p["managed"], p["teams"], p["has_login"]) for p in people] == [
        ("tech", True, ["Exploitation"], True)
    ]
    # Côté technicien : son manager, et les membres de son intervention
    people = {p["display_name"]: p for p in (await tech.get("/api/me/home", params=params)).json()["people"]}
    assert people["externe"]["managed"] is False and people["externe"]["teams"] == ["Exploitation"]
    assert {"chef", "lecteur", "externe"} <= set(people)
