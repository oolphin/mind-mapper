import json
from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

from app import tls
from app.config import get_settings

from .conftest import login

DOMAIN = "mindmapper.corp.local"


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_cert(names, *, issuer_key=None, issuer_name=None, key=None, days=(-1, 365), ca=False, cn=None):
    key = key or ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(UTC)
    subject = _name(cn or (names[0] if names else "test"))
    b = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer_name or subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now + timedelta(days=days[0]))
        .not_valid_after(now + timedelta(days=days[1]))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if names:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
    cert = b.sign(issuer_key or key, hashes.SHA256())
    return cert, key


def pem(cert) -> str:
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def key_pem(key, password: bytes | None = None) -> str:
    enc = serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption()
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc).decode()


@pytest.fixture
def ca():
    return make_cert([], ca=True, cn="Autorité interne de test")


def test_certificat_valide_avec_chaine(ca):
    ca_cert, ca_key = ca
    cert, key = make_cert([DOMAIN], issuer_key=ca_key, issuer_name=ca_cert.subject)
    r = tls.check_bundle(pem(cert), key_pem(key), pem(ca_cert), DOMAIN)
    assert r.problems == []
    assert r.info.issuer == "Autorité interne de test"
    assert r.fullchain.count("BEGIN CERTIFICATE") == 2 and "PRIVATE KEY" in r.key


def test_joker_et_correspondance_des_noms():
    assert tls.host_matches("mm.corp.local", ["*.corp.local"])
    assert not tls.host_matches("a.mm.corp.local", ["*.corp.local"])
    assert not tls.host_matches("corp.local", ["*.corp.local"])
    assert tls.host_matches("MM.Corp.Local.", ["mm.corp.local"])


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("mauvaise_cle", "ne correspond pas"),
        ("expire", "expiré"),
        ("autre_nom", "ne couvre pas"),
        ("cle_chiffree", "protégée par un mot de passe"),
        ("rsa_faible", "2048 bits"),
        ("pas_pem", "PEM lisible"),
        ("chaine_etrangere", "ne se rattache pas"),
    ],
)
def test_refus(case, expected, ca):
    ca_cert, ca_key = ca
    cert, key = make_cert([DOMAIN])
    certificate, private_key, chain = pem(cert), key_pem(key), ""
    if case == "mauvaise_cle":
        private_key = key_pem(ec.generate_private_key(ec.SECP256R1()))
    elif case == "expire":
        cert, key = make_cert([DOMAIN], days=(-30, -1))
        certificate, private_key = pem(cert), key_pem(key)
    elif case == "autre_nom":
        cert, key = make_cert(["autre.corp.local"])
        certificate, private_key = pem(cert), key_pem(key)
    elif case == "cle_chiffree":
        private_key = key_pem(key, b"secret")
    elif case == "rsa_faible":
        weak = rsa.generate_private_key(public_exponent=65537, key_size=1024)  # noqa: S505 - clé volontairement trop faible
        cert, key = make_cert([DOMAIN], key=weak)
        certificate, private_key = pem(cert), key_pem(key)
    elif case == "pas_pem":
        certificate = "ceci n'est pas un certificat"
    elif case == "chaine_etrangere":
        cert, key = make_cert([DOMAIN], issuer_key=ca_key, issuer_name=ca_cert.subject)
        certificate, private_key, chain = pem(cert), key_pem(key), pem(make_cert([], ca=True, cn="Autre")[0])
    r = tls.check_bundle(certificate, private_key, chain, DOMAIN)
    assert any(expected in p for p in r.problems), r.problems


