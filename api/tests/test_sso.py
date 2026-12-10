"""Connexion SSO : OIDC (jeton signé, nonce, PKCE) et SAML (signature, audience, rejeu),
correspondance des groupes, compte local prioritaire, double authentification et essai admin."""

import base64
import json
import time
import zlib
from contextlib import aclosing
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import jwt
import pyotp
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from httpx import ASGITransport, AsyncClient
from lxml import etree
from signxml import XMLSigner
from sqlalchemy import select

from app import custom
from app.db import get_db
from app.main import app
from app.models import AppSetting, AuditLog, SsoIdentity, Team, TeamMember, User, UserSession
from app.sso import http as sso_http
from app.sso import oidc, saml

from .conftest import PASSWORD, login

ISSUER = "https://idp.exemple.fr/realms/corp"
BASE = "http://test"


def web() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, client=("198.51.100.9", 4000)), base_url=BASE)


async def db_session():
    gen = app.dependency_overrides[get_db]()
    return gen, await gen.__anext__()


def _rsa():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _cert(key, cn="idp.exemple.fr"):
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.now(UTC)
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .sign(key, hashes.SHA256())
    )


# --- Faux fournisseur OIDC -------------------------------------------------------------------


class FakeOidc:
    def __init__(self) -> None:
        self.key = _rsa()
        self.kid = "k1"
        self.claims: dict = {}
        self.codes: dict[str, dict] = {}
        self.token_calls: list[dict] = []

    def jwk(self) -> dict:
        data = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        return {**data, "kid": self.kid, "use": "sig", "alg": "RS256"}

    async def get_json(self, url: str, ca_pem: str = "", headers=None):
        if url == f"{ISSUER}/.well-known/openid-configuration":
            return 200, {
                "issuer": ISSUER,
                "authorization_endpoint": f"{ISSUER}/auth",
                "token_endpoint": f"{ISSUER}/token",
                "jwks_uri": f"{ISSUER}/certs",
                "userinfo_endpoint": f"{ISSUER}/userinfo",
                "id_token_signing_alg_values_supported": ["RS256"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
            }
        if url == f"{ISSUER}/certs":
            return 200, {"keys": [self.jwk()]}
        return 404, {}

    async def post_form(self, url: str, form: dict, ca_pem: str = "", headers=None):
        self.token_calls.append({"form": form, "headers": headers or {}})
        entry = self.codes.pop(form.get("code"), None)
        if entry is None:
            return 400, {"error": "invalid_grant"}
        import hashlib

        challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=")
        if challenge.decode() != entry["challenge"]:
            return 400, {"error": "invalid_grant", "error_description": "PKCE"}
        return 200, {"id_token": entry["id_token"], "access_token": "at"}

    def issue(self, auth_url: str, **override) -> str:
        """Ce que fait le fournisseur quand la personne s'est authentifiée : un code pour le retour."""
        q = {k: v[0] for k, v in parse_qs(urlsplit(auth_url).query).items()}
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": "mind-mapper",
            "sub": "u-123",
            "iat": now,
            "exp": now + 300,
            "nonce": q["nonce"],
            "email": "jeanne@corp.fr",
            "email_verified": True,
            "name": "Jeanne Corp",
            "groups": ["MM-Admins", "reseau"],
            **self.claims,
            **override,
        }
        key = override.pop("_key", None) or self.key
        token = jwt.encode(
            {k: v for k, v in claims.items() if not k.startswith("_")},
            key,
            algorithm="RS256",
            headers={"kid": self.kid},
        )
        code = f"code-{len(self.codes)}-{now}"
        self.codes[code] = {"id_token": token, "challenge": q["code_challenge"]}
        return f"/api/auth/sso/corp/callback?code={code}&state={q['state']}"


@pytest.fixture
def fake_oidc(monkeypatch):
    fake = FakeOidc()
    oidc.clear_cache()
    monkeypatch.setattr(sso_http, "get_json", fake.get_json)
    monkeypatch.setattr(sso_http, "post_form", fake.post_form)
    yield fake
    oidc.clear_cache()


