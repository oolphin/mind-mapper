"""Jeu de démonstration complet, pour les captures d'écran et pour essayer l'outil en vrai.

Ne jamais lancer en production. Toutes les sociétés, personnes et adresses sont fictives.

Crée les tables si besoin (sans Alembic), six comptes, trois équipes et quatre interventions bien remplies :
carte avec phases, tâches, dépendances, plusieurs personnes par tâche, check-lists à moitié
cochées, plans d'adressage, livrables et incidents. Les interventions passent par le même
import que les fichiers d'export, ce qui garde le jeu cohérent avec le format.

    python -m scripts.seed_vitrine "un-mot-de-passe-long"

Comptes créés (même mot de passe pour tous) :
    camille.durand@demo.fr   cheffe de projet
    karim.benali@demo.fr     technicien réseau
    julie.moreau@demo.fr     technicienne systèmes
    thomas.lefevre@demo.fr   sécurité
    sophie.martin@demo.fr    lecture seule (côté client)
    admin@demo.fr            administrateur (Lucas Bernard)
"""

import asyncio
import hashlib
import struct
import sys
import zlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app import notify, scheduled, transfer
from app.db import Base, SessionLocal, engine
from app.models import (
    Acceptance,
    AcceptanceReserve,
    AcceptanceState,
    Availability,
    AvailabilityKind,
    Baseline,
    ChangeRequest,
    ChangeWindow,
    CommentAttachment,
    DocTemplate,
    NodeAssignee,
    NodeComment,
    NodeLive,
    NodeStatus,
    NodeTeam,
    PlanNode,
    Project,
    ProjectDoc,
    ProjectRole,
    ProjectTeam,
    ScheduledReport,
    Team,
    TeamMember,
    TeamRole,
    TimeEntry,
    User,
    WorkPattern,
)
from app.security import hash_password

ACCOUNTS = [
    ("camille.durand", "Camille Durand"),
    ("karim.benali", "Karim Benali"),
    ("julie.moreau", "Julie Moreau"),
    ("thomas.lefevre", "Thomas Lefèvre"),
    ("sophie.martin", "Sophie Martin"),
    ("admin", "Lucas Bernard"),
]

PEOPLE = [
    {"ref": "camille", "display_name": "Camille Durand", "email": "camille.durand@demo.fr", "role": "chef_projet"},
    {"ref": "karim", "display_name": "Karim Benali", "email": "karim.benali@demo.fr", "role": "technicien"},
    {"ref": "julie", "display_name": "Julie Moreau", "email": "julie.moreau@demo.fr", "role": "technicien"},
    {"ref": "thomas", "display_name": "Thomas Lefèvre", "email": "thomas.lefevre@demo.fr", "role": "technicien"},
    {"ref": "sophie", "display_name": "Sophie Martin", "email": "sophie.martin@demo.fr", "role": "lecteur"},
    # Intervenant extérieur, sans compte : il apparaît sur la carte mais ne se connecte pas.
    {"ref": "nicolas", "display_name": "Nicolas Petit (câblage)"},
]

T0 = datetime(2027, 3, 12, 20, 0, tzinfo=UTC)


def day(n: int, hour: int = 18) -> str:
    return (T0 + timedelta(days=n)).replace(hour=hour).isoformat()


class Builder:
    """Petit outil pour écrire une carte lisiblement : phase(), task(), dep()."""

    def __init__(self, root_title: str):
        self.nodes: list[dict] = []
        self.deps: list[dict] = []
        self._pos: dict[str | None, int] = {}
        self.root = self._add(None, "jalon", root_title, status="en_cours", key=True)

    def _add(self, parent, kind, title, status="a_faire", key=False, people=(), lead=None, checks=(), due=None, **plan):
        ref = f"n{len(self.nodes) + 1}"
        pos = self._pos.get(parent, 0)
        self._pos[parent] = pos + 1
        self.nodes.append(
            {
                "ref": ref,
                "parent": parent,
                "position": pos,
                "kind": kind,
                "title": title,
                "status": status,
                "is_key_point": key,
                "due_at": due,
                "assignees": [{"person": p, "is_lead": p == lead} for p in people],
                # « + » devant un point : coché ; « ! » : bloquant.
                "checklist": [
                    {"label": c.lstrip("!+"), "is_done": "+" in c[:2], "is_blocking": "!" in c[:2]} for c in checks
                ],
                # Planning et retour arrière : start_at, duration_min, rollback_plan, rollback_min, is_no_return.
                **plan,
            }
        )
        return ref

    def phase(self, title, status="a_faire"):
        return self._add(self.root, "phase", title, status=status)

    def task(self, parent, title, status="a_faire", **kw):
        return self._add(parent, "tache", title, status=status, **kw)

    def milestone(self, parent, title, status="a_faire", **kw):
        return self._add(parent, "jalon", title, status=status, key=True, **kw)

    def dep(self, node, depends_on):
        self.deps.append({"node": node, "depends_on": depends_on})