async def test_api_televersement_et_retour_interne(ctx, tmp_path, monkeypatch, ca):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "tls_state_dir", str(tmp_path))
    monkeypatch.setattr(cfg, "domain", DOMAIN)

    chef, csrf_c = await login("chef")
    assert (await chef.get("/api/admin/tls")).status_code == 403

    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    st = (await admin.get("/api/admin/tls")).json()
    assert st["mode"] == "internal" and st["pending"] is False and st["domain"] == DOMAIN

    bad, bad_key = make_cert(["autre.corp.local"])
    r = await admin.post("/api/admin/tls", json={"certificate": pem(bad), "private_key": key_pem(bad_key)}, headers=h)
    assert r.status_code == 422 and any("ne couvre pas" in p for p in r.json()["detail"]["problems"])
    assert not (tmp_path / "request.json").exists()

    ca_cert, ca_key = ca
    cert, key = make_cert([DOMAIN], issuer_key=ca_key, issuer_name=ca_cert.subject)
    body = {"certificate": pem(cert), "private_key": key_pem(key), "chain": pem(ca_cert)}
    r = await admin.post("/api/admin/tls", json=body, headers=h)
    assert r.status_code == 202 and r.json()["pending"] is True
    assert json.loads((tmp_path / "request.json").read_text())["action"] == "custom"
    assert (tmp_path / "privkey.pem").stat().st_mode & 0o077 == 0
    # Une seule demande à la fois
    assert (await admin.post("/api/admin/tls", json=body, headers=h)).status_code == 409

    # Le service root a traité la demande
    (tmp_path / "request.json").unlink()
    (tmp_path / "current.pem").write_text(pem(cert))
    (tmp_path / "status.json").write_text(json.dumps({"ok": True, "message": "Certificat installé"}))
    st = (await admin.get("/api/admin/tls")).json()
    assert st["mode"] == "custom" and st["certificate"]["names"] == [DOMAIN] and st["last_result"]["ok"] is True

    r = await admin.delete("/api/admin/tls", headers=h)
    assert r.status_code == 202
    assert json.loads((tmp_path / "request.json").read_text())["action"] == "internal"


async def test_api_changement_de_port(ctx, tmp_path, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "tls_state_dir", str(tmp_path))
    monkeypatch.setattr(cfg, "domain", DOMAIN)
    monkeypatch.setattr(cfg, "public_port", 9443)
    monkeypatch.setattr(cfg, "api_port", 8000)

    chef, csrf_c = await login("chef")
    r = await chef.post("/api/admin/server/port", json={"port": 8443}, headers={"X-CSRF-Token": csrf_c})
    assert r.status_code == 403

    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}
    st = (await admin.get("/api/admin/tls")).json()
    assert st["port"] == 9443 and st["url"] == f"https://{DOMAIN}:9443"

    for bad in (9443, 80, 8000, 22):
        r = await admin.post("/api/admin/server/port", json={"port": bad}, headers=h)
        assert r.status_code == 422, bad
    assert (await admin.post("/api/admin/server/port", json={"port": 70000}, headers=h)).status_code == 422
    assert not (tmp_path / "request.json").exists()

    r = await admin.post("/api/admin/server/port", json={"port": 443}, headers=h)
    assert r.status_code == 202 and r.json()["pending"] is True
    req = json.loads((tmp_path / "request.json").read_text())
    assert req["action"] == "port" and req["port"] == 443
    assert (await admin.post("/api/admin/server/port", json={"port": 8443}, headers=h)).status_code == 409


def test_chaine_remise_dans_l_ordre(ca):
    """Intermédiaire et racine fournis à l'envers : la chaîne est réordonnée et vérifiée."""
    root_cert, root_key = ca
    inter_cert, inter_key = make_cert(
        [], ca=True, cn="Intermédiaire", issuer_key=root_key, issuer_name=root_cert.subject
    )
    cert, key = make_cert([DOMAIN], issuer_key=inter_key, issuer_name=inter_cert.subject)
    r = tls.check_bundle(pem(cert), key_pem(key), pem(root_cert) + pem(inter_cert), DOMAIN)
    assert r.problems == []
    order = [c.subject for c in tls.pem_chain(r.fullchain)]
    assert order == [cert.subject, inter_cert.subject, root_cert.subject]


