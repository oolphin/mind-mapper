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


def starter_tree(kind: str) -> list[tuple[str, list[tuple[str, bool]]]]:
    return _COMMON_START + _SPECIFIC.get(kind, _SPECIFIC["mixte"]) + _COMMON_END