def datacenter() -> dict:
    b = Builder("Datacenter de Nantes")
    cad = b.phase("Cadrage", "termine")
    b.task(
        cad,
        "Périmètre validé",
        "termine",
        key=True,
        start_at=day(-20, 9),
        duration_min=120,
        people=["camille"],
        lead="camille",
        checks=["+Liste des applications concernées", "+Contraintes d'arrêt par métier", "+Validation du comité"],
    )
    b.task(
        cad,
        "Inventaire baies et flux",
        "termine",
        start_at=day(-18, 9),
        duration_min=480,
        people=["karim", "julie"],
        lead="karim",
        checks=["+Relevé des baies A1 à A6", "+Export ARP et tables MAC", "+Matrice de flux sortants"],
    )

    prep = b.phase("Préparation", "en_cours")
    cab = b.task(
        prep,
        "Câblage des baies",
        "termine",
        start_at=day(-7, 8),
        duration_min=600,
        people=["nicolas", "karim"],
        lead="nicolas",
        checks=["+Rocades fibre testées", "+Brassage cuivre étiqueté", "+Photos avant/après"],
        due=day(-6),
    )
    cfg = b.task(
        prep,
        "Préconfig. switchs cœur",
        "en_cours",
        key=True,
        start_at=day(-3, 9),
        duration_min=360,
        people=["karim"],
        lead="karim",
        checks=[
            "+VLAN et trunks",
            "+Agrégats LACP vers les ESXi",
            "Spanning-tree et priorités",
            "!Sauvegarde des configurations",
        ],
        due=day(-2),
    )
    fw = b.task(
        prep,
        "Règles firewall",
        "en_cours",
        start_at=day(-2, 9),
        duration_min=240,
        people=["thomas"],
        lead="thomas",
        checks=["+Import de la matrice de flux", "Revue des règles any/any", "!Validation sécurité"],
        due=day(-1),
    )
    rb = b.task(
        prep,
        "Plan de retour arrière",
        "a_faire",
        key=True,
        start_at=day(-1, 14),
        duration_min=120,
        people=["camille", "julie"],
        lead="camille",
        checks=["!Point de non-retour défini", "Sauvegardes vérifiées", "Contacts d'astreinte"],
    )
    b.dep(cfg, cab)

    bas = b.phase("Nuit de bascule")
    gng = b.milestone(
        bas,
        "Go / No go",
        start_at=day(0, 19),
        people=["camille", "sophie"],
        lead="camille",
        due=day(0, 19),
        checks=["!Prérequis tous verts", "!Accord écrit du client"],
    )
    vm = b.task(
        bas,
        "Migration des VM",
        duration_min=240,
        rollback_plan="Rallumer les VM sur les anciens hôtes à partir des instantanés pris à 19 h.",
        rollback_min=60,
        people=["julie"],
        lead="julie",
        checks=["Contrôleurs de domaine", "ERP et base SQL", "Serveurs de fichiers", "Applicatifs métier"],
        due=day(0, 23),
    )
    ip = b.task(
        bas,
        "Re-IP des serveurs",
        duration_min=120,
        rollback_plan="Remettre les anciennes adresses (colonne « ancien réseau ») et purger les DNS.",
        rollback_min=45,
        people=["julie", "karim"],
        lead="julie",
        checks=["!Enregistrements DNS mis à jour", "Baux DHCP réservés", "Ping de chaque serveur"],
        due=day(1, 2),
    )
    rt = b.task(
        bas,
        "Bascule du routage WAN",
        "bloque",
        key=True,
        duration_min=60,
        is_no_return=True,
        people=["karim", "thomas"],
        lead="karim",
        checks=["Annonce BGP du nouveau préfixe", "!Retrait de l'ancienne route", "Test depuis les agences"],
        due=day(1, 3),
    )
    b.dep(gng, cfg)
    b.dep(gng, fw)
    b.dep(gng, rb)
    b.dep(vm, gng)
    b.dep(ip, vm)
    b.dep(rt, ip)

    rec = b.phase("Recette et supervision")
    tst = b.task(
        rec,
        "Tests avec les métiers",
        key=True,
        duration_min=120,
        people=["sophie", "julie"],
        lead="sophie",
        checks=["Connexion ERP", "Impression étiquettes logistique", "Messagerie", "VPN nomades"],
    )
    sup = b.task(
        rec,
        "Mise en supervision",
        duration_min=60,
        people=["thomas"],
        checks=["Hôtes mis à jour dans Zabbix", "Seuils d'alerte revus", "Tableau de bord partagé"],
    )
    b.dep(tst, rt)
    b.dep(sup, ip)

    clo = b.phase("Clôture")
    b.task(
        clo,
        "Livraison des plans",
        start_at=day(2, 9),
        duration_min=240,
        people=["camille", "karim"],
        checks=["Plan réseau à jour", "Plan d'adressage", "Synoptique des baies"],
    )
    rap = b.task(
        clo,
        "Rapport d'intervention",
        key=True,
        start_at=day(1, 14),
        duration_min=180,
        people=["camille"],
        lead="camille",
    )
    b.dep(rap, tst)

    plans = [
        {
            "ref": "p1",
            "label": "Serveurs",
            "old_cidr": "192.168.10.0/24",
            "new_cidr": "10.44.10.0/24",
            "old_vlan": 10,
            "new_vlan": 110,
            "new_gateway": "10.44.10.1",
        },
        {
            "ref": "p2",
            "label": "Stockage iSCSI",
            "old_cidr": "192.168.20.0/24",
            "new_cidr": "10.44.20.0/24",
            "old_vlan": 20,
            "new_vlan": 120,
            "new_gateway": "10.44.20.1",
        },
        {
            "ref": "p3",
            "label": "Administration",
            "old_cidr": "192.168.99.0/24",
            "new_cidr": "10.44.99.0/24",
            "old_vlan": 99,
            "new_vlan": 199,
            "new_gateway": "10.44.99.1",
        },
        {"ref": "p4", "label": "DMZ", "new_cidr": "172.16.44.0/27", "new_vlan": 300, "new_gateway": "172.16.44.1"},
    ]
    rows = [
        ("NTE-DC-01", "serveur", "Dell", "PowerEdge R660", "p1", "192.168.10.10", "10.44.10.10", "valide"),
        ("NTE-DC-02", "serveur", "Dell", "PowerEdge R660", "p1", "192.168.10.11", "10.44.10.11", "valide"),
        ("NTE-ERP-01", "serveur", "HPE", "ProLiant DL380", "p1", "192.168.10.20", "10.44.10.20", "bascule"),
        ("NTE-SQL-01", "serveur", "HPE", "ProLiant DL380", "p1", "192.168.10.21", "10.44.10.21", "bascule"),
        ("NTE-FS-01", "serveur", "Dell", "PowerEdge R760", "p1", "192.168.10.30", "10.44.10.30", "a_faire"),
        ("NTE-PRT-01", "serveur", "Dell", "PowerEdge R450", "p1", "192.168.10.40", "10.44.10.40", "a_faire"),
        ("NTE-SAN-A", "autre", "NetApp", "AFF A250", "p2", "192.168.20.5", "10.44.20.5", "valide"),
        ("NTE-SAN-B", "autre", "NetApp", "AFF A250", "p2", "192.168.20.6", "10.44.20.6", "valide"),
        ("NTE-CORE-01", "switch", "Cisco", "Catalyst 9500", "p3", "192.168.99.2", "10.44.99.2", "valide"),
        ("NTE-CORE-02", "switch", "Cisco", "Catalyst 9500", "p3", "192.168.99.3", "10.44.99.3", "valide"),
        ("NTE-FW-01", "firewall", "Fortinet", "FortiGate 200F", "p3", "192.168.99.1", "10.44.99.1", "bascule"),
        ("NTE-ESX-01", "serveur", "Dell", "PowerEdge R760", "p3", "192.168.99.21", "10.44.99.21", "a_faire"),
        ("NTE-ESX-02", "serveur", "Dell", "PowerEdge R760", "p3", "192.168.99.22", "10.44.99.22", "a_faire"),
        ("NTE-WEB-01", "serveur", "Dell", "PowerEdge R450", "p4", None, "172.16.44.10", "a_faire"),
        ("NTE-RP-01", "serveur", "Dell", "PowerEdge R450", "p4", None, "172.16.44.11", "a_faire"),
    ]
    assets, mappings = [], []
    for i, (host, kind, vendor, model, plan, old, new, st) in enumerate(rows, 1):
        assets.append(
            {
                "ref": f"a{i}",
                "hostname": host,
                "kind": kind,
                "vendor": vendor,
                "model": model,
                "location": "Baie A" + str((i % 4) + 1),
            }
        )
        mappings.append({"asset": f"a{i}", "plan": plan, "old_ip": old, "new_ip": new, "status": st})

    return {
        "format": transfer.FORMAT,
        "version": transfer.VERSION,
        "project": {
            "code": "NTE-DC27",
            "title": "Déménagement du datacenter de Nantes",
            "kind": "site",
            "status": "en_cours",
            "window_start": day(0, 19),
            "window_end": day(1, 6),
            "rollback_deadline": day(1, 3),
        },
        "people": PEOPLE,
        "nodes": priorities(b.nodes),
        "dependencies": b.deps,
        "entries": registres(),
        "plans": plans,
        "assets": assets,
        "mappings": mappings,
        "deliverables": [
            {"kind": "plan_reseau", "title": "Plan réseau cible Nantes", "status": "valide", "owner": "karim"},
            {
                "kind": "plan_adressage",
                "title": "Plan d'adressage 10.44.0.0/16",
                "status": "relecture",
                "owner": "karim",
            },
            {"kind": "matrice_flux", "title": "Matrice de flux inter-zones", "status": "relecture", "owner": "thomas"},
            {"kind": "procedure", "title": "Procédure de bascule pas à pas", "status": "brouillon", "owner": "camille"},
        ],
        "incidents": [
            {
                "node": rt,
                "severity": "majeur",
                "description": "L'opérateur n'a pas encore ouvert la session BGP sur le nouveau routeur.",
            },
        ],
    }