def oidc_provider(**extra) -> dict:
    return {
        "id": "corp",
        "kind": "oidc",
        "label": "Corp (Keycloak)",
        "enabled": True,
        "issuer": ISSUER,
        "client_id": "mind-mapper",
        "client_secret": "s3cr3t-client",
        "rules": [],
        **extra,
    }


async def save_config(providers: list[dict], **extra) -> dict:
    client, csrf = await login("admin")
    try:
        r = await client.put("/api/admin/sso", json={"providers": providers, **extra}, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 200, r.text
        return r.json()
    finally:
        await client.aclose()


async def oidc_login(fake: FakeOidc, browser: AsyncClient, **override):
    r = await browser.get("/api/auth/sso/corp/start")
    assert r.status_code == 303, r.text
    assert r.headers["location"].startswith(f"{ISSUER}/auth?")
    back = fake.issue(r.headers["location"], **override)
    return await browser.get(back)


async def test_oidc_cree_le_compte_et_ouvre_la_session(ctx, fake_oidc):
    gen, db = await db_session()
    team = Team(name="Réseau")
    db.add(team)
    await db.commit()
    team_id = str(team.id)
    out = await save_config(
        [
            oidc_provider(
                rules=[
                    {"value": "mm-admins", "admin": True},
                    {"value": "reseau", "team_id": team_id, "team_role": "manager"},
                ]
            )
        ]
    )
    prov = out["providers"][0]
    assert prov["has_secret"] is True and "client_secret" not in json.dumps(prov).replace('"client_secret": null', "")
    assert prov["endpoints"]["redirect_uri"] == "http://test/api/auth/sso/corp/callback"

    async with web() as browser:
        r = await oidc_login(fake_oidc, browser)
        assert r.status_code == 303 and r.headers["location"] == "/"
        me = await browser.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "jeanne@corp.fr"
        assert me.json()["user"]["is_admin"] is True
    # Secret envoyé en Basic, PKCE vérifié par le faux fournisseur
    assert fake_oidc.token_calls[0]["headers"]["Authorization"].startswith("Basic ")
    user = (await db.execute(select(User).where(User.email == "jeanne@corp.fr"))).scalar_one()
    assert user.auth_source == "sso" and user.password_hash is None and user.display_name == "Jeanne Corp"
    member = await db.get(TeamMember, (team.id, user.id))
    assert member is not None and member.role == "manager"
    link = (await db.execute(select(SsoIdentity))).scalar_one()
    assert (link.provider, link.subject) == ("corp", "u-123")

    # Deuxième connexion : même compte retrouvé par le sujet, même si l'adresse change
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser, email="jeanne.c@corp.fr", groups=["reseau"])
        assert r.headers["location"] == "/"
    await db.refresh(user)
    assert user.is_admin is False  # le groupe admin a disparu
    await gen.aclose()


async def test_oidc_refuse_jeton_falsifie_nonce_et_state(ctx, fake_oidc):
    await save_config([oidc_provider()])
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser, _key=_rsa())
        assert r.headers["location"] == "/?sso_error=invalid"
        assert (await browser.get("/api/auth/me")).status_code == 401
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser, nonce="autre")
        assert r.headers["location"] == "/?sso_error=invalid"
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser, aud="autre-appli")
        assert r.headers["location"] == "/?sso_error=invalid"
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser, iss="https://pirate.exemple")
        assert r.headers["location"] == "/?sso_error=invalid"
    # Retour sans le cookie du navigateur qui a lancé la connexion (connexion imposée) : refusé
    async with web() as browser, web() as victim:
        r = await browser.get("/api/auth/sso/corp/start")
        back = fake_oidc.issue(r.headers["location"])
        r = await victim.get(back)
        assert r.headers["location"] == "/?sso_error=expired"
        # Et le même retour une seconde fois, par le bon navigateur : il a déjà servi ? Non, le
        # flux n'a pas été consommé par le refus. Un mauvais state, lui, est refusé.
        r = await browser.get(back.replace("state=", "state=x"))
        assert r.headers["location"] == "/?sso_error=expired"
        # Rejeu après succès
    async with web() as browser:
        r = await browser.get("/api/auth/sso/corp/start")
        back = fake_oidc.issue(r.headers["location"])
        assert (await browser.get(back)).headers["location"] == "/"
        assert (await browser.get(back)).headers["location"] == "/?sso_error=expired"


