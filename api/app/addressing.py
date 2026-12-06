"""Contrôles d'un plan de re-IP, avec le module ipaddress de la bibliothèque standard."""

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network, ip_address, ip_network


@dataclass(frozen=True)
class Subnet:
    label: str
    old_cidr: str | None  # vide pour un sous-réseau créé de toutes pièces (segmentation)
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

    if not m.old_ip.strip() and m.subnet.old_cidr is None:
        pass  # nouvel équipement, pas d'ancienne adresse
    elif old is None:
        issues.append("ancienne IP invalide")
    elif m.subnet.old_cidr and old not in _net(m.subnet.old_cidr):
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


def plan_problems(old_cidr: str | None, new_cidr: str, gateway: str | None) -> list[str]:
    """Vérifie la saisie d'un plan : réseaux IPv4 écrits proprement, passerelle dans le nouveau réseau."""
    problems = []
    nets = {}
    for name, value in (("ancien réseau", old_cidr), ("nouveau réseau", new_cidr)):
        if not value:
            continue
        try:
            net = ip_network(value.strip(), strict=True)
        except ValueError:
            try:
                fixed = ip_network(value.strip(), strict=False)
                problems.append(f"{name} : {value} n'est pas l'adresse du réseau, vouliez-vous dire {fixed} ?")
            except ValueError:
                problems.append(f"{name} : {value} n'est pas un réseau valide (ex. 10.20.30.0/24)")
            continue
        if not isinstance(net, IPv4Network):
            problems.append(f"{name} : seul l'IPv4 est pris en charge pour l'instant")
            continue
        nets[name] = net
    if gateway:
        gw = _addr(gateway)
        if gw is None:
            problems.append(f"passerelle : {gateway} n'est pas une adresse IPv4")
        elif "nouveau réseau" in nets and gw not in nets["nouveau réseau"]:
            problems.append(f"passerelle : {gateway} est hors de {nets['nouveau réseau']}")
    return problems