def segmentation() -> dict:
    b = Builder("Siège de Lyon")
    con = b.phase("Conception", "termine")
    b.task(
        con,
        "Cartographie des flux",
        "termine",
        key=True,
        people=["thomas"],
        lead="thomas",
        checks=["+Capture NetFlow sur 15 jours", "+Flux applicatifs identifiés"],
    )
    b.task(
        con,
        "VLAN et zones de confiance",
        "termine",
        key=True,
        people=["karim", "thomas"],
        checks=["+Utilisateurs", "+Serveurs", "+Imprimantes", "+Caméras", "+Invités"],
    )
    pre = b.phase("Préparation", "en_cours")
    acl = b.task(
        pre,
        "ACL et règles inter-VLAN",
        "en_cours",
        people=["thomas"],
        lead="thomas",
        checks=["+Règles rédigées", "Revue par un pair", "!Validation RSSI"],
    )
    sw = b.task(
        pre,
        "14 switchs d'étage",
        "en_cours",
        people=["karim", "nicolas"],
        lead="karim",
        checks=["+Étages 1 et 2", "+Étage 3", "Étages 4 et 5", "Sous-sol"],
    )
    bas = b.phase("Bascule par étage")
    e1 = b.task(bas, "Étage 1 : comptabilité", people=["karim"], checks=["Ports passés", "Tests utilisateurs"])
    e2 = b.task(bas, "Étage 2 : direction", people=["karim"], checks=["Ports passés", "Tests utilisateurs"])
    b.dep(e1, acl)
    b.dep(e1, sw)
    b.dep(e2, e1)
    b.phase("Recette et supervision")
    return {
        "format": transfer.FORMAT,
        "version": transfer.VERSION,
        "project": {
            "code": "LYO-SEG",
            "title": "Segmentation réseau du siège de Lyon",
            "kind": "segmentation",
            "status": "en_cours",
        },
        "people": PEOPLE,
        "nodes": b.nodes,
        "dependencies": b.deps,
    }


def rachat() -> dict:
    b = Builder("Orbital Logistique")
    c = b.phase("Cadrage", "termine")
    b.task(c, "Audit du SI racheté", "termine", key=True, people=["camille", "thomas"])
    m = b.phase("Messagerie et identité", "en_cours")
    b.task(m, "Approbation des forêts AD", "termine", people=["julie"])
    b.task(
        m,
        "240 boîtes aux lettres",
        "en_cours",
        people=["julie"],
        checks=["+Lot pilote (20)", "+Lot 1 (80)", "Lot 2 (140)"],
    )
    r = b.phase("Réseau")
    b.task(r, "Tunnel IPsec provisoire", "termine", people=["thomas"])
    b.task(r, "Raccordement MPLS", people=["karim"])
    b.phase("Applications métier")
    return {
        "format": transfer.FORMAT,
        "version": transfer.VERSION,
        "project": {
            "code": "ORB-INT",
            "title": "Intégration du SI d'Orbital Logistique",
            "kind": "societe",
            "status": "en_cours",
        },
        "people": PEOPLE,
        "nodes": b.nodes,
        "dependencies": b.deps,
    }


def wifi() -> dict:
    b = Builder("Entrepôt de Bordeaux")
    e = b.phase("Étude")
    b.task(e, "Site survey prédictif", "termine", people=["karim"])
    b.task(e, "Commande des 38 bornes", "en_cours", people=["camille"])
    b.phase("Pose et configuration")
    return {
        "format": transfer.FORMAT,
        "version": transfer.VERSION,
        "project": {"code": "BDX-WIFI", "title": "Wifi de l'entrepôt de Bordeaux", "kind": "wifi"},
        "people": PEOPLE,
        "nodes": b.nodes,
        "dependencies": b.deps,
    }


MOSCOW = {
    "Migration des VM": "must",
    "Re-IP des serveurs": "must",
    "Bascule du routage WAN": "must",
    "Règles firewall": "must",
    "Plan de retour arrière": "must",
    "Tests avec les métiers": "should",
    "Mise en supervision": "should",
    "Préconfig. switchs cœur": "should",
    "Livraison des plans": "could",
    "Rapport d'intervention": "could",
}


