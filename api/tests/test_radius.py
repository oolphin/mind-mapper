"""Comptes du domaine par RADIUS : protocole, réglages, connexion, second facteur et écran de test."""

import base64
import os

import pyotp
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.db import get_db
from app.main import app
from app.models import AppSetting, AuditLog, LoginAttempt, User
from app.radius import client, crypto

from .conftest import login
from .radius_fake import Account, FakeRadius

DOMAIN_PW = "Mot-de-passe-AD-2026"  # noqa: S105


def web(ip: str = "198.51.100.7") -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, client=(ip, 4000)), base_url="http://test")


async def db_session():
    gen = app.dependency_overrides[get_db]()
    return gen, await gen.__anext__()


@pytest.fixture
async def fake():
    server = await FakeRadius(
        accounts={
            "jdupont@corp.local": Account(DOMAIN_PW, classes=["mm-admins"]),
            "mmartin@corp.local": Account(DOMAIN_PW, classes=["mm-users"]),
            "otp@corp.local": Account(DOMAIN_PW, otp="424242"),
            "jdupont": Account(DOMAIN_PW),
            "CORP\\jdupont": Account(DOMAIN_PW),
        }
    ).start()
    yield server
    server.stop()


def servers(fake: FakeRadius) -> list[client.Server]:
    return [client.Server("127.0.0.1", fake.port, fake.secret)]


FAST = client.Options(timeout=0.4, retries=0)


# --- Vecteurs officiels ----------------------------------------------------------------------


def test_vecteurs_rfc_2759_mschapv2():
    auth = bytes.fromhex("5B5D7C7D7B3F2F3E3C2C602132262628")
    peer = bytes.fromhex("21402324255E262A28295F2B3A337C7E")
    assert crypto.challenge_hash(peer, auth, "User").hex() == "d02e4386bce91226"
    assert crypto.nt_password_hash("clientPass").hex() == "44ebba8d5312b8d611474411f56989ae"
    nt = crypto.mschapv2_nt_response(auth, peer, "User", "clientPass")
    assert nt.hex() == "82309ecd8d708b5ea08faa3981cd83544233114a3d85d6df"
    proof = crypto.mschapv2_authenticator_response("clientPass", nt, peer, auth, "User")
    assert proof == "S=407A5589115FD0D6209F510FE9C04566932CDA56"
    # Le préfixe DOMAINE\ ne compte pas dans le calcul (RFC 2759, 8.2)
    assert crypto.challenge_hash(peer, auth, "CORP\\User") == crypto.challenge_hash(peer, auth, "User")


def test_vecteurs_rfc_2433_mschap_et_md4():
    nt = crypto.challenge_response(bytes.fromhex("102DB5DF085D3041"), crypto.nt_password_hash("MyPw"))
    assert nt.hex() == "4e9d3c8f9cfd385d5bf4d3246791956ca4c351ab409a3d61"
    assert crypto.md4(b"").hex() == "31d6cfe0d16ae931b73c59d7e0c089c0"
    assert crypto.md4(b"abc").hex() == "a448017aaf21d8525fc10ae87aa6729d"


def test_pap_masque_et_retrouve():
    # Authentificateur fixe : avec des octets tirés au hasard, un mot de passe d'une lettre finit
    # parfois par apparaître tel quel dans le résultat masqué, et le test échouerait une fois sur seize.
    auth = bytes.fromhex("8f3a61c2d47e09b5a1f06c3e7d2b4859")
    for pw in (b"a", b"x" * 16, b"y" * 17, "accentué-€".encode()):
        hidden = crypto.pap_hide(pw, b"s3cret", auth)
        padded = pw + b"\0" * (-len(pw) % 16)
        assert len(hidden) == len(padded) and hidden != padded and pw not in hidden
        assert crypto.pap_reveal(hidden, b"s3cret", auth) == pw


# --- Client ------------------------------------------------------------------------------------


@pytest.mark.parametrize("method", client.METHODS)
async def test_chaque_methode_accepte_et_refuse(fake, method):
    ok = await client.authenticate(servers(fake), FAST, "jdupont@corp.local", DOMAIN_PW, method)
    assert ok.outcome == "accept", ok.message
    assert ok.message_authenticator == "valid"
    if method in ("mschapv2", "eap-mschapv2"):
        assert ok.server_proof is True
    if not method.startswith("eap"):
        assert ok.classes == ["mm-admins"]
    ko = await client.authenticate(servers(fake), FAST, "jdupont@corp.local", "mauvais", method)
    assert ko.outcome == "reject"


