"""Contrôles d'un plan de re-IP, avec le module ipaddress de la bibliothèque standard."""

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network, ip_address, ip_network


@dataclass(frozen=True)
class Subnet:
    label: str
    old_cidr: str
    new_cidr: str
    new_gateway: str | None = None


@dataclass(frozen=True)
class Mapping:
    hostname: str
    old_ip: str
    new_ip: str
    subnet: Subnet


def _addr(value: str) -> IPv4Address | None:
    try:
        a = ip_address(value.strip())
    except ValueError:
        return None
    return a if isinstance(a, IPv4Address) else None


def _net(value: str) -> IPv4Network:
    return ip_network(value, strict=True)  # type: ignore[return-value]


def check_mapping(m: Mapping, others: list[Mapping]) -> list[str]:
    """Retourne la liste des anomalies d'une ligne, vide si tout est conforme."""
    issues: list[str] = []
    old, new = _addr(m.old_ip), _addr(m.new_ip)

    if old is None:
        issues.append("ancienne IP invalide")
    elif old not in _net(m.subnet.old_cidr):
        issues.append(f"ancienne IP hors {m.subnet.old_cidr}")

    if new is None:
        issues.append("nouvelle IP invalide")
        return issues

    net = _net(m.subnet.new_cidr)
    if new not in net:
        issues.append(f"hors du plan {m.subnet.new_cidr}")
    elif net.prefixlen < 31 and new in (net.network_address, net.broadcast_address):
        issues.append("adresse réseau ou broadcast")
    if m.subnet.new_gateway and new == _addr(m.subnet.new_gateway):
        issues.append("identique à la passerelle")

    dups = sorted(o.hostname for o in others if o is not m and _addr(o.new_ip) == new)
    if dups:
        issues.append("doublon avec " + ", ".join(dups))
    return issues


def overlapping_plans(subnets: list[Subnet]) -> list[tuple[str, str]]:
    """Paires de plans dont les nouveaux sous-réseaux se chevauchent."""
    pairs = []
    for i, a in enumerate(subnets):
        for b in subnets[i + 1 :]:
            if _net(a.new_cidr).overlaps(_net(b.new_cidr)):
                pairs.append((a.label, b.label))
    return pairs
