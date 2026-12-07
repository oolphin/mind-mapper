"""Analyse d'un document lu : type d'intervention probable, arbre de tâches, check-lists, adressage.

Le résultat est un brouillon au format d'export de Mind Mapper (« mind-mapper-projet »), que
l'utilisateur relit et corrige avant de créer l'intervention par l'import habituel. Rien n'est
écrit en base ici.

Règles de lecture, dans les grandes lignes :
- les titres deviennent des phases (premier niveau) puis des tâches, les listes des sous-tâches ;
- une case à cocher, ou un élément placé sous un titre « Check-list », « Contrôles »...,
  devient un point de check-list de la tâche au-dessus ;
- un tableau est reconnu à ses en-têtes : liste de tâches (tâche, phase, responsable, date,
  statut...), plan d'adressage (équipement, ancienne et nouvelle IP...) ou liste de réseaux ;
- le type d'intervention est déduit du vocabulaire (VLAN, firewall, messagerie, déménagement...).
  La carte de départ de ce type peut compléter ce que le document ne couvre pas.
"""

import ipaddress
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePath
from typing import Any

from .readers import Block, Document

MAX_NODES = 3000
MAX_TITLE = 200
MAX_DESC = 4000


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.replace("’", "'")).strip()


# --- Détection du type d'intervention ------------------------------------------------------

# Mots et expressions (sans accents, en minuscules) ; le poids double pour les plus parlants.
# fmt: off
KEYWORDS: dict[str, dict[str, int]] = {
    "reip": {
        "re-ip": 3, "reip": 3, "readressage": 3, "re-adressage": 3, "nouvelle ip": 3, "ancienne ip": 3,
        "nouvelle adresse": 2, "ancienne adresse": 2, "ip cible": 2, "plan d'adressage": 2, "adressage": 1,
        "changement d'adresse": 2, "masque": 1, "dhcp": 1, "bail": 1, "reservation": 1,
    },
    "segmentation": {
        "segmentation": 3, "segmenter": 3, "vlan": 2, "zone": 1, "zones": 1, "dmz": 2, "acl": 2,
        "matrice des flux": 2, "micro-segmentation": 3, "inter-vlan": 2, "cloisonnement": 3, "filtrage": 1,
        "802.1q": 2, "trunk": 1,
    },
    "serveurs": {
        "serveur": 1, "serveurs": 1, "vm": 1, "machine virtuelle": 2, "vmware": 2, "vcenter": 2, "esxi": 2,
        "hyper-v": 2, "proxmox": 2, "p2v": 3, "v2v": 3, "vmotion": 2, "datacenter": 1, "stockage": 1, "san": 1,
        "sauvegarde": 1, "veeam": 2, "cluster": 1, "migration de serveurs": 3, "windows server": 2, "linux": 1,
    },
    "reseau": {
        "switch": 2, "switchs": 2, "commutateur": 2, "routeur": 2, "routeurs": 2, "coeur de reseau": 3,
        "ospf": 2, "bgp": 2, "spanning": 2, "stp": 1, "lacp": 2, "cablage": 2, "jarretiere": 2, "baie": 1,
        "fibre": 1, "uplink": 2, "stack": 1, "lan": 1, "wan": 1, "mpls": 2, "sd-wan": 2,
    },
    "securite": {
        "firewall": 2, "pare-feu": 2, "fortigate": 3, "palo alto": 3, "pfsense": 3, "stormshield": 3,
        "checkpoint": 2, "vpn": 2, "ipsec": 2, "nat": 1, "regles de filtrage": 2, "politique de securite": 2,
        "ids": 1, "ips": 1, "proxy": 1, "waf": 2, "mfa": 1, "durcissement": 2,
    },
    "wifi": {
        "wifi": 3, "wi-fi": 3, "borne": 2, "bornes": 2, "ssid": 3, "point d'acces": 2, "controleur wifi": 3,
        "couverture radio": 3, "itinerance": 2, "802.1x": 1, "radius": 1, "wpa": 2, "access point": 2,
    },
    "postes": {
        "poste de travail": 3, "postes de travail": 3, "postes": 1, "poste": 1, "master": 2, "masterisation": 3,
        "intune": 3, "sccm": 3, "mdt": 2, "windows 11": 2, "windows 10": 1, "profil utilisateur": 2,
        "deploiement des postes": 3, "pc portable": 2, "laptop": 2, "imprimante": 1, "imprimantes": 1,
    },
    "site": {
        "demenagement": 3, "demenager": 3, "nouveau site": 3, "nouveaux locaux": 3, "transport": 2,
        "demontage": 2, "remontage": 2, "salle serveur": 2, "local technique": 2, "operateur": 1,
        "lien operateur": 2, "implantation": 2, "visite technique": 2,
    },
    "societe": {
        "fusion": 3, "rachat": 3, "acquisition": 2, "carve-out": 3, "scission": 3, "migration de tenant": 3,
        "tenant": 2, "messagerie": 2, "exchange": 2, "microsoft 365": 2, "m365": 2, "office 365": 2,
        "active directory": 2, "annuaire": 2, "domaine": 1, "approbation": 1, "applications metier": 2,
        "erp": 2, "licences": 1, "changement de si": 3, "migration du si": 3, "filiale": 2,
    },
}
# Les mêmes indices pour un document rédigé en anglais.
KEYWORDS_EN: dict[str, dict[str, int]] = {
    "reip": {"re-addressing": 3, "readdressing": 3, "new ip": 3, "old ip": 3, "new address": 2, "ip plan": 2,
             "addressing plan": 2, "ip change": 2, "subnet mask": 1, "lease": 1},
    "segmentation": {"segmentation": 3, "microsegmentation": 3, "flow matrix": 2, "inter-vlan": 2, "filtering": 1,
                     "isolation": 2, "trust zone": 2},
    "serveurs": {"server": 1, "servers": 1, "virtual machine": 2, "server migration": 3, "storage": 1, "backup": 1},
    "reseau": {"switches": 2, "router": 2, "routers": 2, "core network": 3, "network core": 3, "cabling": 2,
               "patch cable": 2, "rack": 1},
    "securite": {"firewall rules": 2, "security policy": 2, "hardening": 2},
    "wifi": {"access points": 2, "wireless": 2, "wlan": 2, "roaming": 2, "site survey": 2, "radio coverage": 3},
    "postes": {"workstation": 3, "workstations": 3, "desktop": 1, "desktops": 1, "laptops": 2, "user profile": 2,
               "golden image": 3, "printer": 1, "printers": 1},
    "site": {"relocation": 3, "move": 1, "office move": 3, "new site": 3, "new premises": 3, "server room": 2,
             "carrier": 1, "dismantling": 2},
    "societe": {"merger": 3, "takeover": 3, "tenant migration": 3, "email": 1, "mailbox": 2, "directory": 1,
                "business applications": 2, "subsidiary": 2, "it migration": 3},
}
for _k, _words in KEYWORDS_EN.items():
    for _w, _p in _words.items():
        KEYWORDS[_k].setdefault(_w, _p)
