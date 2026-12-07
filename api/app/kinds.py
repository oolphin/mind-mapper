"""Types d'intervention et carte de départ proposée pour chacun.

Le re-IP n'est qu'un cas parmi d'autres : l'outil sert aussi aux migrations de serveurs,
de réseau, de postes, aux déménagements de site et aux migrations complètes d'une société
(fusion, rachat, changement de SI). Chaque type propose une carte de départ, que l'équipe
modifie ensuite librement.
"""

from typing import Literal

Kind = Literal["reip", "segmentation", "serveurs", "reseau", "securite", "wifi", "postes", "site", "societe", "mixte"]

LABELS: dict[str, str] = {
    "reip": "Re-IP / migration IP",
    "segmentation": "Segmentation réseau (VLAN, zones, filtrage)",
    "serveurs": "Migration de serveurs",
    "reseau": "Migration réseau (switchs, routeurs)",
    "securite": "Firewalls et sécurité",
    "wifi": "Wifi",
    "postes": "Postes de travail",
    "site": "Déménagement ou migration de site",
    "societe": "Migration complète de société / SI",
    "mixte": "Autre ou mixte",
}

# Phases communes, puis tâches propres au type : (phase, [(tâche, point clé)]).
_COMMON_START = [
    (
        "Cadrage",
        [
            ("Périmètre et objectifs validés", True),
            ("Inventaire de l'existant", False),
            ("Planning et fenêtres d'intervention", False),
        ],
    ),
]
_COMMON_END = [
    ("Recette et supervision", [("Tests de fonctionnement", True), ("Mise en supervision", False)]),
    ("Clôture", [("Livraison des plans et de la documentation", False), ("Rapport d'après intervention", True)]),
]

_SPECIFIC: dict[str, list[tuple[str, list[tuple[str, bool]]]]] = {
    "segmentation": [
        (
            "Conception",
            [
                ("Cartographie des flux existants", True),
                ("Zones et niveaux de confiance définis", True),
                ("Plan des VLAN et sous-réseaux cibles", True),
                ("Matrice des flux autorisés entre zones", True),
            ],
        ),
        (
            "Préparation",
            [
                ("Règles de filtrage et ACL rédigées", False),
                ("Configuration des switchs (VLAN, trunks, ports)", False),
                ("Routage inter-VLAN et passerelles", False),
                ("DHCP, DNS et relais mis à jour", False),
                ("Plan de retour arrière", True),
            ],
        ),
        (
            "Bascule par zone",
            [
                ("Migration des équipements dans leur VLAN", False),
                ("Activation du filtrage entre zones", True),
                ("Tests des flux critiques", True),
            ],
        ),
    ],
    "reip": [
        (
            "Préparation",
            [
                ("Plan d'adressage cible validé", True),
                ("Inventaire des équipements à re-adresser", False),
                ("Mise à jour DNS, DHCP et ACL préparée", False),
            ],
        ),
        (
            "Bascule",
            [
                ("Bascule des équipements réseau", False),
                ("Bascule des serveurs", False),
                ("Bascule des postes et imprimantes", False),
            ],
        ),
    ],
    "serveurs": [
        (
            "Préparation",
            [
                ("Matrice des flux et dépendances", True),
                ("Sauvegardes vérifiées", True),
                ("Environnement cible prêt", False),
            ],
        ),
        (
            "Migration",
            [("Migration des serveurs par lots", False), ("Bascule DNS", False), ("Plan de retour arrière prêt", True)],
        ),
    ],
    "reseau": [
        (
            "Préparation",
            [
                ("Configurations cibles prêtes", True),
                ("Matériel reçu et préconfiguré", False),
                ("Plan de câblage", False),
            ],
        ),
        ("Bascule", [("Remplacement des équipements", False), ("Validation des VLAN et du routage", True)]),
    ],
    "securite": [
        (
            "Préparation",
            [
                ("Règles de filtrage revues", True),
                ("Matrice des flux validée", True),
                ("VPN et accès distants recensés", False),
            ],
        ),
        ("Bascule", [("Mise en place des firewalls", False), ("Tests des flux critiques", True)]),
    ],
    "wifi": [
        ("Préparation", [("Étude de couverture", True), ("SSID et sécurité définis", False)]),
        ("Déploiement", [("Pose des bornes", False), ("Tests de couverture et d'itinérance", True)]),
    ],
    "postes": [
        (
            "Préparation",
            [
                ("Master et applications validés", True),
                ("Planning par service", False),
                ("Communication aux utilisateurs", False),
            ],
        ),
        ("Déploiement", [("Déploiement par vagues", False), ("Récupération des données utilisateurs", True)]),
    ],
    "site": [
        (
            "Préparation",
            [
                ("Visite technique du nouveau site", True),
                ("Liens opérateurs commandés", True),
                ("Plan d'implantation des baies", False),
            ],
        ),
        (
            "Déménagement",
            [
                ("Arrêt et démontage", False),
                ("Transport et remontage", False),
                ("Remise en service par ordre de priorité", True),
            ],
        ),
    ],
    "societe": [
        (
            "Préparation",
            [
                ("Cartographie des deux SI", True),
                ("Annuaires et messagerie : stratégie de fusion", True),
                ("Applications métier : plan de migration", False),
                ("Contrats et licences", False),
            ],
        ),
        (
            "Migration",
            [
                ("Interconnexion des réseaux", False),
                ("Migration des comptes et de la messagerie", True),
                ("Migration des données et applications", False),
                ("Bascule des postes", False),
            ],
        ),
    ],
    "mixte": [("Réalisation", [("Préparation", False), ("Réalisation", True)])],
}


