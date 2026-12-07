from .conftest import PASSWORD, login

NEW_PW = "Nouveau-mot-de-passe-42"  # noqa: S105


async def test_creation_compte_et_changement_force(ctx):
    admin, csrf = await login("admin")
    r = await admin.post(
        "/api/admin/users", json={"email": "Nina@Exemple.fr", "display_name": "Nina"}, headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 201
    temp = r.json()["temporary_password"]
    assert r.json()["user"]["must_change_password"] is True

    nina, csrf_n = await login("nina@exemple.fr", temp)
    me = (await nina.get("/api/auth/me")).json()
    assert me["user"]["must_change_password"] is True
    # Tout est bloqué tant que le mot de passe n'est pas changé
    r = await nina.get("/api/projects")
    assert r.status_code == 403 and r.json()["detail"] == "password_change_required"

    h = {"X-CSRF-Token": csrf_n}
    r = await nina.post("/api/auth/password", json={"current_password": temp, "new_password": "court"}, headers=h)
    assert r.status_code == 422 and "au moins 12 caractères" in r.json()["detail"]["problems"]
    r = await nina.post(
        "/api/auth/password", json={"current_password": temp, "new_password": "nina-nina-nina-1A"}, headers=h
    )
    assert r.status_code == 422 and "trop facile à deviner" in r.json()["detail"]["problems"]
    r = await nina.post("/api/auth/password", json={"current_password": temp, "new_password": NEW_PW}, headers=h)
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is False
    assert (await nina.get("/api/projects")).status_code == 200

    # L'ancien mot de passe provisoire ne fonctionne plus
    r = await admin.post("/api/auth/login", json={"email": "nina@exemple.fr", "password": temp})
    assert r.status_code == 401


async def test_reservation_admin_et_garde_fous(ctx):
    chef, csrf = await login("chef")
    assert (await chef.get("/api/admin/users")).status_code == 403

    admin, csrf_a = await login("admin")
    h = {"X-CSRF-Token": csrf_a}
    users = {u["email"]: u for u in (await admin.get("/api/admin/users")).json()}
    me_id = users["admin@exemple.fr"]["id"]
    r = await admin.patch(f"/api/admin/users/{me_id}", json={"is_admin": False}, headers=h)
    assert r.status_code == 409

    tech_id = users["tech@exemple.fr"]["id"]
    tech, _ = await login("tech")
    r = await admin.patch(f"/api/admin/users/{tech_id}", json={"is_active": False}, headers=h)
    assert r.status_code == 200
    assert (await tech.get("/api/auth/me")).status_code == 401  # session fermée

    r = await admin.post(f"/api/admin/users/{tech_id}/reset-password", headers=h)
    assert r.status_code == 200 and r.json()["user"]["must_change_password"] is True


async def test_isolation_entre_utilisateurs(ctx):
    pid = ctx["project"]
    externe, _ = await login("externe")
    assert (await externe.get("/api/projects")).json() == []
    assert (await externe.get(f"/api/projects/{pid}/nodes")).status_code == 404
    # L'administrateur voit toutes les interventions, même sans en être membre
    admin, _ = await login("admin")
    assert [p["id"] for p in (await admin.get("/api/projects")).json()] == [str(pid)]
    assert (await admin.get(f"/api/projects/{pid}/nodes")).status_code == 200


async def test_isolation_stricte_si_configuree(ctx, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "admin_sees_all_projects", False)
    admin, _ = await login("admin")
    assert (await admin.get("/api/projects")).json() == []
    assert (await admin.get(f"/api/projects/{ctx['project']}/nodes")).status_code == 404


async def test_membres(ctx):
    pid = ctx["project"]
    chef, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    directory = {u["email"]: u["id"] for u in (await chef.get("/api/users")).json()}
    r = await chef.put(
        f"/api/projects/{pid}/members", json={"user_id": directory["externe@exemple.fr"], "role": "lecteur"}, headers=h
    )
    assert r.status_code == 200 and len(r.json()) == 4
    externe, _ = await login("externe")
    assert (await externe.get(f"/api/projects/{pid}/nodes")).status_code == 200

    # Le dernier chef de projet ne peut pas partir
    r = await chef.delete(f"/api/projects/{pid}/members/{directory['chef@exemple.fr']}", headers=h)
    assert r.status_code == 409

    tech, csrf_t = await login("tech")
    r = await tech.put(
        f"/api/projects/{pid}/members",
        json={"user_id": directory["admin@exemple.fr"], "role": "chef_projet"},
        headers={"X-CSRF-Token": csrf_t},
    )
    assert r.status_code == 403
    assert PASSWORD


async def test_domaines_internes_acceptes(ctx):
    admin, csrf = await login("admin")
    r = await admin.post(
        "/api/admin/users",
        json={"email": "Tech@Corp.Local", "display_name": "Tech local"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201 and r.json()["user"]["email"] == "tech@corp.local"
    r = await admin.post(
        "/api/admin/users", json={"email": "pas une adresse", "display_name": "X"}, headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 422


async def test_premier_administrateur_mot_de_passe_puis_double_auth(ctx):
    """Parcours du compte créé par l'installation : mot de passe provisoire, nouveau mot de
    passe, puis configuration du TOTP, avant de pouvoir travailler."""
    import pyotp

    from app.db import get_db
    from app.main import app
    from app.models import User
    from app.security import hash_password

    temp = "Provisoire-Abc-123456"  # noqa: S105
    async for db in app.dependency_overrides[get_db]():
        db.add(
            User(
                email="admin@mind-map.local",
                display_name="Administrateur",
                password_hash=hash_password(temp),
                is_admin=True,
                must_change_password=True,
                must_enroll_mfa=True,
            )
        )
        await db.commit()

    c, csrf = await login("admin@mind-map.local", temp)
    h = {"X-CSRF-Token": csrf}
    me = (await c.get("/api/auth/me")).json()["user"]
    assert me["must_change_password"] is True and me["mfa_required"] is True
    # La double authentification ne se configure qu'après le nouveau mot de passe
    assert (await c.post("/api/auth/mfa/setup", json={"password": temp}, headers=h)).status_code == 403

    r = await c.post("/api/auth/password", json={"current_password": temp, "new_password": NEW_PW}, headers=h)
    assert r.status_code == 200 and r.json()["user"]["mfa_required"] is True
    r = await c.get("/api/projects")
    assert r.status_code == 403 and r.json()["detail"] == "mfa_enrollment_required"
    # Les préférences (langue, mode) restent modifiables pendant la configuration
    assert (await c.put("/api/me/preferences", json={"lang": "en"}, headers=h)).status_code in (200, 204)

    setup = (await c.post("/api/auth/mfa/setup", json={"password": NEW_PW}, headers=h)).json()
    r = await c.post("/api/auth/mfa/enable", json={"otp": pyotp.TOTP(setup["secret"]).now()}, headers=h)
    assert r.status_code == 200 and r.json()["mfa_enabled"] is True and r.json()["mfa_required"] is False
    assert (await c.get("/api/projects")).status_code == 200


async def test_comptes_existants_sans_double_auth_obligatoire(ctx):
    c, _ = await login("chef")
    assert (await c.get("/api/auth/me")).json()["user"]["mfa_required"] is False
    assert (await c.get("/api/projects")).status_code == 200
