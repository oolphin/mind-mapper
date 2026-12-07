"""Durcissement : force brute, TOTP, sessions, limites, origine, en-têtes, injections."""

from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models import AuditLog, LoginAttempt, User, UserSession
from app.security import totp_step

from .conftest import PASSWORD, login


def client(ip: str = "203.0.113.10") -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, client=(ip, 4000)), base_url="http://test")


async def db_session():
    gen = app.dependency_overrides[get_db]()
    return gen, await gen.__anext__()


async def attempt(c: AsyncClient, email: str, password: str = "mauvais-mot-de-passe", **extra):  # noqa: S107
    return await c.post("/api/auth/login", json={"email": email, "password": password, **extra})


# --- Force brute ---------------------------------------------------------------------------


async def test_meme_reponse_compte_existant_ou_non(ctx):
    """Le verrouillage s'applique aussi aux adresses inconnues : il ne révèle rien."""
    async with client() as c:
        for email in ("tech@exemple.fr", "personne@exemple.fr"):
            for _ in range(5):
                assert (await attempt(c, email)).status_code == 401
            r = await attempt(c, email, PASSWORD)
            assert r.status_code == 429
            assert r.json()["detail"].startswith("Trop de tentatives")
            assert int(r.headers["retry-after"]) > 0


async def test_verrouillage_progressif(ctx):
    gen, db = await db_session()
    long_ago = datetime.now(UTC) - timedelta(hours=2)
    # Une première série de 5 échecs, il y a 2 heures : le blocage de 15 minutes est passé.
    db.add_all(
        [LoginAttempt(email="tech@exemple.fr", ip="198.51.100.1", result="failed", at=long_ago) for _ in range(5)]
    )
    await db.commit()
    async with client() as c:
        assert (await attempt(c, "tech@exemple.fr", PASSWORD)).status_code == 200
        # La connexion réussie a remis le compteur à zéro
        for _ in range(5):
            await attempt(c, "tech@exemple.fr")
        r = await attempt(c, "tech@exemple.fr", PASSWORD)
        assert r.status_code == 429 and 14 * 60 < int(r.headers["retry-after"]) <= 15 * 60

    # Sans succès entre-temps, chaque nouvel échec rebloque, et la durée double à chaque
    # nouvelle série de 5 : 9 anciens échecs + 1 nouveau = 30 minutes.
    db.add_all(
        [LoginAttempt(email="chef@exemple.fr", ip="198.51.100.1", result="failed", at=long_ago) for _ in range(9)]
    )
    await db.commit()
    async with client("203.0.113.11") as c:
        assert (await attempt(c, "chef@exemple.fr")).status_code == 401
        r = await attempt(c, "chef@exemple.fr", PASSWORD)
        assert r.status_code == 429 and 29 * 60 < int(r.headers["retry-after"]) <= 30 * 60
    user = (await db.execute(select(User).where(User.email == "chef@exemple.fr"))).scalar_one()
    await db.refresh(user)
    assert user.locked_until is not None
    await gen.aclose()