def priorities(nodes: list[dict]) -> list[dict]:
    """Priorité MoSCoW de quelques tâches du datacenter, pour le diagramme du même nom."""
    for n in nodes:
        if n["title"] in MOSCOW:
            n["moscow"] = MOSCOW[n["title"]]
    return nodes


def registres() -> list[dict]:
    """Risques, parties prenantes, SWOT, changements et applications du déménagement de Nantes."""

    def e(ref, kind, title, **kw):
        return {"ref": ref, "kind": kind, "title": title, **kw}

    risk, pp, sw, ch, app = "risque", "partie_prenante", "swot", "changement", "application"
    return [
        e(
            "r1",
            risk,
            "Coupure électrique pendant le transfert des baies",
            category="menace",
            state="surveille",
            score_a=2,
            score_b=5,
            owner="Nicolas Petit",
            notes="Onduleurs chargés, groupe électrogène testé la veille",
        ),
        e(
            "r2",
            risk,
            "Session BGP non ouverte par l'opérateur",
            category="menace",
            state="ouvert",
            score_a=4,
            score_b=5,
            owner="Karim Benali",
            notes="Relance écrite, contact d'astreinte opérateur",
        ),
        e(
            "r3",
            risk,
            "Disque abîmé pendant le transport",
            category="menace",
            state="traite",
            score_a=2,
            score_b=4,
            owner="Nicolas Petit",
            notes="Sauvegarde complète vérifiée avant départ",
        ),
        e(
            "r4",
            risk,
            "Applications métier non testées à temps",
            category="menace",
            state="ouvert",
            score_a=3,
            score_b=4,
            owner="Camille Durand",
            notes="Testeurs réservés de 6 h à 8 h",
        ),
        e(
            "r5",
            risk,
            "Licences liées à l'ancienne adresse MAC",
            category="menace",
            state="ouvert",
            score_a=3,
            score_b=2,
            owner="Thomas Lefèvre",
        ),
        e(
            "r6",
            risk,
            "Fenêtre de maintenance trop courte",
            category="menace",
            state="ouvert",
            score_a=3,
            score_b=3,
            owner="Camille Durand",
            notes="Point de non-retour à 3 h",
        ),
        e(
            "r7",
            risk,
            "Consolidation possible de 12 VM",
            category="opportunite",
            state="ouvert",
            score_a=3,
            score_b=2,
            owner="Julie Moreau",
        ),
        e(
            "r8",
            risk,
            "Badge d'accès au nouveau site non prêt",
            category="menace",
            state="clos",
            score_a=1,
            score_b=3,
            owner="Camille Durand",
        ),
        e("s1", pp, "Direction générale", category="favorable", score_a=5, score_b=3, owner="Sponsor"),
        e("s2", pp, "DAF", category="reserve", score_a=5, score_b=2, owner="Budget et assurance"),
        e("s3", pp, "Responsables métiers", category="neutre", score_a=3, score_b=5, owner="Recette"),
        e("s4", pp, "Opérateur télécom", category="reserve", score_a=4, score_b=4, owner="Liens WAN"),
        e("s5", pp, "Utilisateurs du siège", category="neutre", score_a=1, score_b=4, owner="Communication"),
        e("s6", pp, "RSSI", category="favorable", score_a=4, score_b=5, owner="Règles firewall"),
        e("s7", pp, "Hébergeur du nouveau site", category="favorable", score_a=2, score_b=2, owner="Accès, énergie"),
        e("w1", sw, "Équipe rodée aux bascules de nuit", category="forces"),
        e("w2", sw, "Inventaire complet des baies et des flux", category="forces"),
        e("w3", sw, "Plan de retour arrière chiffré", category="forces"),
        e("w4", sw, "Documentation réseau ancienne", category="faiblesses"),
        e("w5", sw, "Un seul expert BGP", category="faiblesses"),
        e("w6", sw, "Nouveau site mieux alimenté et climatisé", category="opportunites"),
        e("w7", sw, "Profiter du re-IP pour segmenter", category="opportunites"),
        e("w8", sw, "Dépendance à l'opérateur pour le BGP", category="menaces"),
        e("w9", sw, "Météo hivernale pour le transport", category="menaces"),
        e(
            "c1",
            ch,
            "Transfert physique des baies",
            category="normal",
            state="approuve",
            owner="Camille Durand",
            due_at=day(0, 21),
            score_a=4,
        ),
        e(
            "c2",
            ch,
            "Bascule du routage WAN vers Nantes",
            category="normal",
            state="evalue",
            owner="Karim Benali",
            due_at=day(1, 0),
            score_a=5,
        ),
        e(
            "c3",
            ch,
            "Ouverture des flux firewall du nouveau site",
            category="normal",
            state="planifie",
            owner="Thomas Lefèvre",
            due_at=day(0, 22),
            score_a=3,
        ),
        e("c4", ch, "Ajout des VLAN serveurs", category="standard", state="realise", owner="Karim Benali"),
        e("c5", ch, "Correctif de sécurité des ESXi", category="urgent", state="soumis", owner="Julie Moreau"),
        e("c6", ch, "Déménagement de l'archivage froid", category="normal", state="refuse", owner="Nicolas Petit"),
        e("c7", ch, "Mise à jour des DNS internes", category="standard", state="clos", owner="Julie Moreau"),
        e("a1", app, "ERP", category="application", score_a=5, owner="DAF", links=["a4", "a5", "a6"]),
        e("a2", app, "Messagerie", category="application", score_a=4, owner="DSI", links=["a5", "a6"]),
        e("a3", app, "Intranet", category="application", score_a=2, owner="Communication", links=["a4", "a5"]),
        e("a4", app, "PostgreSQL", category="base", score_a=5, owner="DSI", links=["a7"]),
        e("a5", app, "Annuaire AD", category="service", score_a=5, owner="DSI", links=["a7"]),
        e("a6", app, "Passerelle SMTP", category="externe", score_a=3, owner="Opérateur"),
        e("a7", app, "Cluster ESXi Nantes", category="infra", score_a=5, owner="DSI", links=["a8"]),
        e("a8", app, "Baie de stockage", category="infra", score_a=5, owner="DSI"),
    ]