def test_signature_de_chaine_falsifiee(ca):
    """Un faux intermédiaire qui porte le bon nom mais pas la bonne clé est détecté."""
    ca_cert, ca_key = ca
    cert, key = make_cert([DOMAIN], issuer_key=ca_key, issuer_name=ca_cert.subject)
    fake, _ = make_cert([], ca=True, cn="Autorité interne de test")
    r = tls.check_bundle(pem(cert), key_pem(key), pem(fake), DOMAIN)
    assert any("signature invalide" in p for p in r.problems), r.problems


def test_cle_chiffree_avec_mot_de_passe(ca):
    cert, key = make_cert([DOMAIN])
    r = tls.check_bundle(pem(cert), key_pem(key, b"Secret-de-cle-42"), "", DOMAIN, key_password="Secret-de-cle-42")  # noqa: S106
    assert r.problems == [] and "ENCRYPTED" not in r.key
    r = tls.check_bundle(pem(cert), key_pem(key, b"Secret-de-cle-42"), "", DOMAIN, key_password="mauvais")  # noqa: S106
    assert any("incorrect" in p for p in r.problems), r.problems


def test_certificat_d_autorite_refuse(ca):
    cert, key = make_cert([DOMAIN], ca=True)
    r = tls.check_bundle(pem(cert), key_pem(key), "", DOMAIN)
    assert any("autorité" in p for p in r.problems), r.problems


def _pfx(key, cert, cas, password: bytes | None):
    from cryptography.hazmat.primitives.serialization import pkcs12

    enc = serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption()
    return pkcs12.serialize_key_and_certificates(b"mm", key, cert, cas, enc)


def test_pfx(ca):
    ca_cert, ca_key = ca
    cert, key = make_cert([DOMAIN], issuer_key=ca_key, issuer_name=ca_cert.subject)
    data = _pfx(key, cert, [ca_cert], b"Pfx-mot-de-passe-1")
    r = tls.check_pfx(data, "Pfx-mot-de-passe-1", DOMAIN)
    assert r.problems == [] and len(tls.pem_chain(r.fullchain)) == 2
    assert any("mot de passe incorrect" in p for p in tls.check_pfx(data, "faux", DOMAIN).problems)
    assert tls.check_pfx(b"pas un pfx", "", DOMAIN).problems
    assert tls.check_pfx(b"0" * (tls.MAX_PFX + 1), "", DOMAIN).problems