# fmt: on
_KEY_RX: dict[str, list[tuple[re.Pattern, int]]] = {}


def _rx(word: str) -> re.Pattern:
    return re.compile(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])")


def _keywords_for(kind_key: str, label: str) -> list[tuple[re.Pattern, int]]:
    if kind_key in KEYWORDS:
        if kind_key not in _KEY_RX:
            _KEY_RX[kind_key] = [(_rx(w), p) for w, p in KEYWORDS[kind_key].items()]
        return _KEY_RX[kind_key]
    # Type créé par l'administrateur : on se sert des mots de son libellé.
    words = {w for w in re.findall(r"[a-z0-9][a-z0-9-]{3,}", norm(label))} - {"migration", "autre", "avec", "pour"}
    return [(_rx(w), 2) for w in words]


def detect_kind(text: str, kinds: list[tuple[str, str]], hints: Counter) -> list[dict[str, Any]]:
    """Classe les types d'intervention par score (du plus probable au moins probable)."""
    t = norm(text)
    ranking = []
    for key, label in kinds:
        score = sum(len(rx.findall(t)) * p for rx, p in _keywords_for(key, label)) + hints.get(key, 0)
        ranking.append({"key": key, "label": label, "score": score})
    ranking.sort(key=lambda r: -r["score"])
    return ranking


def choose_kind(ranking: list[dict[str, Any]], kinds: list[tuple[str, str]]) -> str:
    keys = [k for k, _ in kinds]
    fallback = "mixte" if "mixte" in keys else keys[0]
    if not ranking or ranking[0]["score"] < 4:
        return fallback
    top = ranking[0]
    # Plusieurs domaines à égalité ou presque : soit une migration de société, soit un projet mixte.
    close = [r for r in ranking[1:4] if r["score"] >= 0.8 * top["score"] and r["key"] != "mixte"]
    if len(close) >= 2 and top["key"] not in ("societe", "site"):
        return "societe" if "societe" in keys and any(r["key"] == "societe" for r in ranking[:4]) else fallback
    return top["key"]


# --- Construction de l'arbre ---------------------------------------------------------------


@dataclass
class Node:
    title: str
    level: int
    kind: str = "tache"
    description: list[str] = field(default_factory=list)
    children: list["Node"] = field(default_factory=list)
    checklist: list[tuple[str, bool, bool]] = field(default_factory=list)  # libellé, bloquant, fait
    key: bool = False
    status: str = "a_faire"
    due: datetime | None = None
    people: list[str] = field(default_factory=list)
    is_checklist_box: bool = False  # titre « Check-list » : ses éléments vont à la tâche parente
    ext_id: str | None = None
    from_template: bool = False  # proposé par la carte de départ du type, pas lu dans le document
    depends: list[str] = field(default_factory=list)


_CHECKLIST_HEADING = re.compile(
    r"^(check[- ]?lists?|liste de (controle|verification)s?|points? de controle|controles?|verifications?|"
    r"a verifier|tests? a realiser|criteres? (de validation|d'acceptation)|recette|pre-?requis)\b"
)
_KEY_MARK = re.compile(
    r"(\(!\)|\[!\]|!{1,3}$|\b(critiques?|bloquante?s?|imperati(f|ve)s?|obligatoires?|points? cles?|"
    r"go ?/ ?no ?go|no go|urgente?s?)\b)"
)
_MILESTONE = re.compile(r"\b(jalon|go ?/ ?no ?go|milestone|point de decision|mise en production|bascule finale)\b")
_DONE_MARK = re.compile(r"^(✓|✔|✅|\[fait\]|\(fait\)|fait\s*:)\s*", re.I)
_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})\b|\b(\d{4})-(\d{2})-(\d{2})\b")
_OWNER = re.compile(
    r"(?:\(|\s[-–—]\s|^|\s)(?:resp(?:onsable)?\.?|qui|pilote|assigne(?:e)? a|intervenant)\s*[:=]\s*"
    r"([^\n();,]{2,60}?)\s*(?:\)|$|;|,)",
    re.I,
)
_AT_PERSON = re.compile(r"(?<![\w.])@([A-ZÉÈÀÂÎÔÛÇ][\wéèêàâîôûç'-]+(?:[ .][A-ZÉÈÀÂÎÔÛÇ][\wéèêàâîôûç'-]+)?)")