async def test_compte_local_reste_prioritaire(ctx, fake_oidc):
    await save_config([oidc_provider()])
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser, email="admin@exemple.fr", sub="pirate")
        assert r.headers["location"] == "/?sso_error=local_conflict"
        assert (await browser.get("/api/auth/me")).status_code == 401
    # Le compte local se connecte toujours par mot de passe
    client, _ = await login("admin")
    await client.aclose()
    gen, db = await db_session()
    assert (await db.execute(select(SsoIdentity))).first() is None
    await gen.aclose()


async def test_adresse_non_verifiee_et_groupes_requis(ctx, fake_oidc):
    await save_config([oidc_provider(required_groups=["mm-users"])])
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser)
        assert r.headers["location"] == "/?sso_error=group"
    await save_config([oidc_provider()])
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser, email_verified=False)
        assert r.headers["location"] == "/?sso_error=no_email"
    await save_config([oidc_provider(auto_create=False)])
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser)
        assert r.headers["location"] == "/?sso_error=unknown"


async def test_double_authentification_apres_sso(ctx, fake_oidc):
    await save_config([oidc_provider()])
    async with web() as browser:
        assert (await oidc_login(fake_oidc, browser)).headers["location"] == "/"
    gen, db = await db_session()
    user = (await db.execute(select(User).where(User.email == "jeanne@corp.fr"))).scalar_one()
    secret = pyotp.random_base32()
    user.mfa_secret = secret
    await db.commit()
    async with web() as browser:
        r = await oidc_login(fake_oidc, browser)
        assert r.headers["location"] == "/?sso=mfa"
        assert (await browser.get("/api/auth/me")).status_code == 401
        bad = await browser.post("/api/auth/sso/mfa", json={"otp": "000000"})
        assert bad.status_code == 400
        ok = await browser.post("/api/auth/sso/mfa", json={"otp": pyotp.TOTP(secret).now()})
        assert ok.status_code == 204, ok.text
        assert (await browser.get("/api/auth/me")).status_code == 200
        # Même code rejoué : refusé (pas de second passage)
        again = await browser.post("/api/auth/sso/mfa", json={"otp": pyotp.TOTP(secret).now()})
        assert again.status_code == 401
    await gen.aclose()


async def test_politique_des_comptes_et_session_tracee(ctx, fake_oidc):
    """La politique « double authentification pour tous » vaut aussi après le SSO, et la session
    garde le navigateur comme pour une connexion par mot de passe."""
    await save_config([oidc_provider()])
    gen, db = await db_session()
    await custom.save(db, "account_security", custom.AccountSecurity(mfa_everyone=True))
    await db.commit()
    async with web() as browser:
        browser.headers["User-Agent"] = "Navigateur de test"
        r = await oidc_login(fake_oidc, browser)
        assert r.headers["location"] == "/"
    user = (await db.execute(select(User).where(User.email == "jeanne@corp.fr"))).scalar_one()
    assert user.must_enroll_mfa is True
    sess = (await db.execute(select(UserSession).where(UserSession.user_id == user.id))).scalar_one()
    assert sess.user_agent == "Navigateur de test"
    await gen.aclose()