async def test_api_pfx_et_exports(ctx, tmp_path, monkeypatch, ca):
    import base64

    from .conftest import PASSWORD

    cfg = get_settings()
    monkeypatch.setattr(cfg, "tls_state_dir", str(tmp_path))
    monkeypatch.setattr(cfg, "domain", DOMAIN)
    admin, csrf = await login("admin")
    h = {"X-CSRF-Token": csrf}

    ca_cert, ca_key = ca
    cert, key = make_cert([DOMAIN], issuer_key=ca_key, issuer_name=ca_cert.subject)
    pfx = base64.b64encode(_pfx(key, cert, [ca_cert], b"Pfx-mot-de-passe-1")).decode()

    # Les deux formats en même temps : refusé
    both = {"pfx": pfx, "pfx_password": "x", "certificate": pem(cert), "private_key": key_pem(key)}
    assert (await admin.post("/api/admin/tls", json=both, headers=h)).status_code == 422
    r = await admin.post("/api/admin/tls", json={"pfx": pfx, "pfx_password": "faux"}, headers=h)
    assert r.status_code == 422 and "mot de passe incorrect" in r.json()["detail"]["problems"][0]
    r = await admin.post("/api/admin/tls", json={"pfx": pfx, "pfx_password": "Pfx-mot-de-passe-1"}, headers=h)
    assert r.status_code == 202, r.text
    assert len(tls.pem_chain((tmp_path / "fullchain.pem").read_text())) == 2

    # Rien à exporter tant que le service root n'a pas installé le certificat
    assert (await admin.get("/api/admin/tls/export/cert")).status_code == 404
    (tmp_path / "request.json").unlink()
    (tmp_path / "current-chain.pem").write_text(pem(cert) + pem(ca_cert))
    st = (await admin.get("/api/admin/tls")).json()
    assert st["mode"] == "custom" and st["chain"][0]["subject"] == "Autorité interne de test"

    r = await admin.get("/api/admin/tls/export/fullchain")
    assert r.status_code == 200 and r.text.count("BEGIN CERTIFICATE") == 2
    assert "attachment" in r.headers["content-disposition"]
    assert "PRIVATE" not in r.text
    assert (await admin.get("/api/admin/tls/export/chain")).text == pem(ca_cert)
    assert (await admin.get("/api/admin/tls/export/privkey")).status_code == 422

    # Un chef de projet n'exporte rien
    chef, csrf_c = await login("chef")
    assert (await chef.get("/api/admin/tls/export/cert")).status_code == 403
    r = await chef.post(
        "/api/admin/tls/export-key",
        json={"password": PASSWORD, "passphrase": "x" * 12},
        headers={"X-CSRF-Token": csrf_c},
    )
    assert r.status_code == 403

    # Export de la clé : mot de passe de l'admin exigé, mot de passe du fichier assez long
    body = {"password": "mauvais", "passphrase": "Export-pfx-2026!"}
    assert (await admin.post("/api/admin/tls/export-key", json=body, headers=h)).status_code == 400
    body = {"password": PASSWORD, "passphrase": "court"}
    assert (await admin.post("/api/admin/tls/export-key", json=body, headers=h)).status_code == 422
    assert not (tmp_path / "request.json").exists()
    body = {"password": PASSWORD, "passphrase": "Export-pfx-2026!"}
    assert (await admin.post("/api/admin/tls/export-key", json=body, headers=h)).status_code == 202
    assert json.loads((tmp_path / "request.json").read_text())["action"] == "export"
    assert (tmp_path / "export.pass").read_text() == "Export-pfx-2026!\n"
    assert (tmp_path / "export.pass").stat().st_mode & 0o077 == 0
    assert (await admin.get("/api/admin/tls/export-key")).status_code == 202  # en préparation

    # Le service root a fabriqué le fichier : servi une seule fois
    (tmp_path / "request.json").unlink()
    (tmp_path / "export.pass").unlink()
    (tmp_path / "export.p12").write_bytes(_pfx(key, cert, [ca_cert], b"Export-pfx-2026!"))
    r = await admin.get("/api/admin/tls/export-key")
    assert r.status_code == 200 and r.headers["content-type"] == "application/x-pkcs12"
    assert tls.check_pfx(r.content, "Export-pfx-2026!", DOMAIN).problems == []
    assert (await admin.get("/api/admin/tls/export-key")).status_code == 404
    assert not (tmp_path / "export.p12").exists()


async def test_export_cle_refuse_en_certificat_interne(ctx, tmp_path, monkeypatch):
    from .conftest import PASSWORD

    cfg = get_settings()
    monkeypatch.setattr(cfg, "tls_state_dir", str(tmp_path))
    admin, csrf = await login("admin")
    body = {"password": PASSWORD, "passphrase": "Export-pfx-2026!"}
    r = await admin.post("/api/admin/tls/export-key", json=body, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 409


def test_export_perime(tmp_path):
    import os
    import time

    (tmp_path / "export.owner").write_text("admin@exemple.fr")
    f = tmp_path / "export.p12"
    f.write_bytes(b"x")
    old = time.time() - tls.EXPORT_TTL - 5
    os.utime(f, (old, old))
    assert tls.take_key_export(str(tmp_path), "admin@exemple.fr") == ("none", None)
    assert not f.exists()