async def realise(db) -> None:
    """Début et fin réels des tâches déjà commencées, pour les diagrammes de suivi (prévu / réel).

    Le réalisé n'est pas dans le format d'export : on le pose ici, avec de petits écarts
    réguliers pour que le Gantt prévu / réel et la courbe en S aient quelque chose à montrer.
    """
    nodes = (await db.execute(select(PlanNode))).scalars().all()
    parents = {n.parent_id for n in nodes if n.parent_id}
    for n in nodes:
        if n.id in parents or n.start_at is None or n.status not in (NodeStatus.en_cours, NodeStatus.termine):
            continue
        late = timedelta(minutes=20 * (len(n.title) % 4))
        start = n.start_at + late
        end = None
        if n.status == NodeStatus.termine:
            end = start + timedelta(minutes=(n.duration_min or 60) + 30 * (len(n.title) % 3))
        db.add(NodeLive(node_id=n.id, started_at=start, finished_at=end))


async def equipes(db, users: dict) -> None:
    """Trois équipes : l'infra de Nantes porte le datacenter, la sécurité y est associée et prend
    en charge les règles de pare-feu, le réseau porte la segmentation de Lyon."""
    projects = {p.code: p for p in (await db.execute(select(Project))).scalars().all()}
    people = {u.display_name: u for u in (await db.execute(select(User))).scalars().all()}

    async def team(name, color, description, managers, members):
        t = Team(name=name, color=color, description=description, created_by=users["admin"].id)
        db.add(t)
        await db.flush()
        for who in managers:
            db.add(TeamMember(team_id=t.id, user_id=people[who].id, role=TeamRole.manager))
        for who in members:
            db.add(TeamMember(team_id=t.id, user_id=people[who].id, role=TeamRole.membre))
        return t

    infra = await team(
        "Infra Nantes",
        "#0891b2",
        "Serveurs, stockage et salle de Nantes",
        ["Camille Durand"],
        ["Julie Moreau", "Karim Benali", "Nicolas Petit (câblage)"],
    )
    secu = await team("Sécurité", "#dc2626", "Pare-feu, accès distants et durcissement", ["Thomas Lefèvre"], [])
    reseau = await team("Réseau", "#4f46e5", "Cœur de réseau, VLAN et wifi", ["Karim Benali"], ["Camille Durand"])
    db.add(ProjectTeam(project_id=projects["NTE-DC27"].id, team_id=infra.id, owner=True, role=ProjectRole.technicien))
    db.add(ProjectTeam(project_id=projects["NTE-DC27"].id, team_id=secu.id, owner=False, role=ProjectRole.technicien))
    db.add(ProjectTeam(project_id=projects["LYO-SEG"].id, team_id=reseau.id, owner=True, role=ProjectRole.technicien))
    db.add(ProjectTeam(project_id=projects["BDX-WIFI"].id, team_id=reseau.id, owner=True, role=ProjectRole.technicien))
    # Tâches du datacenter confiées à la sécurité : tout ce qui parle de pare-feu.
    q = select(PlanNode).where(PlanNode.project_id == projects["NTE-DC27"].id)
    for n in (await db.execute(q)).scalars().all():
        if "pare-feu" in n.title.lower() or "firewall" in n.title.lower() or "vpn" in n.title.lower():
            db.add(NodeTeam(node_id=n.id, team_id=secu.id))


async def recettes(db) -> None:
    """Quelques recettes sur le datacenter : le cadrage validé, le câblage validé avec réserves
    (une levée, une à lever), l'inventaire refusé puis redemandé, et la phase de cadrage en attente du client."""
    project = (await db.execute(select(Project).where(Project.code == "NTE-DC27"))).scalar_one()
    q = select(PlanNode).where(PlanNode.project_id == project.id)
    nodes = {n.title: n for n in (await db.execute(q)).scalars()}
    people = {u.display_name: u for u in (await db.execute(select(User))).scalars().all()}
    camille, karim, sophie = people["Camille Durand"], people["Karim Benali"], people["Sophie Martin"]
    julie = people["Julie Moreau"]

    def at(days: int, hour: int) -> datetime:
        return datetime.fromisoformat(day(days, hour))

    def step(when, who, action, state, rnd=1, comment=None):
        out = {"at": when.isoformat(), "by": str(who.id), "action": action, "state": state, "round": rnd}
        return out | ({"comment": comment} if comment else {})

    rows = [
        Acceptance(
            project_id=project.id,
            node_id=nodes["Périmètre validé"].id,
            state=AcceptanceState.valide,
            requested_by=camille.id,
            requested_at=at(-19, 10),
            request_note="Périmètre et contraintes d'arrêt relus avec les métiers.",
            validators=[str(sophie.id)],
            decided_by=sophie.id,
            decided_at=at(-18, 16),
            decision_comment="Conforme au cahier des charges, bon pour la suite.",
            history=[
                step(at(-19, 10), camille, "request", "a_recetter"),
                step(at(-18, 16), sophie, "valide", "valide", comment="Conforme au cahier des charges."),
            ],
        ),
        Acceptance(
            project_id=project.id,
            node_id=nodes["Câblage des baies"].id,
            state=AcceptanceState.reserves,
            requested_by=karim.id,
            requested_at=at(-6, 9),
            request_note="Rocades testées au photomètre, rapports dans le partage projet.",
            decided_by=camille.id,
            decided_at=at(-5, 11),
            decision_comment="Câblage propre et documenté. Deux finitions à reprendre.",
            history=[
                step(at(-6, 9), karim, "request", "a_recetter"),
                step(at(-5, 11), camille, "reserves", "reserves", comment="Deux finitions à reprendre."),
                step(at(-4, 15), camille, "reserve_lift", "reserves", comment="Étiquettes posées en A3"),
            ],
        ),
        Acceptance(
            project_id=project.id,
            node_id=nodes["Inventaire baies et flux"].id,
            state=AcceptanceState.a_recetter,
            round=2,
            requested_by=julie.id,
            requested_at=at(-15, 9),
            request_note="Matrice de flux complétée avec les sorties Internet.",
            validators=[str(camille.id)],
            history=[
                step(at(-17, 9), karim, "request", "a_recetter"),
                step(at(-16, 14), camille, "refuse", "refuse", comment="Il manque les flux sortants vers Internet."),
                step(at(-15, 9), julie, "rerequest", "a_recetter", 2, "Matrice de flux complétée."),
            ],
        ),
        Acceptance(
            project_id=project.id,
            node_id=nodes["Cadrage"].id,
            state=AcceptanceState.a_recetter,
            requested_by=camille.id,
            requested_at=at(-1, 17),
            request_note="Toutes les tâches du cadrage sont terminées.",
            validators=[str(sophie.id)],
            history=[step(at(-1, 17), camille, "request", "a_recetter")],
        ),
    ]
    rows[1].reserves = [
        AcceptanceReserve(
            position=0,
            label="Étiquetage des jarretières en baie A3",
            severity="mineure",
            created_by=camille.id,
            created_at=at(-5, 11),
            lifted_by=camille.id,
            lifted_at=at(-4, 15),
            lift_comment="Étiquettes posées",
        ),
        AcceptanceReserve(
            position=1,
            label="Photos après travaux manquantes pour A5 et A6",
            severity="majeure",
            due_at=at(1, 12),
            created_by=camille.id,
            created_at=at(-5, 11),
        ),
    ]
    db.add_all(rows)