# Version anglaise des libellés fournis d'origine (types, cartes de départ, modèles de check-list).
# Un libellé saisi par l'administrateur n'est jamais traduit : seuls ceux d'origine le sont.
EN: dict[str, str] = {
    # Types d'intervention
    "Re-IP / migration IP": "Re-IP / IP migration",
    "Segmentation réseau (VLAN, zones, filtrage)": "Network segmentation (VLANs, zones, filtering)",
    "Migration de serveurs": "Server migration",
    "Migration réseau (switchs, routeurs)": "Network migration (switches, routers)",
    "Firewalls et sécurité": "Firewalls and security",
    "Wifi": "Wi-Fi",
    "Postes de travail": "Workstations",
    "Déménagement ou migration de site": "Site move or migration",
    "Migration complète de société / SI": "Full company / IT migration",
    "Autre ou mixte": "Other or mixed",
    # Phases
    "Cadrage": "Scoping",
    "Recette et supervision": "Acceptance and monitoring",
    "Clôture": "Closure",
    "Conception": "Design",
    "Préparation": "Preparation",
    "Bascule par zone": "Cutover by zone",
    "Bascule": "Cutover",
    "Migration": "Migration",
    "Déploiement": "Rollout",
    "Déménagement": "Move",
    "Réalisation": "Execution",
    # Tâches des cartes de départ
    "Périmètre et objectifs validés": "Scope and objectives approved",
    "Inventaire de l'existant": "Inventory of the current setup",
    "Planning et fenêtres d'intervention": "Schedule and maintenance windows",
    "Tests de fonctionnement": "Functional tests",
    "Mise en supervision": "Add to monitoring",
    "Livraison des plans et de la documentation": "Hand over diagrams and documentation",
    "Rapport d'après intervention": "Post-intervention report",
    "Cartographie des flux existants": "Map of existing flows",
    "Zones et niveaux de confiance définis": "Zones and trust levels defined",
    "Plan des VLAN et sous-réseaux cibles": "Target VLAN and subnet plan",
    "Matrice des flux autorisés entre zones": "Matrix of allowed flows between zones",
    "Règles de filtrage et ACL rédigées": "Filtering rules and ACLs written",
    "Configuration des switchs (VLAN, trunks, ports)": "Switch configuration (VLANs, trunks, ports)",
    "Routage inter-VLAN et passerelles": "Inter-VLAN routing and gateways",
    "DHCP, DNS et relais mis à jour": "DHCP, DNS and relays updated",
    "Plan de retour arrière": "Rollback plan",
    "Migration des équipements dans leur VLAN": "Move devices into their VLAN",
    "Activation du filtrage entre zones": "Turn on filtering between zones",
    "Tests des flux critiques": "Test critical flows",
    "Plan d'adressage cible validé": "Target addressing plan approved",
    "Inventaire des équipements à re-adresser": "Inventory of devices to re-address",
    "Mise à jour DNS, DHCP et ACL préparée": "DNS, DHCP and ACL updates prepared",
    "Bascule des équipements réseau": "Cut over network devices",
    "Bascule des serveurs": "Cut over servers",
    "Bascule des postes et imprimantes": "Cut over workstations and printers",
    "Matrice des flux et dépendances": "Flow and dependency matrix",
    "Sauvegardes vérifiées": "Backups checked",
    "Environnement cible prêt": "Target environment ready",
    "Migration des serveurs par lots": "Migrate servers in batches",
    "Bascule DNS": "DNS cutover",
    "Plan de retour arrière prêt": "Rollback plan ready",
    "Configurations cibles prêtes": "Target configurations ready",
    "Matériel reçu et préconfiguré": "Hardware received and pre-configured",
    "Plan de câblage": "Cabling plan",
    "Remplacement des équipements": "Replace the devices",
    "Validation des VLAN et du routage": "Check VLANs and routing",
    "Règles de filtrage revues": "Filtering rules reviewed",
    "Matrice des flux validée": "Flow matrix approved",
    "VPN et accès distants recensés": "VPNs and remote access listed",
    "Mise en place des firewalls": "Install the firewalls",
    "Étude de couverture": "Coverage survey",
    "SSID et sécurité définis": "SSIDs and security defined",
    "Pose des bornes": "Mount the access points",
    "Tests de couverture et d'itinérance": "Coverage and roaming tests",
    "Master et applications validés": "Master image and applications approved",
    "Planning par service": "Schedule by department",
    "Communication aux utilisateurs": "User communication",
    "Déploiement par vagues": "Rollout in waves",
    "Récupération des données utilisateurs": "User data recovery",
    "Visite technique du nouveau site": "Site survey of the new location",
    "Liens opérateurs commandés": "Carrier links ordered",
    "Plan d'implantation des baies": "Rack layout plan",
    "Arrêt et démontage": "Shutdown and dismantling",
    "Transport et remontage": "Transport and reassembly",
    "Remise en service par ordre de priorité": "Bring services back by priority",
    "Cartographie des deux SI": "Map of both IT systems",
    "Annuaires et messagerie : stratégie de fusion": "Directories and email: merge strategy",
    "Applications métier : plan de migration": "Business applications: migration plan",
    "Contrats et licences": "Contracts and licences",
    "Interconnexion des réseaux": "Interconnect the networks",
    "Migration des comptes et de la messagerie": "Migrate accounts and email",
    "Migration des données et applications": "Migrate data and applications",
    "Bascule des postes": "Cut over workstations",
    # Modèles de check-list
    "Remplacement d'un switch": "Switch replacement",
    "Sauvegarde de la configuration actuelle": "Back up the current configuration",
    "Configuration cible chargée et vérifiée": "Target configuration loaded and checked",
    "Étiquetage des câbles et repérage des ports": "Label cables and map ports",
    "Remplacement physique": "Physical replacement",
    "Uplinks et trunks opérationnels": "Uplinks and trunks working",
    "VLAN et ports d'accès vérifiés": "VLANs and access ports checked",
    "Migration d'un serveur": "Server migration",
    "Sauvegarde vérifiée et restaurable": "Backup checked and restorable",
    "Utilisateurs prévenus de l'interruption": "Users told about the downtime",
    "Services arrêtés proprement": "Services stopped cleanly",
    "Migration ou bascule effectuée": "Migration or cutover done",
    "Services redémarrés et testés": "Services restarted and tested",
    "DNS et supervision mis à jour": "DNS and monitoring updated",
    "Re-IP d'un équipement": "Re-IP of a device",
    "Nouvelle adresse réservée (DHCP/IPAM)": "New address reserved (DHCP/IPAM)",
    "Enregistrements DNS préparés": "DNS records prepared",
    "Changement d'adresse effectué": "Address change done",
    "Accès et flux testés": "Access and flows tested",
    "Ancienne adresse libérée": "Old address released",
    "Bascule d'une zone (segmentation)": "Zone cutover (segmentation)",
    "Équipements de la zone recensés": "Devices in the zone listed",
    "Règles de filtrage de la zone prêtes": "Zone filtering rules ready",
    "Ports basculés dans le nouveau VLAN": "Ports moved to the new VLAN",
    "Flux autorisés testés": "Allowed flows tested",
    "Flux interdits bien bloqués": "Forbidden flows actually blocked",
    "Recette et clôture": "Acceptance and closure",
    "Tests fonctionnels validés par le client": "Functional tests signed off by the client",
    "Supervision au vert": "Monitoring all green",
    "Documentation et plans mis à jour": "Documentation and diagrams updated",
    "Procès-verbal de recette signé": "Acceptance report signed",
    # États des tâches
    "À faire": "To do",
    "En cours": "In progress",
    "Terminé": "Done",
    "Bloqué": "Blocked",
    # Contenus créés à l'import d'un document
    "Points à vérifier": "Items to check",
    "Intervention importée": "Imported intervention",
    "Bascule du plan d'adressage importé": "Cutover of the imported addressing plan",
    "Sans titre": "Untitled",
}


def en(text: str) -> str:
    return EN.get(text, text)


def starter_tree(kind: str, lang: str = "fr") -> list[tuple[str, list[tuple[str, bool]]]]:
    tree = _COMMON_START + _SPECIFIC.get(kind, _SPECIFIC["mixte"]) + _COMMON_END
    if lang != "en":
        return tree
    return [(en(phase), [(en(t), k) for t, k in tasks]) for phase, tasks in tree]


def label(kind: str, lang: str = "fr") -> str:
    text = LABELS.get(kind, kind)
    return en(text) if lang == "en" else text
