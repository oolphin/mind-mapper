from .conftest import PASSWORD, login


async def test_login_refuse_et_verrouillage(ctx):
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        for _ in range(5):
            r = await c.post("/api/auth/login", json={"email": "tech@exemple.fr", "password": "mauvais"})
            assert r.status_code == 401
        r = await c.post("/api/auth/login", json={"email": "tech@exemple.fr", "password": PASSWORD})
        assert r.status_code == 429


async def test_cookie_securise_et_csrf(ctx):
    c, csrf = await login("chef")
    pid = ctx["project"]
    r = await c.post(f"/api/projects/{pid}/nodes", json={"kind": "phase", "title": "Préparation"})
    assert r.status_code == 403  # pas de jeton CSRF
    r = await c.post(
        f"/api/projects/{pid}/nodes", json={"kind": "phase", "title": "Préparation"}, headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 201
    assert r.headers["x-frame-options"] == "DENY"


async def test_roles(ctx):
    pid = ctx["project"]
    chef, csrf_c = await login("chef")
    node = (
        await chef.post(
            f"/api/projects/{pid}/nodes",
            json={"kind": "tache", "title": "Backup configs"},
            headers={"X-CSRF-Token": csrf_c},
        )
    ).json()
    url = f"/api/projects/{pid}/nodes/{node['id']}"

    tech, csrf_t = await login("tech")
    r = await tech.patch(url, json={"version": 1, "status": "en_cours"}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 200 and r.json()["version"] == 2
    r = await tech.patch(url, json={"version": 2, "title": "Renommé"}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 403  # le technicien ne touche pas à la structure
    r = await tech.patch(url, json={"version": 1, "status": "termine"}, headers={"X-CSRF-Token": csrf_t})
    assert r.status_code == 409  # version périmée

    lecteur, csrf_l = await login("lecteur")
    assert (await lecteur.get(f"/api/projects/{pid}/nodes")).status_code == 200
    r = await lecteur.patch(url, json={"version": 2, "status": "termine"}, headers={"X-CSRF-Token": csrf_l})
    assert r.status_code == 403

    externe, _ = await login("externe")
    assert (await externe.get(f"/api/projects/{pid}/nodes")).status_code == 404
    assert (await externe.get("/api/projects")).json() == []


async def test_reip_refuse_les_doublons(ctx):
    pid, plan = ctx["project"], str(ctx["plan"])
    c, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    base = {"kind": "serveur", "subnet_plan_id": plan}
    r = await c.post(
        f"/api/projects/{pid}/addressing",
        json={**base, "hostname": "lyo-erp-01", "old_ip": "192.168.10.20", "new_ip": "10.69.20.20"},
        headers=h,
    )
    assert r.status_code == 201 and r.json()[0]["hostname"] == "LYO-ERP-01"
    r = await c.post(
        f"/api/projects/{pid}/addressing",
        json={**base, "hostname": "lyo-fs-01", "old_ip": "192.168.10.25", "new_ip": "10.69.20.20"},
        headers=h,
    )
    assert r.status_code == 422
    assert r.json()["detail"]["issues"] == ["doublon avec LYO-ERP-01"]