async def temps_et_dispos(db) -> None:
    """Disponibilités, temps passé et planning de référence sur le datacenter.

    Julie est à 80 % (pas de travail le vendredi), Karim d'astreinte la semaine de la bascule,
    Thomas a posé un congé qui tombe sur une de ses tâches (pour montrer l'alerte), Nicolas est en
    formation la semaine d'avant. Le temps passé suit le réalisé, avec des écarts. La référence
    « Planning validé en comité » est un peu plus tôt que le planning actuel : la Chronologie montre
    les glissements.
    """
    from app.routers.schedule import project_schedule

    project = (await db.execute(select(Project).where(Project.code == "NTE-DC27"))).scalar_one()
    people = {u.display_name: u for u in (await db.execute(select(User))).scalars().all()}
    camille = people["Camille Durand"]

    def at(days: int, hour: int) -> datetime:
        return datetime.fromisoformat(day(days, hour))

    db.add(
        WorkPattern(
            user_id=people["Julie Moreau"].id, hours_per_day=7, work_days=[1, 2, 3, 4], note="Temps partiel à 80 %"
        )
    )
    db.add(
        Availability(
            user_id=people["Karim Benali"].id,
            kind=AvailabilityKind.astreinte,
            start_at=at(-4, 8),
            end_at=at(3, 8),
            label="Astreinte réseau",
            created_by=camille.id,
        )
    )
    nicolas = next(u for n, u in people.items() if n.startswith("Nicolas Petit"))
    db.add(
        Availability(
            user_id=nicolas.id,
            kind=AvailabilityKind.formation,
            start_at=at(-11, 0),
            end_at=at(-8, 0),
            label="Habilitation électrique",
            created_by=camille.id,
        )
    )
    await db.flush()
    sched = await project_schedule(db, project.id)
    items = sched["items"]
    parents = {i["parent_id"] for i in items if i["parent_id"]}
    leaves = [i for i in items if i["id"] not in parents and i["kind"] != "jalon"]
    who = {}
    for nid, uid in (await db.execute(select(NodeAssignee.node_id, NodeAssignee.user_id))).all():
        who.setdefault(nid, []).append(uid)
    # Congé de Thomas sur sa dernière tâche après la bascule
    thomas = people["Thomas Lefèvre"].id
    his = [i for i in leaves if thomas in who.get(i["id"], []) and i["start"] >= sched["window_start"]]
    if his:
        t = his[-1]["start"]
        # Minuit à Paris (UTC+1 en mars) : le congé commence le jour même pour l'équipe.
        start = t.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=1)
        db.add(
            Availability(
                user_id=thomas,
                kind=AvailabilityKind.conge,
                start_at=start,
                end_at=start + timedelta(days=3),
                label="Congés posés en janvier",
                created_by=thomas,
            )
        )
    # Temps passé sur ce qui est commencé ou fini
    nodes = {n.id: n for n in (await db.execute(select(PlanNode).where(PlanNode.project_id == project.id))).scalars()}
    for i in leaves:
        n = nodes[i["id"]]
        if n.status not in (NodeStatus.termine, NodeStatus.en_cours):
            continue
        for k, uid in enumerate(who.get(n.id, [])):
            base = i["duration_min"] if n.status == NodeStatus.termine else i["duration_min"] // 2
            minutes = max(15, min(720, base + 15 * ((len(n.title) + k) % 5) - 30))
            db.add(
                TimeEntry(
                    project_id=project.id,
                    node_id=n.id,
                    node_title=n.title,
                    user_id=uid,
                    day=i["start"].date(),
                    minutes=minutes,
                    created_by=uid,
                )
            )

    # Référence : le planning validé en comité, avant que deux tâches prennent du retard
    def iso(v):
        return v.isoformat()

    frozen = []
    late = 0
    for k, i in enumerate(items):
        shift = timedelta(minutes=0)
        if i["start"] >= sched["window_start"] and i["id"] not in parents:
            late = min(90, late + (30 if k % 4 == 0 else 0))
            shift = timedelta(minutes=late)
        if k == len(items) - 2:
            continue  # ajoutée après le comité
        frozen.append(
            {
                "id": str(i["id"]),
                "parent_id": str(i["parent_id"]) if i["parent_id"] else None,
                "title": i["title"],
                "kind": i["kind"],
                "level": i["level"],
                "start": iso(i["start"] - shift),
                "end": iso(i["end"] - shift),
                "duration_min": i["duration_min"],
            }
        )
    db.add(
        Baseline(
            project_id=project.id,
            name="Planning validé en comité",
            note="Comité de pilotage du 26 février",
            is_primary=True,
            start_at=sched["start"],
            end_at=sched["work_end"] - timedelta(minutes=late),
            window_start=sched["window_start"],
            window_end=sched["window_end"],
            items=frozen,
            created_by=camille.id,
            created_at=at(-14, 10),
        )
    )


