"""Vérifications automatiques : ping, port TCP, page web, enregistrement DNS.

Une vérification est rattachée à un élément de check-list. Quand elle passe au vert, l'élément
est coché tout seul, au nom de la personne qui l'a lancée.

Tout part du serveur de l'application, qui devient donc un point d'entrée vers le réseau interne.
Les garde-fous sont là pour qu'un compte technicien ne puisse pas s'en servir pour explorer
autre chose que ce que l'intervention concerne :

- aucun programme externe, aucun shell : le ping passe par une socket ICMP « datagramme »
  (sans privilège), le reste par les sockets de Python ;
- la cible est d'abord résolue, puis chaque adresse obtenue doit appartenir à un réseau autorisé :
  ceux du plan d'adressage de l'intervention (ancien et nouveau), plus ceux que l'administrateur
  a ajoutés. Boucle locale, lien local (dont 169.254.169.254 des clouds), multicast et adresses
  réservées sont toujours refusés, même ajoutés à la main ;
- la connexion se fait vers l'adresse vérifiée, jamais vers un nom résolu une seconde fois :
  pas de détournement par un DNS qui changerait de réponse entre la vérification et la connexion ;
- les pages web ne suivent pas les redirections et seule la ligne de statut est lue ;
- débit limité par personne, délai court, nombre de vérifications simultanées borné ;
- chaque lancement est inscrit au journal d'audit (voir routers/checks.py).
"""

import asyncio
import ipaddress
import re
import socket
import ssl
import struct
import time
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

from .notify import METADATA as METADATA_HOSTS

Kind = Literal["ping", "tcp", "http", "dns"]
KINDS: tuple[str, ...] = ("ping", "tcp", "http", "dns")

# Nom d'hôte RFC 1123 : pas de tiret en tête, donc rien qui ressemble à une option.
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
HOSTNAME = re.compile(rf"^(?=.{{1,253}}$){_LABEL}(?:\.{_LABEL})*\.?$")
# Chemin et requête d'URL : caractères permis par la RFC 3986 seulement (ni espace, ni retour à la ligne).
PATH = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@/?%-]{0,1000}$")
STATUS_RANGE = re.compile(r"^\s*(\d{3})(?:\s*-\s*(\d{3}))?\s*$")
MAX_PARALLEL = 8

_slots: dict[int, asyncio.Semaphore] = {}


def _slot() -> asyncio.Semaphore:
    """Un sémaphore par boucle d'évènements (une par processus en production, une par test)."""
    loop = asyncio.get_running_loop()
    return _slots.setdefault(id(loop), asyncio.Semaphore(MAX_PARALLEL))


class CheckProblem(ValueError):
    """Vérification impossible à lancer (cible refusée, réglage incohérent). Le message est montré tel quel."""


def _ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value.strip("[]"))
    except ValueError:
        return None


def valid_host(value: str) -> bool:
    return _ip(value) is not None or bool(HOSTNAME.match(value))


def parse_url(value: str) -> tuple[str, str, int, str]:
    """(schéma, hôte, port, chemin) d'une adresse web, ou CheckProblem."""
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https"):
        raise CheckProblem("adresse web attendue, commençant par http:// ou https://")
    if parts.username or parts.password:
        raise CheckProblem("pas d'identifiant ni de mot de passe dans l'adresse")
    host = parts.hostname or ""
    if not valid_host(host):
        raise CheckProblem("nom d'hôte ou adresse IP invalide")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as e:
        raise CheckProblem("port invalide") from e
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    if not PATH.match(path):
        raise CheckProblem("caractère interdit dans le chemin")
    return parts.scheme, host, port, path


def parse_status(expect: str | None) -> tuple[int, int]:
    if not expect:
        return 200, 399
    m = STATUS_RANGE.match(expect)
    if not m:
        raise CheckProblem("code attendu sous la forme 200 ou 200-399")
    lo = int(m.group(1))
    hi = int(m.group(2) or lo)
    if not (100 <= lo <= hi <= 599):
        raise CheckProblem("code attendu entre 100 et 599")
    return lo, hi


