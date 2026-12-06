"""Vérification d'un certificat HTTPS fourni par un administrateur.

L'API ne touche jamais au reverse proxy : elle vérifie le certificat, le dépose dans un
dossier d'échange, et un petit service root (mind-mapper-tls) refait ses propres contrôles
avant de l'installer et de recharger Caddy ou nginx. Ce module fait la première vérification,
celle qui donne des messages clairs dans l'interface.
"""

import ipaddress
import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtensionOID, NameOID

MAX_PEM = 64 * 1024


@dataclass
class CertInfo:
    subject: str
    issuer: str
    names: list[str]
    not_before: datetime
    not_after: datetime
    self_signed: bool


@dataclass
class Checked:
    problems: list[str] = field(default_factory=list)
    info: CertInfo | None = None
    fullchain: str = ""
    key: str = ""


def _cn(name: x509.Name) -> str:
    cn = name.get_attributes_for_oid(NameOID.COMMON_NAME)
    return str(cn[0].value) if cn else name.rfc4514_string()


def _names(cert: x509.Certificate) -> list[str]:
    try:
        san = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value
    except x509.ExtensionNotFound:
        return []
    return [*san.get_values_for_type(x509.DNSName), *(str(i) for i in san.get_values_for_type(x509.IPAddress))]


def host_matches(host: str, names: list[str]) -> bool:
    """Règles des navigateurs : seule l'extension SAN compte, joker sur le premier niveau seulement."""
    host = host.lower().rstrip(".")
    try:
        ip = ipaddress.ip_address(host)
        return any(n == str(ip) for n in names)
    except ValueError:
        pass
    for name in (n.lower().rstrip(".") for n in names):
        if name == host:
            return True
        if name.startswith("*.") and "." in host and host.split(".", 1)[1] == name[2:]:
            return True
    return False


def describe(cert: x509.Certificate) -> CertInfo:
    return CertInfo(
        subject=_cn(cert.subject),
        issuer=_cn(cert.issuer),
        names=_names(cert),
        not_before=cert.not_valid_before_utc,
        not_after=cert.not_valid_after_utc,
        self_signed=cert.issuer == cert.subject,
    )


def _spki(public_key) -> bytes:
    return public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def check_bundle(certificate: str, private_key: str, chain: str, domain: str) -> Checked:
    out = Checked()
    if max(len(certificate), len(private_key), len(chain)) > MAX_PEM:
        out.problems.append("fichier trop volumineux pour un certificat (64 Ko au plus)")
        return out

    try:
        certs = x509.load_pem_x509_certificates((certificate.strip() + "\n").encode())
    except ValueError:
        out.problems.append("le certificat n'est pas un fichier PEM lisible (BEGIN CERTIFICATE)")
        return out
    extra: list[x509.Certificate] = []
    if chain.strip():
        try:
            extra = x509.load_pem_x509_certificates((chain.strip() + "\n").encode())
        except ValueError:
            out.problems.append("la chaîne n'est pas un fichier PEM lisible")
            return out
    leaf, intermediates = certs[0], certs[1:] + extra

    try:
        key = serialization.load_pem_private_key(private_key.strip().encode() + b"\n", password=None)
    except TypeError:
        out.problems.append("la clé privée est protégée par un mot de passe : fournissez-la sans mot de passe")
        return out
    except ValueError:
        out.problems.append("la clé privée n'est pas un fichier PEM lisible (BEGIN PRIVATE KEY)")
        return out

    if isinstance(key, rsa.RSAPrivateKey):
        if key.key_size < 2048:
            out.problems.append(f"clé RSA de {key.key_size} bits : 2048 bits au minimum")
    elif not isinstance(key, ec.EllipticCurvePrivateKey):
        out.problems.append("type de clé non pris en charge (RSA ou ECDSA attendu)")

    if _spki(leaf.public_key()) != _spki(key.public_key()):
        out.problems.append("la clé privée ne correspond pas au certificat")

    info = describe(leaf)
    out.info = info
    now = datetime.now(UTC)
    if info.not_after <= now:
        out.problems.append(f"certificat expiré depuis le {info.not_after:%d/%m/%Y}")
    elif info.not_before > now:
        out.problems.append(f"certificat valable seulement à partir du {info.not_before:%d/%m/%Y}")
    if domain and not host_matches(domain, info.names):
        listed = ", ".join(info.names) or "aucun nom"
        out.problems.append(f"le certificat ne couvre pas {domain} (noms présents : {listed})")

    # Chaîne dans l'ordre : chaque certificat doit être signé par le suivant.
    ordered = [leaf, *intermediates]
    for child, parent in zip(ordered, ordered[1:], strict=False):
        if child.issuer != parent.subject:
            out.problems.append(
                f"chaîne dans le mauvais ordre ou incomplète : « {_cn(child.subject)} » "
                f"n'est pas émis par « {_cn(parent.subject)} »"
            )
            break

    if not out.problems:
        pem = serialization.Encoding.PEM
        out.fullchain = "".join(c.public_bytes(pem).decode() for c in ordered)
        out.key = key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return out


# --- Dossier d'échange avec le service root ---------------------------------------------


def _write_private(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(content)
    os.replace(tmp, path)


def submit(
    state_dir: str, action: str, fullchain: str = "", key: str = "", by: str = "", port: int | None = None
) -> None:
    d = Path(state_dir)
    if action == "custom":
        _write_private(d / "fullchain.pem", fullchain)
        _write_private(d / "privkey.pem", key)
    # La demande est écrite en dernier : c'est elle qui déclenche le service root.
    req: dict = {"action": action, "by": by, "at": datetime.now(UTC).isoformat()}
    if port is not None:
        req["port"] = port
    _write_private(d / "request.json", json.dumps(req))


def port_problems(port: int, current: int, api_port: int) -> list[str]:
    """Ports refusés pour HTTPS. Le service root vérifie aussi que le port est libre."""
    if port == current:
        return [f"Mind Mapper écoute déjà sur le port {port}"]
    if port == 80:
        return ["le port 80 sert à la redirection HTTP, choisissez un autre port HTTPS"]
    if port == api_port:
        return [f"le port {port} est celui de l'API locale"]
    if port != 443 and port < 1024:
        return ["choisissez 443 ou un port entre 1024 et 65535"]
    return []


def public_url(domain: str, port: int) -> str:
    host = domain or "localhost"
    return f"https://{host}" if port == 443 else f"https://{host}:{port}"


def status(state_dir: str) -> dict:
    d = Path(state_dir)
    result = {}
    try:
        result = json.loads((d / "status.json").read_text())
    except (OSError, ValueError):
        pass
    current = None
    try:
        current = describe(x509.load_pem_x509_certificate((d / "current.pem").read_bytes()))
    except (OSError, ValueError):
        pass
    return {
        "mode": "custom" if current else "internal",
        "certificate": current,
        "pending": (d / "request.json").exists(),
        "last_result": result or None,
    }