async def changements(db) -> None:
    """Circuit des changements du datacenter : la demande principale approuvée par le client et
    l'exploitation, une bascule de routage en attente d'avis (hors fenêtre), une mise à jour
    standard en brouillon ; une fenêtre de maintenance hebdomadaire et un gel de fin de trimestre.
    Un DAT et une procédure de retour arrière déjà créés dans les livrables."""
    project = (await db.execute(select(Project).where(Project.code == "NTE-DC27"))).scalar_one()
    people = {u.display_name: u for u in (await db.execute(select(User))).scalars().all()}
    camille, karim, sophie = people["Camille Durand"], people["Karim Benali"], people["Sophie Martin"]
    julie, admin = people["Julie Moreau"], people["Lucas Bernard"]

    def at(days: int, hour: int) -> datetime:
        return datetime.fromisoformat(day(days, hour))

    def step(when, who, action, state, rnd=1, comment=None):
        out = {
            "at": when.isoformat(),
            "by": str(who.id) if who else None,
            "action": action,
            "state": state,
            "round": rnd,
        }
        return out | ({"comment": comment} if comment else {})

    db.add_all(
        [
            ChangeWindow(
                kind="maintenance",
                title="Créneau du vendredi soir",
                starts_at=datetime(2027, 3, 5, 19, 0, tzinfo=UTC),
                ends_at=datetime(2027, 3, 6, 7, 0, tzinfo=UTC),
                weekly=True,
                notes="Créneau convenu avec les métiers : production arrêtée du vendredi soir au samedi matin.",
                created_by=admin.id,
            ),
            ChangeWindow(
                kind="gel",
                title="Gel de clôture trimestrielle",
                starts_at=datetime(2027, 3, 26, 0, 0, tzinfo=UTC),
                ends_at=datetime(2027, 4, 3, 0, 0, tzinfo=UTC),
                notes="Clôture comptable : aucun changement hors urgence.",
                created_by=admin.id,
            ),
        ]
    )
    main = ChangeRequest(
        project_id=project.id,
        number=1,
        title="Déménagement des baies A1 à A6 vers Nantes Est",
        category="normal",
        state="approuve",
        description=(
            "Arrêt contrôlé des serveurs des baies A1 à A6, transport vers Nantes Est, remontage, "
            "recâblage et redémarrage dans l'ordre des dépendances applicatives."
        ),
        reason="Fin du bail de la salle actuelle au 31 mars ; la climatisation n'est plus maintenue.",
        impact="Arrêt des applications métier pendant la nuit. ERP et messagerie indisponibles de 20 h à 6 h.",
        services="ERP, messagerie, partages de fichiers, téléphonie. 84 serveurs, 12 switchs, 2 firewalls.",
        rollback=(
            "- Si le transport est retardé après 1 h : remise en route sur place dans l'ancienne salle (2 h).\n"
            "- Si le cœur réseau ne monte pas : retour sur les switchs d'origine laissés en place (45 min)."
        ),
        tests="Check-lists de recette par baie, ping des passerelles, connexion ERP et envoi de messagerie.",
        communication="Mail aux utilisateurs J-7 et J-1, bandeau sur l'intranet, astreinte joignable toute la nuit.",
        risk_probability=3,
        risk_impact=4,
        downtime_min=600,
        planned_start=at(0, 19),
        planned_end=at(1, 6),
        cab_at=at(-7, 14),
        requested_by=camille.id,
        submitted_at=at(-9, 10),
        approvers=[str(sophie.id), str(karim.id)],
        approvals=[
            {
                "by": str(karim.id),
                "decision": "approuve",
                "comment": "Ordre de redémarrage validé.",
                "at": at(-7, 15).isoformat(),
            },
            {
                "by": str(sophie.id),
                "decision": "approuve",
                "comment": "OK côté métier, communication à faire J-7.",
                "at": at(-7, 16).isoformat(),
            },
        ],
        decided_at=at(-7, 16),
        history=[
            step(at(-10, 9), camille, "create", "brouillon"),
            step(at(-9, 10), camille, "submit", "soumis"),
            step(at(-7, 15), karim, "approuve", "soumis", comment="Ordre de redémarrage validé."),
            step(at(-7, 16), sophie, "approuve", "soumis", comment="OK côté métier."),
            step(at(-7, 16), None, "decided_approuve", "approuve"),
        ],
    )
    routing = ChangeRequest(
        project_id=project.id,
        number=2,
        title="Bascule du routage inter-sites sur le nouveau cœur",
        category="normal",
        state="soumis",
        description="Annonce des réseaux du datacenter par le nouveau cœur, puis retrait des routes statiques.",
        reason="Les liaisons vers les agences doivent suivre le déménagement.",
        impact="Coupures de quelques secondes pour les agences pendant la convergence.",
        rollback="Remettre les routes statiques d'origine (sauvegardées dans le dépôt de configuration), 15 min.",
        risk_probability=2,
        risk_impact=4,
        downtime_min=5,
        planned_start=at(1, 22),
        planned_end=at(2, 1),
        requested_by=julie.id,
        submitted_at=at(-2, 11),
        approvers=[],
        approvals=[],
        history=[step(at(-3, 9), julie, "create", "brouillon"), step(at(-2, 11), julie, "submit", "soumis")],
    )
    firmware = ChangeRequest(
        project_id=project.id,
        number=3,
        title="Mise à jour des firmwares des switchs d'accès",
        category="standard",
        state="brouillon",
        description="Passage en version 17.12 des switchs d'accès, un par un, pendant le créneau du vendredi.",
        risk_probability=1,
        risk_impact=2,
        requested_by=karim.id,
        approvers=[],
        approvals=[],
        history=[step(at(-1, 10), karim, "create", "brouillon")],
    )
    db.add_all([main, routing, firmware])
    await db.flush()
    from app.routers.deliverables import ensure_builtins

    await ensure_builtins(db)
    templates = {t.builtin: t for t in (await db.execute(select(DocTemplate))).scalars()}
    for key, title, status, version in (
        ("dat:fr", "DAT du datacenter de Nantes Est", "relecture", "0.3"),
        ("retour_arriere:fr", "Procédure de retour arrière", "valide", "1.0"),
    ):
        t = templates[key]
        db.add(
            ProjectDoc(
                project_id=project.id,
                template_id=t.id,
                kind=t.kind,
                title=title,
                lang="fr",
                body=t.body,
                status=status,
                doc_version=version,
                created_by=camille.id,
                updated_by=camille.id,
            )
        )
    t = templates["rfc:fr"]
    db.add(
        ProjectDoc(
            project_id=project.id,
            template_id=t.id,
            kind="rfc",
            title="Fiche RFC-001",
            lang="fr",
            body=t.body,
            change_id=main.id,
            created_by=camille.id,
            updated_by=camille.id,
        )
    )


