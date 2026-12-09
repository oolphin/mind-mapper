"""Vérification de bout en bout sur une machine fraîchement installée (lancé par la CI).

Premier login avec le mot de passe provisoire, changement obligatoire, configuration
obligatoire de la double authentification (TOTP), puis dépôt d'un certificat depuis l'API, contrôle du certificat réellement servi, et retour à l'interne.
Usage : python check_server.py DOMAINE PORT ADMIN MOT_DE_PASSE_PROVISOIRE
"""

import http.cookiejar
import json
import os
import socket
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta

import pyotp
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

domain, port, email, temp = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
base = f"https://{domain}:{port}/api"
NEW = "Ci-nouveau-mot-de-passe-2026"
# Vérification TLS complète (nom et chaîne) : on fait confiance aux autorités internes du
# serveur, puis à l'autorité de test une fois le certificat déposé.
ctx = ssl.create_default_context()
INTERNAL = [
    "/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt",  # Caddy, tls internal
    "/etc/ssl/mind-mapper/fullchain.pem",  # nginx, certificat autosigné provisoire
]
for path in INTERNAL:
    if os.path.exists(path):
        ctx.load_verify_locations(path)
opener = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=ctx), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)
csrf = ""


def call(method, path, body=None, expect=200):
    global csrf
    req = urllib.request.Request(
        base + path, method=method, data=json.dumps(body).encode() if body is not None else None
    )
    req.add_header("Content-Type", "application/json")
    if csrf:
        req.add_header("X-CSRF-Token", csrf)
    try:
        with opener.open(req, timeout=20) as r:
            code, data = r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        code, data = e.code, json.loads(e.read() or b"null")
    assert code == expect, f"{method} {path} : {code} au lieu de {expect} : {data}"
    if isinstance(data, dict) and "csrf_token" in data:
        csrf = data["csrf_token"]
    return data


def served_issuer():
    with (
        socket.create_connection(("127.0.0.1", port), timeout=10) as raw,
        ctx.wrap_socket(raw, server_hostname=domain) as s,
    ):
        cert = x509.load_der_x509_certificate(s.getpeercert(binary_form=True))
    return cert.issuer.rfc4514_string()


def wait_done():
    for _ in range(40):
        st = call("GET", "/admin/tls")
        if not st["pending"]:
            return st
        time.sleep(1)
    raise AssertionError("la demande de certificat n'a pas été traitée")


def make(cn, names, issuer=None, ca=False):
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(UTC)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    b = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer[0].subject if issuer else subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(days=90))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        # Extensions qu'exige la vérification stricte de Python 3.13, comme une vraie PKI
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key((issuer[1] if issuer else key).public_key()),
            critical=False,
        )
    )
    if ca:
        b = b.add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
    if names:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
    return b.sign(issuer[1] if issuer else key, hashes.SHA256()), key


def pem(obj):
    if isinstance(obj, x509.Certificate):
        return obj.public_bytes(serialization.Encoding.PEM).decode()
    return obj.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()


# 0. Force brute : un identifiant inconnu est bloqué comme un vrai, après 5 échecs
for _ in range(5):
    call("POST", "/auth/login", {"email": "inconnu@mm.test", "password": "mauvais-mot-de-passe"}, expect=401)
call("POST", "/auth/login", {"email": "inconnu@mm.test", "password": "mauvais-mot-de-passe"}, expect=429)
print("blocage après 5 échecs : ok")

# 1. Mot de passe provisoire : connexion possible, mais tout est bloqué jusqu'au changement
me = call("POST", "/auth/login", {"email": email, "password": temp})
assert me["user"]["must_change_password"] is True
call("GET", "/admin/tls", expect=403)
r = call("POST", "/auth/password", {"current_password": temp, "new_password": NEW})
assert r["user"]["mfa_required"] is True
print("changement de mot de passe obligatoire : ok")

# 1 bis. Double authentification obligatoire pour le premier administrateur
call("GET", "/admin/tls", expect=403)
setup = call("POST", "/auth/mfa/setup", {"password": NEW})
totp = pyotp.TOTP(setup["secret"])
last_step = None


