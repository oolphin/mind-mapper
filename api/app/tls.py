"""Vérification d'un certificat HTTPS fourni par un administrateur.

L'API ne touche jamais au reverse proxy : elle vérifie le certificat, le dépose dans un
dossier d'échange, et un petit service root (mind-mapper-tls) refait ses propres contrôles
avant de l'installer et de recharger Caddy ou nginx. Ce module fait la première vérification,
celle qui donne des messages clairs dans l'interface.
"""

import ipaddress
import json
import os
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtensionOID, NameOID

MAX_PEM = 64 * 1024
MAX_PFX = 64 * 1024
MAX_CHAIN = 8
# Clé exportée (PFX chiffré) : récupérable une seule fois, dans les 5 minutes.
EXPORT_TTL = 300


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


def _load_key(private_key: str, password: str | None, out: "Checked"):
    data = private_key.strip().encode() + b"\n"
    try:
        return serialization.load_pem_private_key(data, password=password.encode() if password else None)
    except TypeError:
        if password:
            out.problems.append("la clé privée n'est pas chiffrée : laissez le mot de passe vide")
        else:
            out.problems.append("la clé privée est protégée par un mot de passe : indiquez-le")
    except ValueError:
        if password and b"ENCRYPTED" in data:
            out.problems.append("mot de passe de la clé privée incorrect")
        else:
            out.problems.append("la clé privée n'est pas un fichier PEM lisible (BEGIN PRIVATE KEY)")
    return None


def _order_chain(leaf: x509.Certificate, pool: list[x509.Certificate], out: "Checked") -> list[x509.Certificate]:
    """Remet la chaîne dans l'ordre (feuille, intermédiaires, racine) quel que soit l'ordre fourni,
    et vérifie chaque signature. Un certificat qui ne se rattache pas à la chaîne est signalé."""
    ordered = [leaf]
    rest = [c for c in pool if c != leaf]
    while rest:
        child = ordered[-1]
        if child.issuer == child.subject:
            break  # racine atteinte
        parent = next((c for c in rest if c.subject == child.issuer), None)
        if parent is None:
            break
        try:
            child.verify_directly_issued_by(parent)
        except (ValueError, TypeError, InvalidSignature):
            out.problems.append(
                f"signature invalide : « {_cn(child.subject)} » n'est pas signé par la clé de « {_cn(parent.subject)} »"
            )
            return ordered
        ordered.append(parent)
        rest.remove(parent)
    for stray in rest:
        out.problems.append(
            f"le certificat « {_cn(stray.subject)} » de la chaîne ne se rattache pas au certificat du serveur"
        )
    return ordered


def _check(leaf: x509.Certificate, pool: list[x509.Certificate], key, domain: str, out: "Checked") -> "Checked":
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
    try:
        bc = leaf.extensions.get_extension_for_oid(ExtensionOID.BASIC_CONSTRAINTS).value
        if bc.ca:
            out.problems.append("c'est un certificat d'autorité (CA), pas un certificat de serveur")
    except x509.ExtensionNotFound:
        pass

    ordered = _order_chain(leaf, pool, out)

    if not out.problems:
        pem = serialization.Encoding.PEM
        out.fullchain = "".join(c.public_bytes(pem).decode() for c in ordered)
        out.key = key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return out


def check_bundle(
    certificate: str, private_key: str, chain: str, domain: str, key_password: str | None = None
) -> Checked:
    """Certificat, clé et chaîne au format PEM (la clé peut être chiffrée si on donne son mot de passe)."""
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
    if len(certs) + len(extra) > MAX_CHAIN:
        out.problems.append(f"chaîne trop longue ({MAX_CHAIN} certificats au plus)")
        return out

    key = _load_key(private_key, key_password, out)
    if key is None:
        return out
    return _check(certs[0], certs[1:] + extra, key, domain, out)