async def test_bascule_vers_le_serveur_de_secours(fake):
    dead = client.Server("127.0.0.1", 9, b"x", "primaire")
    res = await client.authenticate([dead, *servers(fake)], FAST, "jdupont@corp.local", DOMAIN_PW, "pap")
    assert res.ok and res.server_index == 1
    assert res.tried[0] == "primaire"


async def test_secret_faux_ou_serveur_muet(fake):
    res = await client.authenticate(
        [client.Server("127.0.0.1", fake.port, b"autre")], FAST, "jdupont@corp.local", DOMAIN_PW, "pap"
    )
    assert res.outcome == "timeout"
    fake.silent = True
    res = await client.authenticate(servers(fake), FAST, "jdupont@corp.local", DOMAIN_PW, "pap")
    assert res.outcome == "timeout"


async def test_message_authenticator_exige_blastradius(fake):
    fake.no_message_authenticator = True
    res = await client.authenticate(servers(fake), FAST, "jdupont@corp.local", DOMAIN_PW, "pap")
    assert res.outcome == "error" and "Message-Authenticator" in res.message
    relaxed = client.Options(timeout=0.4, retries=0, require_message_authenticator=False)
    res = await client.authenticate(servers(fake), relaxed, "jdupont@corp.local", DOMAIN_PW, "pap")
    assert res.ok and res.message_authenticator == "absent"


async def test_mschapv2_sans_preuve_du_serveur_refuse(fake):
    fake.bad_mschapv2_proof = True
    res = await client.authenticate(servers(fake), FAST, "jdupont@corp.local", DOMAIN_PW, "mschapv2")
    assert res.outcome == "reject" and res.server_proof is False


async def test_second_facteur_access_challenge(fake):
    res = await client.authenticate(servers(fake), FAST, "otp@corp.local", DOMAIN_PW, "pap")
    assert res.outcome == "challenge" and res.state and "SMS" in res.message
    bad = await client.authenticate(servers(fake), FAST, "otp@corp.local", "000000", state=res.state)
    assert bad.outcome == "reject"
    res = await client.authenticate(servers(fake), FAST, "otp@corp.local", DOMAIN_PW, "pap")
    ok = await client.authenticate(servers(fake), FAST, "otp@corp.local", "424242", state=res.state)
    assert ok.ok


# --- Réglages ----------------------------------------------------------------------------------


async def configure(admin: AsyncClient, csrf: str, fake: FakeRadius, **extra) -> dict:
    body = {
        "enabled": True,
        "servers": [{"host": "127.0.0.1", "port": fake.port, "label": "dc1", "secret": fake.secret.decode()}],
        "method": "mschapv2",
        "timeout": 1,
        "retries": 0,
        "domains": ["corp.local"],
        **extra,
    }
    r = await admin.put("/api/admin/radius", json=body, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    return r.json()


async def test_secret_chiffre_jamais_renvoye(ctx, fake):
    admin, csrf = await login("admin")
    out = await configure(admin, csrf, fake)
    assert out["servers"][0]["has_secret"] is True
    assert "secret" not in str(out["servers"]).replace("has_secret", "")
    gen, db = await db_session()
    row = await db.get(AppSetting, "radius")
    assert fake.secret.decode() not in str(row.value)
    # Réenregistrer sans resaisir le secret le garde
    body = {**out, "servers": [{"host": "127.0.0.1", "port": fake.port, "label": "dc1"}]}
    r = await admin.put("/api/admin/radius", json=body, headers={"X-CSRF-Token": csrf})
    assert r.json()["servers"][0]["has_secret"] is True
    assert (await admin.get("/api/admin/radius")).json()["servers"][0]["has_secret"] is True
    await gen.aclose()


async def test_reglages_reserves_aux_admins(ctx):
    tech, _ = await login("tech")
    assert (await tech.get("/api/admin/radius")).status_code == 403


async def test_activation_sans_serveur_refusee(ctx):
    admin, csrf = await login("admin")
    r = await admin.put("/api/admin/radius", json={"enabled": True, "servers": []}, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 422


# --- Connexion des comptes du domaine -----------------------------------------------------------


async def test_premiere_connexion_cree_le_compte(ctx, fake):
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake, group_rules=[{"value": "mm-admins", "admin": True}])
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "JDupont@corp.local", "password": DOMAIN_PW})
        assert r.status_code == 200, r.text
        me = r.json()["user"]
        assert me["auth_source"] == "radius" and me["is_admin"] is True
        r = await c.post("/api/auth/login", json={"email": "mmartin@corp.local", "password": DOMAIN_PW})
        assert r.json()["user"]["is_admin"] is False
    gen, db = await db_session()
    user = (await db.execute(select(User).where(User.email == "jdupont@corp.local"))).scalar_one()
    assert user.password_hash is None
    await gen.aclose()