class CheckConfig(BaseModel):
    """Réglage d'une vérification, tel qu'enregistré sur l'élément de check-list."""

    kind: Kind
    target: str = Field(min_length=1, max_length=253)
    port: int | None = Field(default=None, ge=1, le=65535)
    # dns : adresse IP attendue dans la réponse ; http : code(s) de statut attendus (200 ou 200-399)
    expect: str | None = Field(default=None, max_length=120)

    @field_validator("target", "expect")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    @model_validator(mode="after")
    def _coherent(self) -> "CheckConfig":
        if self.target is None:
            raise ValueError("cible obligatoire")
        if self.kind == "http":
            if "://" not in self.target:
                self.target = "http://" + self.target
            try:
                parse_url(self.target)
                parse_status(self.expect)
            except CheckProblem as e:
                raise ValueError(str(e)) from e
            self.port = None
            return self
        if not valid_host(self.target):
            raise ValueError("nom d'hôte ou adresse IP invalide")
        if self.kind == "tcp" and self.port is None:
            raise ValueError("port obligatoire pour une vérification de port TCP")
        if self.kind != "tcp":
            self.port = None
        if self.kind == "dns":
            if _ip(self.target) is not None:
                raise ValueError("pour une vérification DNS, la cible est un nom, pas une adresse")
            if self.expect and _ip(self.expect) is None:
                raise ValueError("l'adresse attendue doit être une adresse IP")
        elif self.kind != "http":
            self.expect = None
        return self


@dataclass
class Result:
    ok: bool
    detail: str
    ms: int | None = None
    address: str | None = None