async def test_pulverisation_bloque_l_adresse_ip(ctx):
    """Un mot de passe essayé sur beaucoup de comptes : c'est l'adresse IP qui est bloquée."""
    async with client("203.0.113.66") as c:
        for i in range(20):
            assert (await attempt(c, f"compte{i}@exemple.fr")).status_code == 401
        assert (await attempt(c, "chef@exemple.fr", PASSWORD)).status_code == 429
    async with client("203.0.113.67") as c:  # une autre adresse n'est pas touchée
        assert (await attempt(c, "chef@exemple.fr", PASSWORD)).status_code == 200

    # L'administrateur voit le blocage et le lève
    admin, csrf = await login("admin")
    sec = (await admin.get("/api/admin/security")).json()
    assert "203.0.113.66" in [b["value"] for b in sec["blocked_ips"]]
    assert any(e["action"] == "ip_blocked" for e in sec["events"])
    r = await admin.post(
        "/api/admin/security/unblock", json={"kind": "ip", "value": "203.0.113.66"}, headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 204
    async with client("203.0.113.66") as c:
        assert (await attempt(c, "chef@exemple.fr", PASSWORD)).status_code == 200


async def test_deblocage_d_un_identifiant(ctx):
    async with client() as c:
        for _ in range(5):
            await attempt(c, "tech@exemple.fr")
        assert (await attempt(c, "tech@exemple.fr", PASSWORD)).status_code == 429
    admin, csrf = await login("admin")
    sec = (await admin.get("/api/admin/security")).json()
    assert [b["value"] for b in sec["blocked_emails"]] == ["tech@exemple.fr"]
    r = await admin.post(
        "/api/admin/security/unblock",
        json={"kind": "email", "value": "tech@exemple.fr"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 204
    async with client() as c:
        assert (await attempt(c, "tech@exemple.fr", PASSWORD)).status_code == 200


async def test_politique_et_securite_reservees_admin(ctx):
    chef, _ = await login("chef")
    assert (await chef.get("/api/admin/security")).status_code == 403
    admin, _ = await login("admin")
    sec = (await admin.get("/api/admin/security")).json()
    assert sec["policy"]["login_max_failures"] == 5
    assert "admin@exemple.fr" in sec["admins_without_mfa"]


async def test_ressaisie_fausse_ferme_les_sessions(ctx):
    c, csrf = await login("tech")
    for _ in range(5):
        r = await c.post(
            "/api/auth/password",
            json={"current_password": "faux", "new_password": "Un-autre-mot-2026"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 400
    assert (await c.get("/api/auth/me")).status_code == 401


# --- TOTP ----------------------------------------------------------------------------------


async def test_activation_totp_et_rejeu(ctx):
    c, csrf = await login("chef")
    h = {"X-CSRF-Token": csrf}
    assert (await c.post("/api/auth/mfa/setup", json={"password": "faux"}, headers=h)).status_code == 400
    r = await c.post("/api/auth/mfa/setup", json={"password": PASSWORD}, headers=h)
    assert r.status_code == 200
    setup = r.json()
    assert setup["uri"].startswith("otpauth://totp/") and setup["qr_svg"].startswith("<svg")
    totp = pyotp.TOTP(setup["secret"])

    assert (await c.post("/api/auth/mfa/enable", json={"otp": "000000"}, headers=h)).status_code in (400, 422)
    code = totp.now()
    r = await c.post("/api/auth/mfa/enable", json={"otp": code}, headers=h)
    assert r.status_code == 200 and r.json()["mfa_enabled"] is True

    async with client("203.0.113.20") as anon:
        # Sans code ou avec le code déjà utilisé pour l'activation (rejeu) : refusé
        assert (await attempt(anon, "chef@exemple.fr", PASSWORD)).status_code == 401
        assert (await attempt(anon, "chef@exemple.fr", PASSWORD, otp=code)).status_code == 401

    # Le code suivant fonctionne une fois, pas deux
    gen, db = await db_session()
    user = (await db.execute(select(User).where(User.email == "chef@exemple.fr"))).scalar_one()
    nxt = totp.at(datetime.now(UTC) + timedelta(seconds=30))
    assert totp_step(setup["secret"], nxt, user.mfa_last_step) is not None
    async with client("203.0.113.21") as anon:
        assert (await attempt(anon, "chef@exemple.fr", PASSWORD, otp=nxt)).status_code == 200
        assert (await attempt(anon, "chef@exemple.fr", PASSWORD, otp=nxt)).status_code == 401
    await gen.aclose()

    # L'administrateur peut retirer le TOTP d'un compte (téléphone perdu)
    admin, acsrf = await login("admin")
    r = await admin.post(f"/api/admin/users/{user.id}/reset-mfa", headers={"X-CSRF-Token": acsrf})
    assert r.status_code == 200 and r.json()["mfa_enabled"] is False
    assert (await c.get("/api/auth/me")).status_code == 401  # sessions fermées


def test_totp_step_fenetre():
    secret = pyotp.random_base32()
    totp = pyotp.TOTP(secret)
    now = 1_800_000_000
    assert totp_step(secret, totp.at(now), None, at=now) == now // 30
    assert totp_step(secret, totp.at(now - 30), None, at=now) == now // 30 - 1
    assert totp_step(secret, totp.at(now - 90), None, at=now) is None
    assert totp_step(secret, totp.at(now), now // 30, at=now) is None
    assert totp_step(secret, "12345a", None, at=now) is None


# --- Sessions ------------------------------------------------------------------------------


async def test_session_fermee_apres_inactivite(ctx):
    c, _ = await login("lecteur")
    assert (await c.get("/api/auth/me")).status_code == 200
    gen, db = await db_session()
    old = datetime.now(UTC) - timedelta(minutes=get_settings().session_idle_minutes + 1)
    await db.execute(update(UserSession).values(last_seen_at=old))
    await db.commit()
    r = await c.get("/api/auth/me")
    assert r.status_code == 401 and "inactivité" in r.json()["detail"]
    assert (await db.execute(select(UserSession))).first() is None
    await gen.aclose()


async def test_nombre_de_sessions_limite(ctx):
    clients = [await login("tech") for _ in range(get_settings().max_sessions_per_user + 2)]
    gen, db = await db_session()
    count = len((await db.execute(select(UserSession))).all())
    assert count == get_settings().max_sessions_per_user
    assert (await clients[0][0].get("/api/auth/me")).status_code == 401
    assert (await clients[-1][0].get("/api/auth/me")).status_code == 200
    await gen.aclose()


def test_cookie_host_en_https(monkeypatch):
    from app.deps import session_cookie_name

    cfg = get_settings()
    monkeypatch.setattr(cfg, "cookie_secure", True)
    assert session_cookie_name() == "__Host-mm_session"
    monkeypatch.setattr(cfg, "cookie_secure", False)
    assert session_cookie_name() == "mm_session"


# --- Limites, origine, en-têtes ------------------------------------------------------------


async def test_requete_trop_volumineuse(ctx):
    c, csrf = await login("chef")
    pid = ctx["project"]
    big = {"kind": "phase", "title": "x", "description": "a" * (get_settings().max_body_bytes + 10)}
    r = await c.post(f"/api/projects/{pid}/nodes", json=big, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 413


async def test_limite_de_debit(ctx, monkeypatch):
    monkeypatch.setattr(get_settings(), "api_rate_per_minute", 5)
    async with client("203.0.113.99") as c:
        codes = [(await c.get("/api/settings/public")).status_code for _ in range(7)]
    assert codes[:5] == [codes[0]] * 5 and codes[5:] == [429, 429]
    async with client("203.0.113.98") as c:  # chaque adresse a son propre compteur
        assert (await c.get("/api/settings/public")).status_code != 429


async def test_origine_etrangere_refusee(ctx):
    c, csrf = await login("chef")
    pid = ctx["project"]
    h = {"X-CSRF-Token": csrf, "Origin": "https://attaquant.example"}
    r = await c.post(f"/api/projects/{pid}/nodes", json={"kind": "phase", "title": "x"}, headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "Origine refusée"
    h["Origin"] = "http://test"
    r = await c.post(f"/api/projects/{pid}/nodes", json={"kind": "phase", "title": "x"}, headers=h)
    assert r.status_code == 201


async def test_en_tetes_de_securite(ctx):
    async with client() as c:
        r = await c.get("/api/health")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "default-src 'none'" in h["content-security-policy"]
    assert h["cross-origin-opener-policy"] == "same-origin"
    assert "camera=()" in h["permissions-policy"]
    assert h["cache-control"] == "no-store"


# --- Injections et entrées hostiles -------------------------------------------------------


@pytest.mark.parametrize(
    "email",
    ["' OR '1'='1' --@exemple.fr", "admin@exemple.fr' --", "admin@exemple.fr; DROP TABLE user_account", "a" * 400],
)
async def test_injection_sql_dans_la_connexion(ctx, email):
    async with client() as c:
        r = await attempt(c, email, "' OR 1=1 --")
    assert r.status_code in (401, 422)
    admin, _ = await login("admin")  # la table est toujours là
    assert (await admin.get("/api/admin/users")).status_code == 200


async def test_texte_hostile_stocke_tel_quel(ctx):
    """Les champs libres sont rendus en JSON, jamais interprétés : l'interface les affiche
    comme du texte (React échappe tout)."""
    c, csrf = await login("chef")
    pid = ctx["project"]
    payload = "<img src=x onerror=alert(1)>{{7*7}}$(id)`id`; rm -rf /"
    r = await c.post(
        f"/api/projects/{pid}/nodes", json={"kind": "phase", "title": payload}, headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 201 and r.json()["title"] == payload
    assert r.headers["content-type"].startswith("application/json")


async def test_parcours_de_chemin_refuse(ctx):
    admin, _ = await login("admin")
    for part in ("..%2F..%2Fetc%2Fpasswd", "../privkey", "privkey", "export.pass"):
        r = await admin.get(f"/api/admin/tls/export/{part}")
        assert r.status_code in (404, 422), part


async def test_evenements_au_journal(ctx):
    async with client() as c:
        for _ in range(5):
            await attempt(c, "tech@exemple.fr")
    gen, db = await db_session()
    actions = (await db.execute(select(AuditLog.action))).scalars().all()
    assert actions.count("login_failed") == 5 and "login_locked" in actions
    await gen.aclose()