def schema_png() -> bytes:
    """Petit schéma de câblage (deux cœurs, deux accès, le pare-feu) dessiné en PNG sans bibliothèque."""
    w, h = 480, 270
    px = bytearray(b"\xf4\xf7\xfa" * (w * h))

    def dot(x, y, c):
        if 0 <= x < w and 0 <= y < h:
            px[(y * w + x) * 3 : (y * w + x) * 3 + 3] = c

    def box(x0, y0, x1, y1, c, fill=None):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                edge = y in (y0, y0 + 1, y1, y1 - 1) or x in (x0, x0 + 1, x1, x1 - 1)
                if edge:
                    dot(x, y, c)
                elif fill:
                    dot(x, y, fill)

    def line(x0, y0, x1, y1, c):
        n = max(abs(x1 - x0), abs(y1 - y0))
        for i in range(n + 1):
            x, y = x0 + (x1 - x0) * i // n, y0 + (y1 - y0) * i // n
            for d in (0, 1):
                dot(x + d, y, c)

    ink, pink, soft = b"\x0a\x5c\x7a", b"\xff\x2e\x7e", b"\xe2\xed\xf1"
    for i, x in enumerate((30, 140, 290, 400)):
        box(x, 40, x + 70, 80, ink if i < 2 else b"\x46\x63\x6f", soft)
    for x in (65, 175):
        for x2 in (325, 435):
            line(x, 80, x2, 80, b"\xc9\xdd\xe4")
    line(65, 80, 240, 190, pink)
    line(175, 80, 240, 190, pink)
    box(195, 190, 285, 230, pink, b"\xff\xea\xf2")
    raw = b"".join(b"\x00" + bytes(px[y * w * 3 : (y + 1) * w * 3]) for y in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


async def collaboration(db) -> None:
    """Commentaires avec mention et pièces jointes, deux rapports planifiés sur le datacenter."""
    project = (await db.execute(select(Project).where(Project.code == "NTE-DC27"))).scalar_one()
    q = select(PlanNode).where(PlanNode.project_id == project.id)
    nodes = {n.title: n for n in (await db.execute(q)).scalars()}
    people = {u.display_name: u for u in (await db.execute(select(User))).scalars().all()}
    camille, thomas, karim = people["Camille Durand"], people["Thomas Lefèvre"], people["Karim Benali"]
    node = nodes["Préconfig. switchs cœur"]

    def at(days: int, hour: int, minute: int = 0) -> datetime:
        return datetime.fromisoformat(day(days, hour)).replace(minute=minute)

    def attach(c: NodeComment, name: str, mime: str, data: bytes, who: User) -> None:
        c.attachments.append(
            CommentAttachment(
                filename=name,
                mime=mime,
                size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                content=data,
                created_by=who.id,
                created_at=c.created_at,
            )
        )

    first = NodeComment(
        project_id=project.id,
        node_id=node.id,
        author_id=camille.id,
        body="@Thomas Lefèvre les deux cœurs sont en baie, salle B. Peux-tu pousser la config de base avant "
        "jeudi ? Je joins le schéma de câblage et le plan des ports.",
        mentions=[str(thomas.id)],
        created_at=at(-6, 9, 12),
    )
    attach(first, "cablage-salle-B.png", "image/png", schema_png(), camille)
    attach(
        first, "plan-ports-coeur.pdf", "application/pdf", b"%PDF-1.7\n% plan des ports (demo)\n" + b" " * 48000, camille
    )
    second = NodeComment(
        project_id=project.id,
        node_id=node.id,
        author_id=thomas.id,
        body="C'est poussé sur les deux cœurs. Configuration de référence jointe, VLAN 120 à 160 créés.",
        created_at=at(-5, 17, 40),
    )
    cfg = b"hostname SW-CORE-01\n!\nvlan 120-160\n!\ninterface Port-channel1\n description vers SW-CORE-02\n"
    attach(second, "SW-CORE-01-base.cfg", "text/plain", cfg, thomas)
    third = NodeComment(
        project_id=project.id,
        node_id=node.id,
        author_id=karim.id,
        body="Vérifié en console, le port-channel entre les deux cœurs monte bien. @Camille Durand on peut cocher.",
        mentions=[str(camille.id)],
        created_at=at(-5, 18, 5),
    )
    db.add_all([first, second, third])

    now = datetime.now(UTC)
    weekly = ScheduledReport(
        project_id=project.id,
        name="Point hebdo du lundi",
        frequency="weekly",
        weekday=0,
        hour=8,
        minute=0,
        timezone="Europe/Paris",
        lang="fr",
        content={"sections": ["kpi", "blocked", "late", "upcoming", "milestones", "done"], "formats": ["pdf", "xlsx"]},
        recipients={
            "users": [],
            "roles": ["chef_projet"],
            "emails": ["direction@aquilon-logistique.fr"],
            "teams_url": None,
            "webhook_url": None,
        },
        created_by=camille.id,
    )
    monthly = ScheduledReport(
        project_id=project.id,
        name="Bilan mensuel direction",
        frequency="monthly",
        monthday=1,
        hour=9,
        minute=0,
        timezone="Europe/Paris",
        lang="fr",
        content={"sections": ["kpi", "milestones", "acceptance"], "formats": ["pptx"]},
        recipients={
            "users": [str(people["Sophie Martin"].id)],
            "roles": [],
            "emails": [],
            "teams_url": None,
            "webhook_url": None,
        },
        created_by=camille.id,
    )
    for r in (weekly, monthly):
        r.next_run_at = scheduled.next_run(r, now)
    db.add_all([weekly, monthly])
    # Canaux ouverts pour que l'écran des rapports montre tout. Le serveur mail est fictif :
    # un envoi depuis la démo échoue proprement et le dit.
    await notify.save_config(
        db,
        notify.Config(
            email=True,
            teams=True,
            report_external=True,
            public_url="https://planning.demo.fr",
            smtp=notify.Smtp(host="smtp.demo.invalid", sender="planning@demo.fr"),
        ),
    )


async def main(password: str) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as db:
        users = {}
        for login, name in ACCOUNTS:
            u = User(email=f"{login}@demo.fr", display_name=name, password_hash=hash_password(password))
            u.is_admin = login == "admin"
            db.add(u)
            users[login] = u
        await db.flush()
        for build in (wifi, rachat, segmentation, datacenter):
            await transfer.restore(db, transfer.parse(build()), users["camille.durand"])
        await db.flush()
        await realise(db)
        await equipes(db, users)
        await recettes(db)
        await temps_et_dispos(db)
        await collaboration(db)
        await db.commit()
        await changements(db)
        await db.commit()
    print("Jeu de démonstration créé : 4 interventions, 6 comptes, 3 équipes.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1]))