async def test_mauvais_mot_de_passe_compte_et_bloque(ctx, fake):
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake)
    async with web() as c:
        for _ in range(5):
            r = await c.post("/api/auth/login", json={"email": "jdupont@corp.local", "password": "faux"})
            assert r.status_code == 401
        sent = len(fake.requests)
        r = await c.post("/api/auth/login", json={"email": "jdupont@corp.local", "password": DOMAIN_PW})
        assert r.status_code == 429
        # Bloqué : la demande n'est même pas partie vers le serveur (pas de verrouillage AD)
        assert len(fake.requests) == sent


async def test_compte_local_prioritaire_et_secours(ctx, fake):
    """Un administrateur local garde l'accès, même avec RADIUS en panne et son domaine routé."""
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake, domains=["exemple.fr"])
    fake.silent = True
    other, _ = await login("admin")
    assert other is not None


async def test_serveur_muet_503_sans_compter_d_echec(ctx, fake):
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake)
    fake.silent = True
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "jdupont@corp.local", "password": DOMAIN_PW})
        assert r.status_code == 503
    gen, db = await db_session()
    failed = (
        await db.execute(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.result == "failed"))
    ).scalar_one()
    assert failed == 0
    assert (await db.execute(select(AuditLog).where(AuditLog.action == "radius_unreachable"))).first()
    await gen.aclose()


async def test_groupe_exige_et_creation_auto_desactivee(ctx, fake):
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake, required_groups=["mm-admins"])
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "mmartin@corp.local", "password": DOMAIN_PW})
        assert r.status_code == 401
    await configure(admin, csrf, fake, auto_create=False)
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "jdupont@corp.local", "password": DOMAIN_PW})
        assert r.status_code == 401
    # Compte du domaine créé à l'avance par l'administrateur : il passe
    r = await admin.post(
        "/api/admin/users",
        json={"email": "jdupont@corp.local", "display_name": "Jean Dupont", "auth_source": "radius"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 201 and r.json()["temporary_password"] == ""
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "jdupont@corp.local", "password": DOMAIN_PW})
        assert r.status_code == 200
        assert r.json()["user"]["display_name"] == "Jean Dupont"


async def test_domaine_non_route_reste_local(ctx, fake):
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake, domains=["autre.local"])
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "jdupont@corp.local", "password": DOMAIN_PW})
        assert r.status_code == 401
    assert fake.requests == []


async def test_format_du_nom_envoye(ctx, fake):
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake, user_format="strip")
    async with web() as c:
        assert (await c.post("/api/auth/login", json={"email": "jdupont@corp.local", "password": DOMAIN_PW})).is_success
    await configure(admin, csrf, fake, user_format="netbios", netbios="corp")
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "jdupont@corp.local", "password": DOMAIN_PW})
        assert r.is_success
    assert fake.requests[-1].get(1) == b"CORP\\jdupont"


async def test_second_facteur_du_serveur_puis_totp_de_l_appli(ctx, fake):
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake, method="pap")
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "otp@corp.local", "password": DOMAIN_PW})
        assert r.status_code == 401
        detail = r.json()["detail"]
        token = detail["radius_challenge"]
        assert "SMS" in detail["prompt"]
        # Le jeton ne vaut que pour cet identifiant
        r = await c.post(
            "/api/auth/login", json={"email": "jdupont@corp.local", "password": "424242", "challenge": token}
        )
        assert r.status_code == 401 and "radius_challenge" not in str(r.json())
        r = await c.post("/api/auth/login", json={"email": "otp@corp.local", "password": "424242", "challenge": token})
        assert r.status_code == 200, r.text

    # TOTP de l'application activé par la personne : demandé en plus du mot de passe du domaine
    gen, db = await db_session()
    user = (await db.execute(select(User).where(User.email == "otp@corp.local"))).scalar_one()
    secret = pyotp.random_base32()
    user.mfa_secret = secret
    user2 = User(email="mmartin@corp.local", display_name="M", auth_source="radius", mfa_secret=secret)
    db.add(user2)
    await db.commit()
    await gen.aclose()
    async with web("198.51.100.8") as c:
        r = await c.post("/api/auth/login", json={"email": "mmartin@corp.local", "password": DOMAIN_PW})
        assert r.status_code == 401
        r = await c.post(
            "/api/auth/login",
            json={"email": "mmartin@corp.local", "password": DOMAIN_PW, "otp": pyotp.TOTP(secret).now()},
        )
        assert r.status_code == 200


async def test_totp_de_l_appli_impose(ctx, fake):
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake, require_app_totp=True)
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "mmartin@corp.local", "password": DOMAIN_PW})
        assert r.json()["user"]["mfa_required"] is True