def fresh_otp():
    """Code d'un pas de temps jamais utilisé : le serveur refuse le rejeu d'un code."""
    global last_step
    while True:
        cur = int(time.time() // 30)
        for step in (cur - 1, cur, cur + 1):
            if last_step is None or step > last_step:
                last_step = step
                return totp.generate_otp(step)
        time.sleep(5)


assert call("POST", "/auth/mfa/enable", {"otp": fresh_otp()})["mfa_required"] is False
print("double authentification obligatoire à la première connexion : ok")

# 2. Certificat interne au départ
assert call("GET", "/admin/tls")["mode"] == "internal"
before = served_issuer()

# 3. Un certificat qui ne couvre pas le nom du serveur est refusé
bad, bad_key = make("autre", ["autre.example"])
r = call("POST", "/admin/tls", {"certificate": pem(bad), "private_key": pem(bad_key)}, expect=422)
assert any("ne couvre pas" in p for p in r["detail"]["problems"]), r

# 4. Certificat signé par une autorité de test, avec sa chaîne
ca = make("Autorite de test Mind Mapper", [], ca=True)
leaf, key = make(domain, [domain], issuer=ca)
with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
    f.write(pem(ca[0]))
ctx.load_verify_locations(f.name)
call("POST", "/admin/tls", {"certificate": pem(leaf), "private_key": pem(key), "chain": pem(ca[0])}, expect=202)
st = wait_done()
assert st["last_result"]["ok"] and st["mode"] == "custom", st
time.sleep(1)
assert "Autorite de test Mind Mapper" in served_issuer(), served_issuer()
print("certificat déposé depuis l'interface et servi :", served_issuer())

# 4 bis. Export de la partie publique, puis de la clé dans un PFX chiffré (mot de passe exigé)
def download(path, expect=200):
    req = urllib.request.Request(base + path)
    try:
        with opener.open(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        assert e.code == expect, f"GET {path} : {e.code} au lieu de {expect}"
        return e.code, e.read()


code, body = download("/admin/tls/export/fullchain")
assert code == 200 and body.count(b"BEGIN CERTIFICATE") == 2 and b"PRIVATE" not in body, body[:200]
call(
    "POST", "/admin/tls/export-key", {"password": "mauvais", "otp": "000000", "passphrase": "Export-ci-2026!"}, expect=400
)
call("POST", "/admin/tls/export-key", {"password": NEW, "otp": fresh_otp(), "passphrase": "Export-ci-2026!"}, expect=202)
for _ in range(40):
    code, body = download("/admin/tls/export-key", expect=202)
    if code == 200:
        break
    time.sleep(1)
assert code == 200, "le fichier PFX n'a pas été préparé"
from cryptography.hazmat.primitives.serialization import pkcs12  # noqa: E402

exp_key, exp_cert, exp_chain = pkcs12.load_key_and_certificates(body, b"Export-ci-2026!")
assert exp_cert == leaf and len(exp_chain) == 1
assert exp_key.public_key().public_numbers() == key.public_key().public_numbers()
assert download("/admin/tls/export-key", expect=404)[0] == 404  # une seule fois
print("export du certificat et de la clé (PFX chiffré) : ok")

# 4 ter. Import d'un PFX protégé par mot de passe
import base64  # noqa: E402

leaf2, key2 = make(domain, [domain], issuer=ca)
pfx = pkcs12.serialize_key_and_certificates(
    b"mm", key2, leaf2, [ca[0]], serialization.BestAvailableEncryption(b"Pfx-ci-2026!")
)
call("POST", "/admin/tls", {"pfx": base64.b64encode(pfx).decode(), "pfx_password": "Pfx-ci-2026!"}, expect=202)
st = wait_done()
assert st["last_result"]["ok"] and st["mode"] == "custom", st
assert st["certificate"]["not_after"] and len(st["chain"]) == 1, st
print("import PFX : ok")

# 5. Retour au certificat interne
call("DELETE", "/admin/tls", expect=202)
st = wait_done()
assert st["last_result"]["ok"] and st["mode"] == "internal", st
time.sleep(1)
assert "Autorite de test" not in served_issuer()
print("retour au certificat interne : ok,", served_issuer(), "(avant :", before + ")")

# 6. Changement du port HTTPS depuis l'interface, puis retour au port d'origine
start_port = port


def switch(to):
    global base, port
    call("POST", "/admin/server/port", {"port": to}, expect=202)
    base, port = f"https://{domain}:{to}/api", to
    # L'ancien port se ferme et l'API redémarre : on attend que le nouveau réponde.
    for _ in range(60):
        try:
            st = call("GET", "/admin/tls")
            if not st["pending"] and st["port"] == to:
                assert st["last_result"]["ok"], st
                return st
        except (urllib.error.URLError, OSError, AssertionError, ValueError):  # 502 du proxy pendant le redémarrage
            pass
        time.sleep(1)
    raise AssertionError(f"le passage au port {to} n'a pas abouti")


other = 8443 if start_port != 8443 else 9443
assert call("POST", "/admin/server/port", {"port": 80}, expect=422)["detail"]["problems"]
# Port déjà pris par un autre programme : refusé par le service système, l'ancien port reste
squat = socket.socket()
squat.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
squat.bind(("127.0.0.1", 9555))
squat.listen()
call("POST", "/admin/server/port", {"port": 9555}, expect=202)
st = wait_done()
assert not st["last_result"]["ok"] and "déjà utilisé" in st["last_result"]["message"], st
assert st["port"] == start_port
squat.close()

st = switch(other)
print("port HTTPS changé depuis l'interface :", st["url"], "-", st["last_result"]["message"])
with socket.socket() as s:
    assert s.connect_ex(("127.0.0.1", start_port)) != 0, "l'ancien port répond encore"
st = switch(start_port)
print("retour au port d'origine :", st["url"])

# 7. Rapport PDF généré sur le serveur (Pango et polices installés par l'installateur),
#    puis bibliothèque de modèles : enregistrer l'intervention et en recréer une depuis le modèle.
import io  # noqa: E402

from pypdf import PdfReader  # noqa: E402

project = call(
    "POST",
    "/projects",
    {"code": "CI-RAPPORT", "title": "Vérification du rapport", "kind": "reip", "with_template": True},
    expect=201,
)
pid = project["id"]
call("PUT", f"/projects/{pid}/report", {"summary": "Rapport généré par la CI, accents compris : éàç.", "version": 0})
code, pdf = download(f"/projects/{pid}/report.pdf?tz=Europe/Paris")
assert code == 200 and pdf.startswith(b"%PDF"), pdf[:200]
text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
assert "Vérification du rapport" in text and "éàç" in text and "Europe/Paris" in text, text[:500]
print(f"rapport PDF : ok ({len(pdf) // 1024} Ko, {len(PdfReader(io.BytesIO(pdf)).pages)} page(s))")

tpl = call("POST", f"/projects/{pid}/template", {"name": "Modèle CI"}, expect=201)
assert tpl["tasks"] > 0, tpl
created = call("POST", f"/templates/{tpl['id']}/use", {"code": "CI-MODELE", "title": "Depuis le modèle"}, expect=201)
assert created["tasks"] == tpl["tasks"], created
print("modèle enregistré puis réutilisé :", tpl["tasks"], "tâches")

# 8. Onglet Journaux : connexions refusées du début (étape 0), puis journaux système lus par le
#    service root mind-mapper-journaux (API, proxy, PostgreSQL), jamais directement par l'API.
logins = call("GET", "/admin/logs/logins?who=inconnu@mm.test")["entries"]
assert any(e["event"] == "failed" for e in logins) and any(e["event"] == "blocked" for e in logins), logins[:3]
for unit in ("api", "proxy", "database"):
    entries = call("GET", f"/admin/logs/system?unit={unit}&lines=50")["entries"]
    assert entries, f"journal système {unit} vide"
    print(f"journal système {unit} : {len(entries)} lignes, la plus récente : {entries[0]['message'][:80]}")
proxy = call("GET", "/admin/logs/system?unit=proxy&lines=200&q=api")["entries"]
assert proxy, "aucune requête de l'API dans le journal du proxy"
code, csv_bytes = download("/admin/logs/logins/export?format=csv")
assert code == 200 and csv_bytes.startswith("﻿".encode()), csv_bytes[:100]
print("journaux : ok")