# --- Réseaux autorisés -------------------------------------------------------------------------------

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def forbidden(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
    """Adresses jamais joignables par une vérification, quel que soit le réglage."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return "boucle locale"
    if ip.is_link_local:
        return "adresse de lien local"
    if ip.is_multicast:
        return "adresse multicast"
    if ip.is_unspecified:
        return "adresse non spécifiée"
    if ip.is_reserved or (isinstance(ip, ipaddress.IPv4Address) and ip == ipaddress.IPv4Address("255.255.255.255")):
        return "adresse réservée"
    if ip in METADATA:
        return "service de métadonnées d'hébergeur"
    return None


# Services de métadonnées des hébergeurs : même liste que pour les webhooks.
METADATA = METADATA_HOSTS


def networks(values: list[str]) -> list[Network]:
    out = []
    for v in values:
        try:
            out.append(ipaddress.ip_network(str(v), strict=False))
        except ValueError:
            continue
    return out


# Préfixe minimal par défaut d'un réseau du plan d'adressage pour qu'il serve aux vérifications
# (réglable par l'administrateur dans Personnalisation, rubrique Vérifications).
MIN_PROJECT_PREFIX = {4: 16, 6: 48}


def narrow_enough(net: Network, minimum: dict[int, int] | None = None) -> bool:
    return net.prefixlen >= (minimum or MIN_PROJECT_PREFIX)[net.version]


def allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, nets: list[Network]) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip.version == n.version and ip in n for n in nets)


async def resolve(host: str, timeout: float) -> list[str]:
    literal = _ip(host)
    if literal is not None:
        return [str(literal)]
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.getaddrinfo(host.rstrip("."), None, type=socket.SOCK_STREAM), timeout=timeout
        )
    except (TimeoutError, socket.gaierror) as e:
        raise CheckProblem(f"{host} introuvable dans le DNS") from e
    seen: list[str] = []
    for info in infos:
        addr = str(info[4][0]).split("%")[0]
        if addr not in seen:
            seen.append(addr)
    if not seen:
        raise CheckProblem(f"{host} introuvable dans le DNS")
    return seen


async def safe_address(host: str, nets: list[Network], timeout: float) -> str:
    """Première adresse de la cible qui passe les contrôles. Si le nom renvoie une seule adresse
    hors des réseaux autorisés, tout est refusé : un nom ne sert pas à contourner la liste."""
    addrs = await resolve(host, timeout)
    for a in addrs:
        ip = ipaddress.ip_address(a)
        why = forbidden(ip)
        if why:
            raise CheckProblem(f"{a} refusée : {why}")
        if not allowed(ip, nets):
            raise CheckProblem(f"{a} est en dehors des réseaux autorisés pour les vérifications")
    return addrs[0]


# --- Sondes ------------------------------------------------------------------------------------------


def _checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\0"
    s = sum(struct.unpack(f"!{len(data) // 2}H", data))
    s = (s >> 16) + (s & 0xFFFF)
    s += s >> 16
    return ~s & 0xFFFF


async def ping(address: str, timeout: float) -> Result:
    """Un écho ICMP par socket « datagramme » : pas besoin d'être root ni de lancer /bin/ping.
    Le noyau doit autoriser le groupe du service (sysctl net.ipv4.ping_group_range, réglé par l'installateur)."""
    ip = ipaddress.ip_address(address)
    v6 = ip.version == 6
    family, proto, echo = (
        (socket.AF_INET6, socket.IPPROTO_ICMPV6, 128) if v6 else (socket.AF_INET, socket.IPPROTO_ICMP, 8)
    )
    try:
        sock = socket.socket(family, socket.SOCK_DGRAM, proto)
    except PermissionError:
        return Result(False, "ping ICMP non autorisé pour le service (voir net.ipv4.ping_group_range)")
    except OSError as e:
        return Result(False, f"ping impossible sur ce serveur : {e.strerror or e}")
    sock.setblocking(False)
    loop = asyncio.get_running_loop()
    payload = b"mind-mapper-check"
    seq = int(time.monotonic() * 1000) & 0xFFFF
    header = struct.pack("!BBHHH", echo, 0, 0, 0, seq)
    packet = struct.pack("!BBHHH", echo, 0, 0 if v6 else _checksum(header + payload), 0, seq) + payload
    start = time.monotonic()
    try:
        await loop.sock_sendto(sock, packet, (address, 0))
        deadline = start + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            data = await asyncio.wait_for(loop.sock_recv(sock, 1024), timeout=left)
            # Réponse écho : type 0 (IPv4) ou 129 (IPv6), même numéro de séquence.
            if len(data) >= 8 and data[0] == (129 if v6 else 0) and struct.unpack("!H", data[6:8])[0] == seq:
                ms = round((time.monotonic() - start) * 1000)
                return Result(True, f"{address} répond au ping en {ms} ms", ms, address)
    except TimeoutError:
        return Result(False, f"{address} ne répond pas au ping ({timeout:g} s)", None, address)
    except OSError as e:
        return Result(False, f"{address} injoignable : {e.strerror or e}", None, address)
    finally:
        sock.close()


async def tcp(address: str, port: int, timeout: float) -> Result:
    start = time.monotonic()
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(address, port), timeout=timeout)
    except TimeoutError:
        return Result(False, f"{address} ne répond pas sur le port {port} ({timeout:g} s)", None, address)
    except ConnectionRefusedError:
        return Result(False, f"{address} refuse la connexion sur le port {port}", None, address)
    except OSError as e:
        return Result(False, f"{address} injoignable : {e.strerror or e}", None, address)
    ms = round((time.monotonic() - start) * 1000)
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), timeout=1)
    except (TimeoutError, OSError):
        pass
    return Result(True, f"port {port} ouvert sur {address} en {ms} ms", ms, address)


def _tls(verify: bool) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    if not verify:
        # Seconde tentative, pour dire « le service répond, mais son certificat n'est pas reconnu ».
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