def check_pfx(data: bytes, password: str, domain: str) -> Checked:
    """Fichier PKCS#12 (.pfx, .p12) contenant la clé, le certificat et en général la chaîne."""
    out = Checked()
    if len(data) > MAX_PFX:
        out.problems.append("fichier trop volumineux pour un certificat (64 Ko au plus)")
        return out
    try:
        key, cert, extra = pkcs12.load_key_and_certificates(data, password.encode() if password else None)
    except ValueError:
        out.problems.append("fichier PFX illisible ou mot de passe incorrect")
        return out
    if cert is None or key is None:
        out.problems.append("le fichier PFX doit contenir le certificat du serveur et sa clé privée")
        return out
    if len(extra) + 1 > MAX_CHAIN:
        out.problems.append(f"chaîne trop longue ({MAX_CHAIN} certificats au plus)")
        return out
    return _check(cert, list(extra), key, domain, out)


def pem_chain(fullchain: str) -> list[x509.Certificate]:
    return x509.load_pem_x509_certificates(fullchain.encode())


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


def _read_chain(d: Path) -> list[x509.Certificate]:
    for name in ("current-chain.pem", "current.pem"):
        try:
            return x509.load_pem_x509_certificates((d / name).read_bytes())
        except (OSError, ValueError):
            continue
    return []


def status(state_dir: str) -> dict:
    d = Path(state_dir)
    result = {}
    try:
        result = json.loads((d / "status.json").read_text())
    except (OSError, ValueError):
        pass
    chain = _read_chain(d)
    _expire_export(d)
    return {
        "mode": "custom" if chain else "internal",
        "certificate": describe(chain[0]) if chain else None,
        "chain": [describe(c) for c in chain[1:]],
        "pending": (d / "request.json").exists(),
        "last_result": result or None,
    }


# --- Export -------------------------------------------------------------------------------

EXPORT_PARTS = {
    "cert": "certificat du serveur seul",
    "chain": "chaîne (intermédiaires et racine)",
    "fullchain": "certificat et chaîne",
}


def public_export(state_dir: str, part: str) -> str | None:
    """Partie publique du certificat en place, au format PEM. None si rien à exporter."""
    chain = _read_chain(Path(state_dir))
    certs = {"cert": chain[:1], "chain": chain[1:], "fullchain": chain}.get(part, [])
    if not certs:
        return None
    return "".join(c.public_bytes(serialization.Encoding.PEM).decode() for c in certs)


def passphrase_problems(passphrase: str) -> list[str]:
    problems = []
    if len(passphrase) < 12:
        problems.append("mot de passe du fichier exporté : 12 caractères au minimum")
    if len(passphrase) > 128:
        problems.append("mot de passe du fichier exporté : 128 caractères au maximum")
    if any(c in passphrase for c in "\r\n\x00"):
        problems.append("mot de passe du fichier exporté : pas de retour à la ligne")
    return problems


def _expire_export(d: Path) -> None:
    f = d / "export.p12"
    try:
        if time.time() - f.stat().st_mtime > EXPORT_TTL:
            f.unlink(missing_ok=True)
            (d / "export.owner").unlink(missing_ok=True)
    except OSError:
        pass


def request_key_export(state_dir: str, passphrase: str, by: str) -> None:
    """La clé n'est lisible que par root et le proxy : c'est le service root qui fabrique le PFX,
    chiffré (AES-256) avec le mot de passe choisi par l'administrateur. L'API ne voit jamais
    la clé en clair."""
    d = Path(state_dir)
    for name in ("export.p12", "export.owner"):
        (d / name).unlink(missing_ok=True)
    _write_private(d / "export.pass", passphrase + "\n")
    _write_private(d / "export.owner", by)
    submit(state_dir, "export", by=by)


def take_key_export(state_dir: str, by: str) -> tuple[str, bytes | None]:
    """État de l'export demandé par cet administrateur : pending, ready (avec le fichier,
    effacé aussitôt : il ne se télécharge qu'une fois), failed ou none."""
    d = Path(state_dir)
    _expire_export(d)
    try:
        owner = (d / "export.owner").read_text()
    except OSError:
        return "none", None
    if owner != by:
        return "none", None
    f = d / "export.p12"
    if f.exists():
        data = f.read_bytes()
        f.unlink(missing_ok=True)
        (d / "export.owner").unlink(missing_ok=True)
        return "ready", data
    if (d / "request.json").exists():
        return "pending", None
    (d / "export.owner").unlink(missing_ok=True)
    return "failed", None