async def test_mot_de_passe_du_domaine_non_modifiable_ici(ctx, fake):
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake)
    async with web() as c:
        r = await c.post("/api/auth/login", json={"email": "mmartin@corp.local", "password": DOMAIN_PW})
        user_id, user_csrf = r.json()["user"]["id"], r.json()["csrf_token"]
        r = await c.post(
            "/api/auth/password",
            json={"current_password": DOMAIN_PW, "new_password": "Nouveau-passe-2026!"},
            headers={"X-CSRF-Token": user_csrf},
        )
        assert r.status_code == 409
        # La ressaisie (activation du TOTP) est vérifiée par RADIUS
        r = await c.post("/api/auth/mfa/setup", json={"password": DOMAIN_PW}, headers={"X-CSRF-Token": user_csrf})
        assert r.status_code == 200, r.text
    r = await admin.post(f"/api/admin/users/{user_id}/reset-password", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 409


async def test_ecran_de_connexion_annonce_les_domaines(ctx, fake):
    async with web() as c:
        assert (await c.get("/api/settings")).json()["radius_domains"] is None
    admin, csrf = await login("admin")
    await configure(admin, csrf, fake)
    async with web() as c:
        assert (await c.get("/api/settings")).json()["radius_domains"] == ["corp.local"]


# --- Écran de test -------------------------------------------------------------------------------


async def test_test_depuis_l_interface(ctx, fake):
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    # Serveur saisi à la main, pas encore enregistré
    body = {
        "host": "127.0.0.1",
        "port": fake.port,
        "secret": fake.secret.decode(),
        "method": "mschapv2",
        "timeout": 1,
        "username": "jdupont@corp.local",
        "password": DOMAIN_PW,
    }
    r = await admin.post("/api/admin/radius/test", json=body, headers=h)
    out = r.json()
    assert out["outcome"] == "accept" and out["server_proof"] is True
    assert {"name": "Class", "value": "mm-admins"} in out["attributes"]
    assert out["message_authenticator"] == "valid"
    r = await admin.post("/api/admin/radius/test", json={**body, "password": "faux"}, headers=h)
    assert r.json()["outcome"] == "reject"
    # Serveurs enregistrés, et réponse au second facteur
    await configure(admin, csrf, fake, group_rules=[{"value": "mm-admins", "admin": True}])
    r = await admin.post(
        "/api/admin/radius/test", json={"username": "jdupont@corp.local", "password": DOMAIN_PW}, headers=h
    )
    assert r.json()["would_be_admin"] is True and r.json()["would_be_allowed"] is True
    r = await admin.post(
        "/api/admin/radius/test", json={"username": "otp@corp.local", "password": DOMAIN_PW, "method": "pap"}, headers=h
    )
    out = r.json()
    assert out["outcome"] == "challenge" and out["state"]
    r = await admin.post(
        "/api/admin/radius/test",
        json={"username": "otp@corp.local", "password": "424242", "state": out["state"]},
        headers=h,
    )
    assert r.json()["outcome"] == "accept"
    assert base64.b64decode(out["state"])
    gen, db = await db_session()
    assert (await db.execute(select(AuditLog).where(AuditLog.action == "radius_test"))).first()
    await gen.aclose()


async def test_test_injoignable_traduit(ctx):
    admin, csrf = await login("admin")
    r = await admin.post(
        "/api/admin/radius/test",
        json={"host": "127.0.0.1", "port": 9, "secret": "x", "timeout": 1, "username": "a", "password": "b"},
        headers={"X-CSRF-Token": csrf, "Accept-Language": "en"},
    )
    assert r.json()["outcome"] in ("timeout", "error")


# --- Interopérabilité avec un vrai FreeRADIUS (CI) -------------------------------------------------

FREERADIUS = os.environ.get("MM_TEST_FREERADIUS")


@pytest.mark.skipif(not FREERADIUS, reason="MM_TEST_FREERADIUS non défini (hôte:port:secret)")
@pytest.mark.parametrize("method", client.METHODS)
async def test_freeradius(method):
    host, port, secret = FREERADIUS.split(":", 2)
    srv = [client.Server(host, int(port), secret.encode())]
    opts = client.Options(timeout=2, retries=1)
    ok = await client.authenticate(srv, opts, "jdupont", "Domaine-Passe-2026", method)
    assert ok.outcome == "accept", ok.message
    assert ok.message_authenticator == "valid"
    if method in ("mschapv2", "eap-mschapv2"):
        assert ok.server_proof is True
    if not method.startswith("eap"):
        assert "mm-admins" in ok.classes
    ko = await client.authenticate(srv, opts, "jdupont", "faux", method)
    assert ko.outcome == "reject"