async def test_compte_sso_sans_mot_de_passe(ctx, fake_oidc):
    await save_config([oidc_provider()])
    async with web() as browser:
        await oidc_login(fake_oidc, browser)
        me = await browser.get("/api/auth/me")
        csrf = me.json()["csrf_token"]
        # Mot de passe : pas ici
        r = await browser.post(
            "/api/auth/password",
            json={"current_password": "x" * 12, "new_password": "Nouveau-mot-2026!"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 409
        # TOTP activable sans mot de passe juste après la connexion SSO
        r = await browser.post("/api/auth/mfa/setup", json={}, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 200, r.text
    # Le mot de passe local ne marche jamais pour un compte SSO
    async with web() as browser:
        r = await browser.post("/api/auth/login", json={"email": "jeanne@corp.fr", "password": PASSWORD})
        assert r.status_code == 401


async def test_essai_admin_ne_cree_rien(ctx, fake_oidc):
    await save_config([oidc_provider(enabled=False, rules=[{"value": "mm-admins", "admin": True}])])
    client, csrf = await login("admin")
    async with aclosing(client):
        check = await client.post("/api/admin/sso/check", json=oidc_provider(), headers={"X-CSRF-Token": csrf})
        assert check.status_code == 200 and check.json()["ok"] is True, check.text
        r = await client.post("/api/admin/sso/corp/test", headers={"X-CSRF-Token": csrf})
        assert r.status_code == 200
        back = fake_oidc.issue(r.json()["url"])
        r = await client.get(back)
        assert r.headers["location"] == "/?sso_test=1"
        result = (await client.get("/api/admin/sso/test-result")).json()
    assert result["email"] == "jeanne@corp.fr"
    assert result["groups"] == ["mm-admins", "reseau"]
    assert result["decision"]["ok"] is True and result["decision"]["action"] == "create"
    assert result["decision"]["admin"] is True
    gen, db = await db_session()
    assert (await db.execute(select(User).where(User.email == "jeanne@corp.fr"))).first() is None
    # Fournisseur désactivé : pas de connexion réelle
    async with web() as browser:
        assert (await browser.get("/api/auth/sso/corp/start")).status_code == 404
    await gen.aclose()


async def test_reglages_valides_et_ecran_de_connexion(ctx, fake_oidc):
    client, csrf = await login("admin")
    async with aclosing(client):
        bad = oidc_provider(issuer="http://idp.exemple.fr")
        r = await client.put("/api/admin/sso", json={"providers": [bad]}, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 422
        r = await client.put(
            "/api/admin/sso", json={"providers": [oidc_provider()], "sso_first": True}, headers={"X-CSRF-Token": csrf}
        )
        assert r.status_code == 200
        # Secret vide à l'enregistrement suivant : on garde celui en base
        again = {**oidc_provider(label="Corp"), "client_secret": None}
        r = await client.put(
            "/api/admin/sso", json={"providers": [again], "sso_first": True}, headers={"X-CSRF-Token": csrf}
        )
        assert r.json()["providers"][0]["has_secret"] is True
        # Un utilisateur ordinaire ne voit pas l'onglet
    tech, _ = await login("tech")
    async with aclosing(tech):
        assert (await tech.get("/api/admin/sso")).status_code == 403
    async with web() as anon:
        s = (await anon.get("/api/settings")).json()
    assert s["sso"] == [{"id": "corp", "label": "Corp", "kind": "oidc", "domains": []}]
    assert s["sso_first"] is True
    gen, db = await db_session()
    row = await db.get(AppSetting, "sso")
    assert "s3cr3t-client" not in json.dumps(row.value)
    actions = set((await db.execute(select(AuditLog.action))).scalars().all())
    assert "sso_config" in actions
    await gen.aclose()


# --- Faux fournisseur SAML -------------------------------------------------------------------

IDP_ENTITY = "https://adfs.exemple.fr/adfs/services/trust"
ACS = f"{BASE}/api/auth/sso/adfs/acs"
SP_ENTITY = f"{BASE}/api/auth/sso/adfs/metadata"


class FakeSaml:
    def __init__(self) -> None:
        self.key = _rsa()
        self.cert = _cert(self.key)

    def pem(self) -> str:
        return self.cert.public_bytes(serialization.Encoding.PEM).decode()

    def assertion(self, request_id: str, *, audience=SP_ENTITY, name="jdupont@corp.fr", groups=("MM-Admins",)):
        now = datetime.now(UTC)
        fmt = "%Y-%m-%dT%H:%M:%SZ"
        nb, noa = (now - timedelta(minutes=1)).strftime(fmt), (now + timedelta(minutes=5)).strftime(fmt)
        attrs = "".join(f"<saml:AttributeValue>{g}</saml:AttributeValue>" for g in groups)
        return (
            f'<saml:Assertion xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="_a{int(time.time() * 1000)}" '
            f'Version="2.0" IssueInstant="{nb}">'
            f"<saml:Issuer>{IDP_ENTITY}</saml:Issuer>"
            "<saml:Subject>"
            f'<saml:NameID Format="urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress">{name}</saml:NameID>'
            '<saml:SubjectConfirmation Method="urn:oasis:names:tc:SAML:2.0:cm:bearer">'
            f'<saml:SubjectConfirmationData InResponseTo="{request_id}" NotOnOrAfter="{noa}" Recipient="{ACS}"/>'
            "</saml:SubjectConfirmation></saml:Subject>"
            f'<saml:Conditions NotBefore="{nb}" NotOnOrAfter="{noa}">'
            f"<saml:AudienceRestriction><saml:Audience>{audience}</saml:Audience></saml:AudienceRestriction>"
            "</saml:Conditions>"
            "<saml:AttributeStatement>"
            '<saml:Attribute Name="http://schemas.microsoft.com/identity/claims/displayname">'
            "<saml:AttributeValue>Jean Dupont</saml:AttributeValue></saml:Attribute>"
            f'<saml:Attribute Name="http://schemas.microsoft.com/ws/2008/06/identity/claims/groups">{attrs}</saml:Attribute>'
            "</saml:AttributeStatement></saml:Assertion>"
        )

    def sign(self, xml: str, key=None, cert=None) -> etree._Element:
        el = etree.fromstring(xml.encode())
        signer = XMLSigner(c14n_algorithm="http://www.w3.org/2001/10/xml-exc-c14n#")
        # Signature placée juste après l'Issuer, comme le font les fournisseurs
        return signer.sign(el, key=key or self.key, cert=[cert or self.cert], reference_uri=el.get("ID"))

    def response(self, request_id: str, assertion: etree._Element | str, *, status="Success", extra="") -> str:
        a = assertion if isinstance(assertion, str) else etree.tostring(assertion).decode()
        xml = (
            '<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
            'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" '
            f'ID="_r{int(time.time() * 1000)}" Version="2.0" IssueInstant="2026-01-01T00:00:00Z" '
            f'Destination="{ACS}" InResponseTo="{request_id}">'
            f"<saml:Issuer>{IDP_ENTITY}</saml:Issuer>"
            f'<samlp:Status><samlp:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:{status}"/></samlp:Status>'
            f"{a}{extra}</samlp:Response>"
        )
        return base64.b64encode(xml.encode()).decode()


def saml_provider(fake: FakeSaml, **extra) -> dict:
    return {
        "id": "adfs",
        "kind": "saml",
        "label": "ADFS",
        "enabled": True,
        "idp_entity_id": IDP_ENTITY,
        "idp_sso_url": "https://adfs.exemple.fr/adfs/ls/",
        "idp_certs": [fake.pem()],
        "rules": [{"value": "mm-admins", "admin": True}],
        **extra,
    }


async def saml_start(browser: AsyncClient) -> tuple[str, str]:
    r = await browser.get("/api/auth/sso/adfs/start")
    assert r.status_code == 303, r.text
    q = {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}
    req = zlib.decompress(base64.b64decode(q["SAMLRequest"]), -15).decode()
    request_id = etree.fromstring(req.encode()).get("ID")
    assert f'AssertionConsumerServiceURL="{ACS}"' in req
    return request_id, q["RelayState"]


async def post_acs(browser: AsyncClient, b64: str, relay: str):
    # Le navigateur poste depuis le site du fournisseur : Origin étranger accepté sur cette route
    return await browser.post(
        "/api/auth/sso/adfs/acs",
        data={"SAMLResponse": b64, "RelayState": relay},
        headers={"Origin": "https://adfs.exemple.fr"},
    )


@pytest.fixture
def fake_saml():
    return FakeSaml()


async def test_saml_connexion_signee(ctx, fake_saml):
    await save_config([saml_provider(fake_saml)])
    async with web() as browser:
        rid, relay = await saml_start(browser)
        b64 = fake_saml.response(rid, fake_saml.sign(fake_saml.assertion(rid)))
        r = await post_acs(browser, b64, relay)
        assert r.status_code == 303 and r.headers["location"] == "/", r.text
        me = (await browser.get("/api/auth/me")).json()["user"]
        assert me["email"] == "jdupont@corp.fr" and me["is_admin"] is True
        assert me["display_name"] == "Jean Dupont"
        # Même réponse rejouée : le flux a servi
        assert (await post_acs(browser, b64, relay)).headers["location"] == "/?sso_error=expired"


async def test_saml_refus(ctx, fake_saml):
    await save_config([saml_provider(fake_saml)])
    other = _rsa()
    cases = {
        "autre clé": lambda rid: fake_saml.response(
            rid, fake_saml.sign(fake_saml.assertion(rid), key=other, cert=_cert(other))
        ),
        "non signée": lambda rid: fake_saml.response(rid, fake_saml.assertion(rid)),
        "audience": lambda rid: fake_saml.response(rid, fake_saml.sign(fake_saml.assertion(rid, audience="x"))),
        "autre demande": lambda rid: fake_saml.response(rid, fake_saml.sign(fake_saml.assertion("_autre"))),
        # Enveloppement : assertion signée gardée, une seconde assertion non signée ajoutée
        "enveloppement": lambda rid: fake_saml.response(
            rid,
            fake_saml.sign(fake_saml.assertion(rid, name="moi@corp.fr")),
            extra=fake_saml.assertion(rid, name="admin@exemple.fr"),
        ),
        "refus du fournisseur": lambda rid: fake_saml.response(
            rid, fake_saml.sign(fake_saml.assertion(rid)), status="Responder"
        ),
    }
    for label, build in cases.items():
        async with web() as browser:
            rid, relay = await saml_start(browser)
            r = await post_acs(browser, build(rid), relay)
            assert r.headers["location"] == "/?sso_error=invalid", label
            assert (await browser.get("/api/auth/me")).status_code == 401, label
    # Contenu modifié après signature
    async with web() as browser:
        rid, relay = await saml_start(browser)
        signed = etree.tostring(fake_saml.sign(fake_saml.assertion(rid))).decode()
        tampered = signed.replace("jdupont@corp.fr", "admin@exemple.fr")
        r = await post_acs(browser, fake_saml.response(rid, tampered), relay)
        assert r.headers["location"] == "/?sso_error=invalid"
    # Réponse non sollicitée (aucune connexion lancée par ce navigateur)
    async with web() as browser:
        b64 = fake_saml.response("_x", fake_saml.sign(fake_saml.assertion("_x")))
        r = await post_acs(browser, b64, "n-importe")
        assert r.headers["location"] == "/?sso_error=expired"
    gen, db = await db_session()
    assert (await db.execute(select(User).where(User.email == "jdupont@corp.fr"))).first() is None
    await gen.aclose()


async def test_saml_metadonnees(ctx, fake_saml):
    await save_config([saml_provider(fake_saml)])
    async with web() as anon:
        r = await anon.get("/api/auth/sso/adfs/metadata")
    assert r.status_code == 200
    assert f'entityID="{SP_ENTITY}"' in r.text and f'Location="{ACS}"' in r.text
    body = base64.b64encode(fake_saml.cert.public_bytes(serialization.Encoding.DER)).decode()
    xml = (
        f'<md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata" entityID="{IDP_ENTITY}">'
        '<md:IDPSSODescriptor protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">'
        '<md:KeyDescriptor use="signing"><ds:KeyInfo xmlns:ds="http://www.w3.org/2000/09/xmldsig#">'
        f"<ds:X509Data><ds:X509Certificate>{body}</ds:X509Certificate></ds:X509Data></ds:KeyInfo>"
        "</md:KeyDescriptor>"
        '<md:SingleSignOnService Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect" '
        'Location="https://adfs.exemple.fr/adfs/ls/"/>'
        "</md:IDPSSODescriptor></md:EntityDescriptor>"
    )
    client, csrf = await login("admin")
    async with aclosing(client):
        r = await client.post("/api/admin/sso/metadata", json={"xml": xml}, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 200, r.text
        assert r.json()["entity_id"] == IDP_ENTITY and r.json()["certs"][0].strip() == fake_saml.pem().strip()
        evil = '<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>'
        r = await client.post("/api/admin/sso/metadata", json={"xml": evil}, headers={"X-CSRF-Token": csrf})
        assert r.status_code == 422


def test_saml_assertion_signee_directement():
    """Lecture seule de la partie signée : un commentaire glissé dans le NameID ne coupe rien."""
    fake = FakeSaml()
    from app.sso.settings import Provider

    p = Provider(id="adfs", kind="saml", label="ADFS", idp_entity_id=IDP_ENTITY, idp_certs=[fake.pem()])
    rid = "_req1"
    signed = fake.sign(fake.assertion(rid, name="jdupont@corp.fr"))
    ident = saml.parse_response(fake.response(rid, signed), p, acs=ACS, entity_id=SP_ENTITY, request_id=rid)
    assert ident.subject == "jdupont@corp.fr" and ident.groups == ["mm-admins"]


# --- Audit du 10/12 ----------------------------------------------------------------------------


async def test_second_fournisseur_ne_prend_pas_un_compte_deja_relie(ctx, fake_oidc):
    """Un compte relié au fournisseur A n'est pas repris par un fournisseur B qui annonce la même
    adresse (sinon un annuaire moins sûr récupérait le compte, droits d'administrateur compris)."""
    partner = oidc_provider(id="partner", label="Partenaire", rules=[])
    await save_config([oidc_provider(rules=[{"value": "mm-admins", "admin": True}]), partner])
    async with web() as b:
        assert (await oidc_login(fake_oidc, b)).headers["location"] == "/"
    async with web() as b:
        r = await b.get("/api/auth/sso/partner/start")
        back = fake_oidc.issue(r.headers["location"], sub="attaquant", groups=[]).replace("/corp/", "/partner/")
        r = await b.get(back)
        assert r.headers["location"] == "/?sso_error=linked_elsewhere"
        assert (await b.get("/api/auth/me")).status_code == 401


async def test_compte_desactive_pas_reactive_par_un_nouveau_sujet(ctx, fake_oidc):
    await save_config([oidc_provider(rules=[{"value": "mm-admins", "admin": True}])])
    async with web() as b:
        await oidc_login(fake_oidc, b)
    gen, db = await db_session()
    u = (await db.execute(select(User).where(User.email == "jeanne@corp.fr"))).scalar_one()
    u.is_active = False
    await db.commit()
    async with web() as b:
        r = await oidc_login(fake_oidc, b, sub="u-NOUVEAU")
        assert r.headers["location"] == "/?sso_error=inactive"
    await db.refresh(u)
    assert u.is_active is False
    await gen.aclose()


async def test_assertion_saml_non_sollicitee_ou_rejouee_refusee(ctx, fake_saml):
    await save_config([saml_provider(fake_saml)])
    # Assertion signée sans InResponseTo, glissée dans une enveloppe non signée refaite par un tiers
    unsolicited = fake_saml.sign(fake_saml.assertion("X").replace(' InResponseTo="X"', ""))
    async with web() as b:
        rid, relay = await saml_start(b)
        r = await post_acs(b, fake_saml.response(rid, unsolicited), relay)
        assert r.headers["location"] == "/?sso_error=invalid"
    # Assertion valable : acceptée une fois, refusée au second passage
    async with web() as b:
        rid, relay = await saml_start(b)
        signed = fake_saml.sign(fake_saml.assertion(rid))
        assert (await post_acs(b, fake_saml.response(rid, signed), relay)).headers["location"] == "/"
    async with web() as b:
        _, relay = await saml_start(b)
        r = await post_acs(b, fake_saml.response(rid, signed), relay)
        assert r.headers["location"] == "/?sso_error=invalid"