def _parse_date(s: str) -> datetime | None:
    s = s.strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s[:19])
    except ValueError:
        pass
    m = _DATE.search(s)
    if not m:
        return None
    try:
        if m.group(4):
            return datetime(int(m.group(4)), int(m.group(5)), int(m.group(6)))
        y = int(m.group(3))
        y = y + 2000 if y < 100 else y
        return datetime(y, int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _clean_title(text: str) -> tuple[str, bool, str, list[str], datetime | None]:
    """Titre nettoyé, point clé, statut, personnes citées et échéance trouvés dans le texte."""
    t = re.sub(r"\s+", " ", text).strip()
    n = norm(t)
    key = bool(_KEY_MARK.search(n))
    status = "a_faire"
    if _DONE_MARK.match(t):
        status, t = "termine", _DONE_MARK.sub("", t)
    people = [m.group(1).strip() for m in _OWNER.finditer(t)]
    people += [m.group(1).replace(".", " ").strip() for m in _AT_PERSON.finditer(t)]
    t = _OWNER.sub(" ", t)
    t = _AT_PERSON.sub(" ", t)
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s*(\(!\)|\[!\])\s*", " ", t).strip(" -–—:;")
    if t.isupper() and len(t) >= 6 and " " not in t.strip() or (t.isupper() and len(t.split()) >= 3):
        t = t[0] + t[1:].lower()  # « PRÉPARATION » → « Préparation »
    due = None
    if m := _DATE.search(t):
        due = _parse_date(m.group(0))
    return t.strip() or text.strip()[:MAX_TITLE], key, status, people, due


def _new_node(text: str, level: int) -> Node:
    title, key, status, people, due = _clean_title(text)
    node = Node(title=title, level=level, key=key, status=status, people=people, due=due)
    if len(title) > MAX_TITLE:
        node.title = title[: MAX_TITLE - 1].rstrip() + "…"
        node.description.append(title)
    nt = norm(title)
    if _MILESTONE.search(nt):
        node.kind = "jalon"
    if _CHECKLIST_HEADING.match(nt):
        node.is_checklist_box = True
    return node


class TreeBuilder:
    """Empile titres et éléments de liste pour en faire un arbre."""

    def __init__(self) -> None:
        self.roots: list[Node] = []
        self.stack: list[Node] = []
        self.heading_level = 0  # niveau du dernier titre, pour placer les listes dessous
        self.real_level = 0  # niveau du dernier vrai titre (hors « Titre : »)
        self.loose: Node | None = None

    def _attach(self, node: Node) -> None:
        while self.stack and self.stack[-1].level >= node.level:
            self.stack.pop()
        (self.stack[-1].children if self.stack else self.roots).append(node)
        self.stack.append(node)

    def _owner(self, level: int) -> Node:
        while self.stack and self.stack[-1].level >= level:
            self.stack.pop()
        if self.stack:
            return self.stack[-1]
        if self.loose is None:
            self.loose = Node(title="Points à vérifier", level=0, kind="phase")
            self.roots.append(self.loose)
        return self.loose

    def heading(self, text: str, level: int) -> None:
        if level <= 0:  # « Titre : » sans niveau : sous le dernier vrai titre
            level = self.real_level + 1
        else:
            self.real_level = level
        self.heading_level = level
        while self.stack and self.stack[-1].level % 10:  # un titre referme les listes en cours
            self.stack.pop()
        self._attach(_new_node(text, level * 10))

    def item(self, text: str, depth: int, checked: bool | None) -> None:
        level = self.heading_level * 10 + 1 + depth
        owner_box = self._owner(level) if self.stack or checked is not None else None
        if checked is not None or (owner_box is not None and owner_box.is_checklist_box):
            target = owner_box
            label, key, _status, _people, _due = _clean_title(text)
            target.checklist.append((label[:300], key, bool(checked)))
            return
        self._attach(_new_node(text, level))

    def para(self, text: str) -> None:
        if self.stack:
            self.stack[-1].description.append(text)

    def finish(self) -> list[Node]:
        out: list[Node] = []
        for r in self.roots:
            out.extend(_fold_checklist_boxes(r, None))
        return out


def _fold_checklist_boxes(node: Node, parent: Node | None) -> list[Node]:
    """Un titre « Check-list » sous une tâche disparaît : ses points et ses enfants vont à la tâche."""
    kids: list[Node] = []
    for c in node.children:
        kids.extend(_fold_checklist_boxes(c, node))
    node.children = kids
    if node.is_checklist_box and parent is not None:
        parent.checklist.extend(node.checklist)
        for c in node.children:  # éléments de liste sous le titre : des points, eux aussi
            parent.checklist.append((c.title[:300], c.key, c.status == "termine"))
            parent.checklist.extend(c.checklist)
        return []
    return [node]


# --- Tableaux -----------------------------------------------------------------------------

# Ordre important : la première règle qui correspond l'emporte.
_OLD = r"(?=.*\b(ancien|ancienne|actuel|actuelle|source|avant|origine|d'origine|existante?|old|courante?)\b)"
_NEW = r"(?=.*\b(nouveau|nouvelle|cible|futur|future|apres|destination|new|finale?)\b)"
_IPW = r"(?=.*(\bip\b|\bipv4\b|\badresse\b|@ ?ip))"
_NETW = r"(?=.*\b(reseau|sous-reseau|subnet|plage|cidr|network|prefixe)\b)"
COLUMN_RULES: list[tuple[str, str]] = [
    ("old_net", "^" + _OLD + _NETW),
    ("new_net", "^" + _NEW + _NETW),
    ("old_ip", "^" + _OLD + _IPW),
    ("new_ip", "^" + _NEW + _IPW),
    ("old_vlan", "^" + _OLD + r"(?=.*\bvlan\b)"),
    ("new_vlan", "^" + _NEW + r"(?=.*\bvlan\b)"),
    ("ip", r"^(adresse )?ip( v4)?$|^ipv4$|^adresse$|^@ ?ip$|^adresse ip v4$"),
    ("net", r"^(reseau|sous-reseau|subnet|cidr|plage( ip)?|network|prefixe)$"),
    ("vlan", r"^vlan( id)?$|^id vlan$|^n(°|o) vlan$"),
    ("mask", r"^(masque|netmask|mask)"),
    ("gateway", r"^(passerelle|gateway|gw)\b|^nouvelle passerelle"),
    (
        "host",
        r"^(nom|hostname|host|equipement|machine|device|asset|nom (dns|d'hote|de l'equipement|machine)|"
        r"serveur|materiel)$",
    ),
    ("vendor", r"^(marque|constructeur|fabricant|vendor|editeur)$"),
    ("model", r"^(modele|model|reference materiel)$"),
    ("serial", r"^(n(°|o)? ?de serie|numero de serie|serie|serial|s/?n)$"),
    ("location", r"^(site|emplacement|localisation|baie|salle|batiment|local|lieu)$"),
    ("level", r"^(niveau|niveau hierarchique|outline level|indentation|wbs level)$"),
    ("id", r"^(id|n°|no|num|numero|ref|reference|#|wbs|code|repere)$"),
    ("depends", r"^(depend de|dependances?|predecesseurs?|prerequis|apres)$"),
    (
        "checklist",
        r"^(check[- ]?lists?|controles?|verifications?|points? de controle|criteres?( de validation)?|"
        r"tests?)$",
    ),
    (
        "task",
        r"^(taches?|actions?|activites?|operations?|travaux|nom de la tache|intitule|libelle|titre|etapes? "
        r"detaillees?|sous[- ]taches?|todo|a faire|task|description de la tache)$",
    ),
    ("phase", r"^(phases?|lots?|etapes?|groupe|domaine|section|chantier|workstream|vague|categorie|jalon)$"),
    (
        "owner",
        r"^(responsables?|qui|intervenants?|assigne(e)?( a)?|porteur|pilote|owner|ressources?|executant|"
        r"technicien|equipe|nom de la ressource|noms des ressources)$",
    ),
    (
        "due",
        r"^(date|echeance|deadline|date prevue|date de fin|fin|debut|date de debut|planifie|quand|"
        r"date d'intervention|jour|date limite)$",
    ),
    ("status", r"^(statut|etat|avancement|status|% acheve|pourcentage|realise)$"),
    ("key", r"^(critique|criticite|priorite|point cle|bloquant|importance|risque)$"),
    ("type", r"^(type|categorie|role|type d'equipement|famille)$"),
    ("notes", r"^(commentaires?|remarques?|notes?|details?|description|observations?|precisions?)$"),
]
_COLUMN_RX = [(f, re.compile(rx)) for f, rx in COLUMN_RULES]


def column_field(header: str) -> str | None:
    h = norm(header).strip(" :*")
    h = re.sub(r"\s*\(.*?\)\s*", " ", h).strip()
    for f, rx in _COLUMN_RX:
        if rx.search(h):
            return f
    return None


def _header_row(rows: list[list[str]]) -> tuple[int, dict[str, int]] | None:
    """Ligne d'en-têtes : la première, parmi les dix premières, dont au moins deux colonnes sont reconnues."""
    best = None
    for i, row in enumerate(rows[:10]):
        cols: dict[str, int] = {}
        for j, c in enumerate(row):
            f = column_field(c) if c else None
            if f and f not in cols:
                cols[f] = j
        if len(cols) >= 2 and (best is None or len(cols) > len(best[1])):
            best = (i, cols)
            if len(cols) >= 3:
                break
    return best


def _ip(v: str) -> str | None:
    v = v.strip().split("/")[0].strip()
    try:
        return str(ipaddress.IPv4Address(v))
    except ValueError:
        try:
            return str(ipaddress.ip_address(v))
        except ValueError:
            return None


def _net(v: str, mask: str = "") -> str | None:
    v = v.strip()
    if not v:
        return None
    if mask and "/" not in v:
        v = f"{v}/{mask.strip().lstrip('/')}"
    try:
        return str(ipaddress.ip_network(v, strict=False))
    except ValueError:
        return None


def _vlan(v: str) -> int | None:
    m = re.search(r"\d{1,4}", v or "")
    return int(m.group(0)) if m and 1 <= int(m.group(0)) <= 4094 else None


_ASSET_HINTS = [
    ("firewall", r"firewall|pare-feu|\bfw\b|^fw|fortigate|pfsense|stormshield|palo"),
    ("borne_wifi", r"borne|wifi|\bap\b|^ap[-_0-9]|access point"),
    ("routeur", r"routeur|router|\brtr?\b|^rtr?[-_0-9]"),
    ("switch", r"switch|commutateur|\bsw\b|^sw[-_0-9]|core|stack"),
    ("imprimante", r"imprimante|printer|copieur|\bimp\b|^imp[-_0-9]|^prn"),
    ("poste", r"\bposte\b|\bpc\b|^pc[-_0-9]|laptop|portable|desktop|^wks|^lt[-_0-9]"),
    ("serveur", r"serveur|server|\bsrv\b|^srv|\bvm\b|^vm[-_0-9]|esx|hyper-?v|\bdc\b|^dc[-_0-9]|nas"),
]


def _asset_kind(*texts: str) -> str:
    t = " ".join(norm(x) for x in texts if x)
    for kind, rx in _ASSET_HINTS:
        if re.search(rx, t):
            return kind
    return "autre"


_STATUS_VALUES = [
    ("termine", r"^(fait|termine|terminee|ok|done|clos|close|valide|realise|100 ?%|oui|x|✓|✔)$"),
    ("en_cours", r"^(en cours|wip|commence|demarre|in progress|\d{1,2} ?%)$"),
    ("bloque", r"^(bloque|bloquee|ko|en attente|suspendu|blocked|probleme)$"),
]
_TRUTHY = re.compile(r"^(oui|x|yes|vrai|true|1|critique|haute|elevee?|bloquant|p1|p0|majeur|forte|importante?|!+)$")


def _status(v: str) -> str:
    n = norm(v)
    for st, rx in _STATUS_VALUES:
        if re.match(rx, n):
            return st
    return "a_faire"


def _split_people(v: str) -> list[str]:
    return [p.strip() for p in re.split(r"[,;/&\n]| et ", v) if p.strip() and len(p.strip()) <= 120]


def _split_items(v: str) -> list[str]:
    parts = re.split(r"\n|;|•|\s-\s(?=[A-ZÉÈ])", v)
    return [re.sub(r"^[-*•☐☑\[\] xX]{0,4}\s*", "", p).strip() for p in parts if p.strip()]


@dataclass
class Draft:
    """Ce que l'analyse a trouvé, avant mise au format d'export."""

    phases: list[Node] = field(default_factory=list)
    plans: list[dict[str, Any]] = field(default_factory=list)
    assets: list[dict[str, Any]] = field(default_factory=list)
    mappings: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    hints: Counter = field(default_factory=Counter)
    tables: list[dict[str, Any]] = field(default_factory=list)
    title: str | None = None  # titre trouvé au-dessus d'un tableau


def _table(block: Block, draft: Draft, default_phase: str) -> None:
    rows = block.rows
    where = f"feuille « {block.name} »" if block.name else "tableau"
    found = _header_row(rows)
    if found is None:
        _table_fallback(block, draft, default_phase, where)
        return
    hi, cols = found
    # Une ligne seule au-dessus des en-têtes (« Planning de la re-IP du siège ») sert de titre.
    for r in rows[:hi]:
        filled = [c for c in r if c.strip()]
        if len(filled) == 1 and len(filled[0]) >= 4 and draft.title is None:
            draft.title = filled[0].strip()[:200]
            break
    if "task" not in cols and "notes" in cols and any(f in cols for f in ("owner", "due", "status", "phase")):
        cols["task"] = cols.pop("notes")  # « Description » + « Responsable » : la description est la tâche
    data = rows[hi + 1 :]
    get = lambda r, f: r[cols[f]].strip() if f in cols and cols[f] < len(r) else ""  # noqa: E731
    has_ip = any(f in cols for f in ("old_ip", "new_ip", "ip"))
    if has_ip and ("host" in cols or "type" in cols or "location" in cols or {"old_ip", "new_ip"} <= set(cols)):
        _address_table(data, cols, get, draft, where)
    elif any(f in cols for f in ("net", "new_net", "old_net")) and "task" not in cols:
        _network_table(data, cols, get, draft, where)
    elif "task" in cols or ("phase" in cols and ("owner" in cols or "due" in cols or "status" in cols)):
        _task_table(data, cols, get, draft, block.name or default_phase, where)
    else:
        _table_fallback(block, draft, default_phase, where)


def _table_fallback(block: Block, draft: Draft, default_phase: str, where: str) -> None:
    """Tableau sans en-têtes reconnus : chaque ligne devient une tâche (première colonne remplie)."""
    rows = [r for r in block.rows if any(r)]
    if len(rows) < 2:
        return
    if all(len([c for c in r if c]) == 2 for r in rows[:5]) and len(rows) <= 15:
        # Petit tableau « clé : valeur » (page de garde) : rien à en faire pour la carte.
        draft.tables.append({"name": where, "kind": "ignoré", "rows": len(rows)})
        return
    phase = Node(title=(block.name or default_phase)[:MAX_TITLE], level=0, kind="phase")
    for r in rows[1:]:
        first = next((c for c in r if c), "")
        if first:
            n = _new_node(first, 1)
            rest = [c for c in r if c and c != first]
            if rest:
                n.description.append(" · ".join(rest))
            phase.children.append(n)
    if phase.children:
        draft.phases.append(phase)
        draft.tables.append({"name": where, "kind": "tâches (colonnes non reconnues)", "rows": len(phase.children)})
        draft.notes.append(f"{where} : colonnes non reconnues, chaque ligne a été reprise comme une tâche")


def _task_table(data, cols, get, draft: Draft, phase_name: str, where: str) -> None:
    phases: dict[str, Node] = {}
    order: list[Node] = []
    current_phase = ""
    stack: list[Node] = []  # pour les colonnes « niveau » et les identifiants 1.2.3
    count = 0
    for r in data:
        title = get(r, "task")
        ph = get(r, "phase")
        if ph:
            current_phase = ph
        if not title:
            if ph and "task" in cols:
                continue  # ligne qui ne porte que le nom de la phase
            if not ph:
                continue
            title = ph
        name = current_phase or phase_name
        if name not in phases:
            phases[name] = Node(title=name[:MAX_TITLE], level=0, kind="phase")
            order.append(phases[name])
            stack = []
        node = _new_node(title, 1)
        if s := get(r, "status"):
            node.status = _status(s)
        if k := get(r, "key"):
            node.key = node.key or bool(_TRUTHY.match(norm(k)))
        if d := get(r, "due"):
            node.due = _parse_date(d) or node.due
        if o := get(r, "owner"):
            node.people += _split_people(o)
        if c := get(r, "checklist"):
            node.checklist += [(x[:300], bool(_KEY_MARK.search(norm(x))), False) for x in _split_items(c)]
        if n := get(r, "notes"):
            node.description.append(n)
        ext = get(r, "id")
        if ext:
            node.ext_id = ext
        if dep := get(r, "depends"):
            node.depends = [d for d in re.split(r"[,;\s]+", dep) if d]
        # Hiérarchie : colonne « niveau », sinon identifiant de la forme 1.2.3
        depth = None
        if lv := get(r, "level"):
            depth = int(lv) if lv.isdigit() else None
        elif ext and re.fullmatch(r"\d+(\.\d+)+", ext):
            depth = ext.count(".") + 1
        if depth is not None and depth >= 1:
            node.level = depth
            while stack and stack[-1].level >= depth:
                stack.pop()
            (stack[-1].children if stack else phases[name].children).append(node)
            stack.append(node)
        else:
            phases[name].children.append(node)
        count += 1
    for n in order:
        _lift_phase_summaries(n)
    draft.phases.extend(order)
    draft.tables.append({"name": where, "kind": "tâches", "rows": count})


def _lift_phase_summaries(phase: Node) -> None:
    """Export de planning (MS Project...) : une seule tâche récapitulative de niveau 1 qui contient tout."""
    if len(phase.children) == 1 and phase.children[0].children and phase.children[0].level == 1:
        only = phase.children[0]
        if norm(only.title) == norm(phase.title):
            phase.children = only.children


def _address_table(data, cols, get, draft: Draft, where: str) -> None:
    plans: dict[str, dict[str, Any]] = {}
    count = skipped = guessed = 0
    for r in data:
        host = get(r, "host") or get(r, "location")
        old_ip = _ip(get(r, "old_ip")) if "old_ip" in cols else None
        new_ip = _ip(get(r, "new_ip")) if "new_ip" in cols else None
        if "ip" in cols:
            single = _ip(get(r, "ip"))
            if "new_ip" in cols:
                old_ip = old_ip or single
            else:
                new_ip = new_ip or single
        if not host and not (old_ip or new_ip):
            continue
        if not host:
            host = new_ip or old_ip or "?"
        asset = {
            "ref": f"a{len(draft.assets) + 1}",
            "hostname": host[:120],
            "kind": _asset_kind(get(r, "type"), host),
            "vendor": get(r, "vendor")[:80] or None,
            "model": get(r, "model")[:80] or None,
            "serial": get(r, "serial")[:80] or None,
            "location": get(r, "location")[:160] or None,
        }
        draft.assets.append(asset)
        count += 1
        if not new_ip:
            skipped += 1
            continue
        mask = get(r, "mask")
        net = _net(get(r, "new_net") or get(r, "net"), mask) if any(c in cols for c in ("new_net", "net")) else None
        if net is None:
            net = _net(new_ip, mask or "24")
            guessed += 0 if mask else 1
        if net is None or ipaddress.ip_address(new_ip) not in ipaddress.ip_network(net):
            net = str(ipaddress.ip_network(f"{new_ip}/24", strict=False))
            guessed += 1
        vlan = _vlan(get(r, "new_vlan") or get(r, "vlan"))
        if net not in plans:
            old_net = _net(get(r, "old_net"), mask) if "old_net" in cols else None
            if old_net is None and old_ip:
                old_net = str(ipaddress.ip_network(f"{old_ip}/24", strict=False))
            gw = _ip(get(r, "gateway"))
            plans[net] = {
                "ref": f"p{len(draft.plans) + len(plans) + 1}",
                "label": (f"VLAN {vlan} · {net}" if vlan else net)[:120],
                "old_cidr": old_net,
                "new_cidr": net,
                "old_vlan": _vlan(get(r, "old_vlan")),
                "new_vlan": vlan,
                "new_gateway": gw if gw and ipaddress.ip_address(gw) in ipaddress.ip_network(net) else None,
            }
        draft.mappings.append({"asset": asset["ref"], "plan": plans[net]["ref"], "old_ip": old_ip, "new_ip": new_ip})
    draft.plans.extend(plans.values())
    draft.tables.append({"name": where, "kind": "plan d'adressage", "rows": count})
    if count:
        draft.hints["reip"] += 8 if any(m["old_ip"] for m in draft.mappings) else 3
        if any(p["new_vlan"] for p in plans.values()):
            draft.hints["segmentation"] += 3
    if skipped:
        draft.notes.append(f"{where} : {skipped} équipement(s) sans nouvelle adresse, gardé(s) dans l'inventaire")
    if guessed:
        draft.notes.append(f"{where} : réseau non précisé pour {guessed} ligne(s), un /24 a été supposé (à vérifier)")


def _network_table(data, cols, get, draft: Draft, where: str) -> None:
    count = 0
    for r in data:
        mask = get(r, "mask")
        new = _net(get(r, "new_net") or get(r, "net"), mask)
        if new is None:
            continue
        old = _net(get(r, "old_net"), mask) if "old_net" in cols else None
        vlan = _vlan(get(r, "new_vlan") or get(r, "vlan"))
        label = get(r, "host") or get(r, "notes") or get(r, "type") or get(r, "location")
        gw = _ip(get(r, "gateway"))
        draft.plans.append(
            {
                "ref": f"p{len(draft.plans) + 1}",
                "label": (label or (f"VLAN {vlan} · {new}" if vlan else new))[:120],
                "old_cidr": old,
                "new_cidr": new,
                "old_vlan": _vlan(get(r, "old_vlan")),
                "new_vlan": vlan,
                "new_gateway": gw if gw and ipaddress.ip_address(gw) in ipaddress.ip_network(new) else None,
            }
        )
        count += 1
    draft.tables.append({"name": where, "kind": "réseaux", "rows": count})
    if count:
        draft.hints["segmentation" if "vlan" in cols or "new_vlan" in cols else "reip"] += 4


# --- Assemblage ---------------------------------------------------------------------------


def _tree_from_blocks(blocks: list[Block]) -> list[Node]:
    tb = TreeBuilder()
    for b in blocks:
        if b.type == "heading":
            tb.heading(b.text, b.level)
        elif b.type == "item":
            tb.item(b.text, b.level, b.checked)
        elif b.type == "para":
            tb.para(b.text)
    return tb.finish()


def _title_from_roots(roots: list[Node], doc_title: str | None) -> tuple[str | None, list[Node]]:
    """Un seul titre de premier niveau qui coiffe tout le document : c'est le titre, pas une phase."""
    if len(roots) == 1 and len(roots[0].children) >= 2 and any(c.children for c in roots[0].children):
        return doc_title or roots[0].title, roots[0].children
    # Premier titre seul, sans rien dessous, suivi d'autres titres : c'est aussi le titre du document.
    first = roots[0] if roots else None
    if doc_title is None and len(roots) >= 2 and first and not first.children and not first.checklist:
        return first.title, roots[1:]
    return doc_title, roots


def _stems(title: str) -> set[str]:
    return {re.sub(r"(s|e|es)$", "", w) for w in re.findall(r"[a-z0-9]{4,}", norm(title))}


def similar(a: str, b: str) -> bool:
    """Deux intitulés disent la même chose (mêmes mots principaux, à l'ordre et au pluriel près)."""
    na, nb = norm(a), norm(b)
    if na == nb or (len(nb) >= 6 and nb in na) or (len(na) >= 6 and na in nb):
        return True
    sa, sb = _stems(a), _stems(b)
    return bool(sa and sb) and len(sa & sb) / min(len(sa), len(sb)) >= 0.6


def _merge_template(phases: list[Node], tree: list[tuple[str, list[tuple[str, bool]]]]) -> int:
    """Ajoute les phases et tâches de la carte de départ que le document ne couvre pas. Rend le nombre ajouté.

    Une phase du modèle absente du document se place avant la prochaine phase reconnue,
    ou à la fin s'il n'y en a plus (recette, clôture).
    """
    used: set[int] = set()
    matches: list[Node | None] = []
    for title, _tasks in tree:
        found = next((p for i, p in enumerate(phases) if i not in used and similar(p.title, title)), None)
        if found is not None:
            used.add(next(i for i, p in enumerate(phases) if p is found))
        matches.append(found)
    added = 0
    existing = [n.title for p in phases for n in _walk(p)]
    for i, (title, tasks) in enumerate(tree):
        missing = [(t, k) for t, k in tasks if not any(similar(e, t) for e in existing)]
        phase = matches[i]
        if phase is None:
            if tasks and not missing:
                continue  # tout ce que la phase prévoit est déjà ailleurs dans le document
            phase = Node(title=title, level=0, kind="phase", from_template=True)
            later = next((m for m in matches[i + 1 :] if m is not None), None)
            phases.insert(phases.index(later) if later is not None else len(phases), phase)
            added += 1
        for t, k in missing:
            phase.children.append(Node(title=t, level=1, key=k, from_template=True))
            added += 1
    return added


def _walk(node: Node):
    yield node
    for c in node.children:
        yield from _walk(c)


def _code_from(filename: str, title: str | None) -> str:
    base = PurePath(filename or "").stem or (title or "IMPORT")
    code = re.sub(r"[^A-Za-z0-9]+", "-", unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode())
    code = code.strip("-").upper()[:24]
    return code if len(code) >= 2 else "IMPORT"


def analyse(
    doc: Document,
    filename: str,
    kinds: list[tuple[str, str]],
    kind_trees: dict[str, list[tuple[str, list[tuple[str, bool]]]]],
    kind: str | None = None,
    complete: bool | None = None,
) -> dict[str, Any]:
    """Construit le brouillon d'intervention (format d'export) et le compte rendu de l'analyse."""
    draft = Draft()
    text_blocks = [b for b in doc.blocks if b.type != "table"]
    roots = _tree_from_blocks(text_blocks)
    title, phases = _title_from_roots(roots, doc.title)
    for p in phases:
        p.kind = "phase" if p.kind != "jalon" else "jalon"
    draft.phases.extend(phases)
    default_phase = PurePath(filename or "").stem or "Tâches"
    for b in doc.blocks:
        if b.type == "table":
            _table(b, draft, default_phase)

    # Mots pris en compte pour la détection : tout le texte et les cellules des tableaux.
    words: list[str] = []
    for b in doc.blocks:
        if b.type == "table":
            words.extend(" ".join(r) for r in b.rows[:2000])
        else:
            words.append((b.text + " ") * (3 if b.type == "heading" else 1))
    ranking = detect_kind(" \n".join(words) + " " + (title or "") + " " + filename, kinds, draft.hints)
    detected = choose_kind(ranking, kinds)
    chosen = kind if kind and kind in dict(kinds) else detected

    if draft.plans:
        # Une tâche relie la carte au plan d'adressage : un point de check-list par réseau.
        task = Node(title="Bascule du plan d'adressage importé", level=1, key=True)
        for pl in draft.plans:
            n_eq = sum(1 for m in draft.mappings if m["plan"] == pl["ref"])
            task.checklist.append((f"{pl['label']} : {n_eq} équipement(s) basculé(s) et testé(s)"[:300], False, False))
        target = next((p for p in draft.phases if similar(p.title, "Bascule") or similar(p.title, "Migration")), None)
        if target is None:
            draft.phases.append(Node(title="Adressage", level=0, kind="phase", children=[task]))
        else:
            target.children.append(task)

    tasks_from_doc = sum(1 for p in draft.phases for _ in _walk(p))
    added = 0
    # Par défaut, on ne complète que les documents qui décrivent peu de tâches.
    if complete is None:
        complete = tasks_from_doc < 15
    if complete and chosen in kind_trees:
        added = _merge_template(draft.phases, kind_trees[chosen])
    if not draft.phases:
        draft.notes.append("aucune structure trouvée dans le document")

    title = title or draft.title
    project_title = (title or PurePath(filename or "").stem or "Intervention importée").strip()[:200]
    if len(project_title) < 2:
        project_title = "Intervention importée"
    export, stats = _to_export(draft, project_title, _code_from(filename, title), chosen)
    stats.update(
        {
            "format": doc.format,
            "from_document": tasks_from_doc,
            "from_template": added,
            "completed": bool(complete),
            "tables": draft.tables,
        }
    )
    return {
        "draft": export,
        "analysis": {
            "detected_kind": detected,
            "kind": chosen,
            "ranking": [r for r in ranking if r["score"] > 0][:6],
            "notes": draft.notes,
            "stats": stats,
        },
    }


def _to_export(draft: Draft, title: str, code: str, kind: str) -> tuple[dict[str, Any], dict[str, Any]]:
    people: dict[str, dict[str, Any]] = {}

    def person(name: str) -> str | None:
        name = name.strip().strip("<>\"'")
        email = None
        if m := re.search(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", name):
            email = m.group(0).lower()
            name = name.replace(m.group(0), "").strip(" <>()\"',") or email.split("@")[0].replace(".", " ").title()
        if len(name) < 2 or len(name) > 120:
            return None
        key = email or norm(name)
        if key not in people:
            people[key] = {"ref": f"u{len(people) + 1}", "display_name": name, "email": email}
        return people[key]["ref"]

    nodes: list[dict[str, Any]] = []
    refs: dict[int, str] = {}
    ext_refs: dict[str, str] = {}
    truncated = False
    dates: list[datetime] = []
    checklist_count = 0

    def emit(n: Node, parent: str | None, pos: int, depth: int) -> None:
        nonlocal truncated, checklist_count
        if len(nodes) >= MAX_NODES:
            truncated = True
            return
        ref = f"n{len(nodes) + 1}"
        refs[id(n)] = ref
        if n.ext_id:
            ext_refs[n.ext_id] = ref
        assignees = []
        for i, p in enumerate(dict.fromkeys(n.people)):
            r = person(p)
            if r:
                assignees.append({"person": r, "is_lead": i == 0})
        if n.due:
            dates.append(n.due)
        desc = "\n\n".join(n.description).strip()[:MAX_DESC] or None
        checklist = [{"label": lbl, "is_blocking": blk, "is_done": done} for lbl, blk, done in n.checklist[:500]]
        checklist_count += len(checklist)
        nodes.append(
            {
                "ref": ref,
                "parent": parent,
                "position": pos,
                "kind": "jalon" if n.kind == "jalon" else ("phase" if parent is None else "tache"),
                "title": n.title[:MAX_TITLE] or "Sans titre",
                "description": desc,
                "status": n.status,
                "due_at": n.due.isoformat() if n.due else None,
                "is_key_point": n.key,
                "assignees": assignees,
                "checklist": checklist,
                "from_template": n.from_template,  # ignoré à l'import, sert à l'aperçu
            }
        )
        for i, c in enumerate(n.children):
            emit(c, ref, i, depth + 1)

    for i, p in enumerate(draft.phases):
        emit(p, None, i, 0)

    deps = []
    for p in draft.phases:
        for n in _walk(p):
            for d in n.depends:
                if id(n) in refs and d in ext_refs and ext_refs[d] != refs[id(n)]:
                    deps.append({"node": refs[id(n)], "depends_on": ext_refs[d]})

    if truncated:
        draft.notes.append(f"document très long : seules les {MAX_NODES} premières tâches ont été reprises")
    # Les adresses déjà présentes deux fois dans un plan sont écartées (la base les refuserait).
    seen_ip: set[tuple[str, str]] = set()
    mappings = []
    for m in draft.mappings:
        k = (m["plan"], m["new_ip"])
        if k in seen_ip:
            draft.notes.append(f"adresse {m['new_ip']} attribuée deux fois : seule la première est gardée")
            continue
        seen_ip.add(k)
        mappings.append(m)
    window = (min(dates), max(dates)) if dates else (None, None)
    export = {
        "format": "mind-mapper-projet",
        "version": 1,
        "exported_at": datetime.now().astimezone().isoformat(),
        "project": {
            "code": code,
            "title": title,
            "kind": kind,
            "status": "a_faire",
            "window_start": window[0].isoformat() if window[0] else None,
            "window_end": window[1].isoformat() if window[1] else None,
        },
        "people": list(people.values()),
        "nodes": nodes,
        "dependencies": deps,
        "plans": draft.plans,
        "assets": draft.assets,
        "mappings": mappings,
    }
    stats = {
        "tasks": len(nodes),
        "checklist_items": checklist_count,
        "people": len(people),
        "plans": len(draft.plans),
        "assets": len(draft.assets),
        "mappings": len(mappings),
        "dependencies": len(deps),
    }
    return export, stats


_GENERATED_EN = {
    "Points à vérifier": "Items to check",
    "Intervention importée": "Imported intervention",
    "Bascule du plan d'adressage importé": "Cutover of the imported addressing plan",
    "Adressage": "Addressing",
    "Sans titre": "Untitled",
}
_SWITCHED = re.compile(r"^(?P<label>.+) : (?P<n>\d+) équipement\(s\) basculé\(s\) et testé\(s\)$")


def localize(result: dict[str, Any], lang: str) -> dict[str, Any]:
    """Met en anglais les textes que l'analyse ajoute d'elle-même (phase « Points à vérifier »,
    tâche de bascule de l'adressage, titre par défaut). Le texte tiré du document ne change pas."""
    if lang != "en":
        return result
    draft = result.get("draft") or {}
    project = draft.get("project") or {}
    if project.get("title") in _GENERATED_EN:
        project["title"] = _GENERATED_EN[project["title"]]
    for node in draft.get("nodes") or []:
        if node.get("title") in _GENERATED_EN:
            node["title"] = _GENERATED_EN[node["title"]]
        for item in node.get("checklist") or []:
            m = _SWITCHED.match(item.get("label") or "")
            if m:
                item["label"] = f"{m['label']}: {m['n']} device(s) cut over and tested"[:300]
    return result