async def _status_line(address: str, host: str, port: int, path: str, tls: bool, verify: bool, timeout: float) -> int:
    server_hostname = None if _ip(host) else host.rstrip(".")
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(
            address, port, ssl=_tls(verify) if tls else None, server_hostname=server_hostname if tls else None
        ),
        timeout=timeout,
    )
    try:
        hostport = host if port in (80, 443) else f"{host}:{port}"
        if ":" in host and not host.startswith("["):
            hostport = f"[{host}]" if port in (80, 443) else f"[{host}]:{port}"
        head = (
            f"GET {path} HTTP/1.1\r\nHost: {hostport}\r\nUser-Agent: MindMapper-verification\r\n"
            "Accept: */*\r\nConnection: close\r\n\r\n"
        )
        # Hôte validé (IP ou nom RFC 1123) et chemin limité aux caractères de la RFC 3986 : pas d'injection d'en-tête.
        writer.write(head.encode("ascii", "strict"))
        await asyncio.wait_for(writer.drain(), timeout=timeout)
        line = await asyncio.wait_for(reader.readline(), timeout=timeout)
    finally:
        writer.close()
    m = re.match(rb"^HTTP/\d(?:\.\d)? (\d{3})", line[:64])
    if not m:
        raise CheckProblem("réponse qui n'est pas du HTTP")
    return int(m.group(1))


async def http(url: str, address: str, expect: str | None, timeout: float) -> Result:
    scheme, host, port, path = parse_url(url)
    lo, hi = parse_status(expect)
    tls = scheme == "https"
    unknown_cert = False
    start = time.monotonic()
    try:
        try:
            code = await _status_line(address, host, port, path, tls, True, timeout)
        except ssl.SSLCertVerificationError:
            unknown_cert = True
            code = await _status_line(address, host, port, path, tls, False, timeout)
    except TimeoutError:
        return Result(False, f"{host} ne répond pas ({timeout:g} s)", None, address)
    except ConnectionRefusedError:
        return Result(False, f"{address} refuse la connexion sur le port {port}", None, address)
    except CheckProblem as e:
        return Result(False, str(e), None, address)
    except (OSError, ssl.SSLError, UnicodeError) as e:
        return Result(False, f"{host} injoignable : {getattr(e, 'strerror', None) or e}", None, address)
    ms = round((time.monotonic() - start) * 1000)
    want = str(lo) if lo == hi else f"{lo}-{hi}"
    url = f"{scheme}://{host}:{port}{path}"
    if not lo <= code <= hi:
        return Result(False, f"{url} répond {code} au lieu de {want}", ms, address)
    if unknown_cert:
        return Result(True, f"{url} répond {code} en {ms} ms, certificat non reconnu", ms, address)
    return Result(True, f"{url} répond {code} en {ms} ms", ms, address)


async def dns(name: str, expect: str | None, timeout: float) -> Result:
    start = time.monotonic()
    try:
        addrs = await resolve(name, timeout)
    except CheckProblem as e:
        return Result(False, str(e))
    ms = round((time.monotonic() - start) * 1000)
    shown = " ".join(addrs[:6]) + ("…" if len(addrs) > 6 else "")
    if expect:
        want = str(ipaddress.ip_address(expect))
        if want in addrs:
            return Result(True, f"{name} pointe bien vers {want}", ms)
        return Result(False, f"{name} pointe vers {shown}, pas vers {want}", ms)
    return Result(True, f"{name} est résolu en {shown}", ms)


async def run(cfg: CheckConfig, nets: list[Network], timeout: float) -> Result:
    """Lance une vérification. Une cible refusée donne un résultat rouge avec la raison, sans
    qu'aucun paquet ne parte vers elle."""
    async with _slot():
        try:
            if cfg.kind == "dns":
                return await dns(cfg.target, cfg.expect, timeout)
            host = parse_url(cfg.target)[1] if cfg.kind == "http" else cfg.target
            address = await safe_address(host, nets, timeout)
            if cfg.kind == "ping":
                return await ping(address, timeout)
            if cfg.kind == "tcp":
                return await tcp(address, cfg.port or 0, timeout)
            return await http(cfg.target, address, cfg.expect, timeout)
        except CheckProblem as e:
            return Result(False, str(e))
