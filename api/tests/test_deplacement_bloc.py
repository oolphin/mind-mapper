"""Déplacement d'une tâche avec ses sous-tâches : réglage de l'installation, choix de chacun,
et enregistrement de toute la grappe en une seule requête."""

from httpx import ASGITransport, AsyncClient

from app.main import app

from .conftest import login
from .test_suppressions import _tree


async def test_reglage_par_defaut_et_modifiable(ctx):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        assert (await anon.get("/api/settings")).json()["map"] == {"drag": "bloc", "animation": True}

    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    r = await admin.put("/api/admin/settings", json={"map": {"drag": "tuile", "animation": False}}, headers=h)
    assert r.status_code == 200 and r.json()["map"] == {"drag": "tuile", "animation": False}
    assert "map" in r.json()["customized"]
    assert (await admin.get("/api/settings")).json()["map"]["drag"] == "tuile"
    assert (await admin.put("/api/admin/settings", json={"map": {"drag": "tout"}}, headers=h)).status_code == 422

    # Seul l'administrateur change le réglage commun
    chef, csrf_c = await login("chef")
    r = await chef.put("/api/admin/settings", json={"map": {"drag": "bloc"}}, headers={"X-CSRF-Token": csrf_c})
    assert r.status_code == 403

    r = await admin.delete("/api/admin/settings/map", headers=h)
    assert r.json()["map"] == {"drag": "bloc", "animation": True}


async def test_choix_personnel(ctx):
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    assert (await chef.get("/api/auth/me")).json()["user"]["drag_mode"] is None
    me = (await chef.put("/api/me/preferences", json={"drag_mode": "tuile"}, headers=h)).json()
    assert me["drag_mode"] == "tuile"
    # Changer la langue ne touche pas au déplacement
    me = (await chef.put("/api/me/preferences", json={"lang": "en"}, headers=h)).json()
    assert me["drag_mode"] == "tuile" and me["lang"] == "en"
    me = (await chef.put("/api/me/preferences", json={"drag_mode": None}, headers=h)).json()
    assert me["drag_mode"] is None
    assert (await chef.put("/api/me/preferences", json={"drag_mode": "x"}, headers=h)).status_code == 422


async def test_grappe_en_une_requete(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    root, child, sub = await _tree(chef, csrf, pid)
    body = {
        "positions": [
            {"id": child["id"], "x": 300, "y": 40},
            {"id": sub["id"], "x": 580, "y": 40},
        ]
    }
    assert (await chef.put(f"/api/projects/{pid}/layout", json=body, headers=h)).status_code == 204
    nodes = {n["id"]: n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    assert (nodes[child["id"]]["x"], nodes[sub["id"]]["x"]) == (300, 580)
    assert nodes[root["id"]]["x"] is None
    # Purement visuel : la version des tâches ne bouge pas, une modification en cours n'est pas bloquée
    assert nodes[child["id"]]["version"] == child["version"]

    # Une seule tuile inconnue et rien n'est enregistré
    body["positions"][1]["x"] = 999
    body["positions"].append({"id": "00000000-0000-0000-0000-000000000000", "x": 1, "y": 1})
    assert (await chef.put(f"/api/projects/{pid}/layout", json=body, headers=h)).status_code == 404
    nodes = {n["id"]: n for n in (await chef.get(f"/api/projects/{pid}/nodes")).json()}
    assert nodes[sub["id"]]["x"] == 580
