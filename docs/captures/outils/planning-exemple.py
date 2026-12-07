"""Fabrique le planning Excel fictif utilisé pour la capture « créer depuis un document »."""

import os
import sys
import tempfile

from openpyxl import Workbook
from openpyxl.styles import Font

wb = Workbook()
ws = wb.active
ws.title = "Planning"
ws.append(["N°", "Phase", "Tâche", "Responsable", "Date", "Critique", "Contrôles"])
rows = [
    (
        "1",
        "Préparation",
        "Inventaire des postes",
        "Julie Moreau",
        "03/05/2027",
        "",
        "Export GLPI;Postes hors parc identifiés",
    ),
    (
        "2",
        "",
        "Master Windows 11 validé",
        "Julie Moreau",
        "10/05/2027",
        "oui",
        "Pilote 10 postes;Applications métier OK",
    ),
    ("3", "", "Planning par service", "Camille Durand", "12/05/2027", "", ""),
    ("4", "Déploiement", "Comptabilité (18 postes)", "Karim Benali", "18/05/2027", "", "Profils migrés;Imprimantes"),
    ("5", "", "Logistique (42 postes)", "Karim Benali", "25/05/2027", "", "Profils migrés;Douchettes testées"),
    (
        "6",
        "",
        "Direction (9 postes)",
        "Julie Moreau",
        "27/05/2027",
        "oui",
        "Données chiffrées;Accompagnement individuel",
    ),
    (
        "7",
        "Clôture",
        "Reprise des anciens postes",
        "Nicolas Petit",
        "04/06/2027",
        "",
        "Effacement certifié;Bordereau DEEE",
    ),
    ("8", "", "Bilan avec les utilisateurs", "Camille Durand", "08/06/2027", "", ""),
]
for r in rows:
    ws.append(r)
for c in ws[1]:
    c.font = Font(bold=True)
wb.save(
    sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), "planning-renouvellement-postes.xlsx")
)
