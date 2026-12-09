"""Bibliothèque de modèles d'intervention.

Un modèle, c'est une intervention réussie qu'on garde pour la refaire : sa carte, ses
check-lists, ses dépendances et ses livrables, et au choix son plan d'adressage et les
personnes affectées. On le range au format d'export habituel (app/transfer.py), remis à zéro :
toutes les tâches repassent « à faire », les cases sont décochées, les incidents et le rapport
ne sont pas repris.

Les échéances sont gardées en décalage par rapport au début de la fenêtre d'intervention : une
tâche prévue deux heures après le début le sera aussi dans l'intervention créée depuis le modèle,
si on lui donne une date de début.

Pour partager un modèle entre équipes ou installations, on l'exporte dans un fichier
« mind-mapper-modele » qui enveloppe le contenu au format d'export d'intervention.
"""

import copy
from datetime import UTC, datetime, timedelta
from typing import Any

from . import transfer

FORMAT = "mind-mapper-modele"
VERSION = 1

# Champs propres au modèle, ajoutés au format d'export (ignorés par transfer.parse).
OFFSET = "offset_minutes"


def _dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _minutes(a: datetime | None, b: datetime | None) -> int | None:
    if a is None or b is None:
        return None
    return round((b - a).total_seconds() / 60)


def from_export(data: dict[str, Any], *, include_people: bool, include_addressing: bool) -> dict[str, Any]:
    """Transforme le contenu d'un export d'intervention en contenu de modèle, remis à zéro."""
    src = copy.deepcopy(data)
    project = src.get("project", {})
    start = _dt(project.get("window_start"))
    end = _dt(project.get("window_end"))
    rollback = _dt(project.get("rollback_deadline"))

    nodes = []
    for n in src.get("nodes", []):
        node = {
            "ref": n["ref"],
            "parent": n.get("parent"),
            "position": n.get("position", 0),
            "kind": n["kind"],
            "title": n["title"],
            "description": n.get("description"),
            "status": "a_faire",
            "due_at": None,
            "is_key_point": n.get("is_key_point", False),
            "x": n.get("x"),
            "y": n.get("y"),
            "assignees": n.get("assignees", []) if include_people else [],
            **({"checklist_columns": n["checklist_columns"]} if n.get("checklist_columns") else {}),
            # Module Coûts : le prévu sert de base au prochain chantier, le réel repart de zéro.
            **({"cost_planned": n["cost_planned"]} if n.get("cost_planned") is not None else {}),
            "checklist": [
                {
                    "label": c["label"],
                    "is_blocking": c.get("is_blocking", False),
                    "is_done": False,
                    "done_at": None,
                    **({"cells": c["cells"]} if c.get("cells") else {}),
                }
                for c in n.get("checklist", [])
            ],
        }
        offset = _minutes(start, _dt(n.get("due_at")))
        if offset is not None:
            node[OFFSET] = offset
        nodes.append(node)

    people = src.get("people", []) if include_people else []
    out: dict[str, Any] = {
        "format": transfer.FORMAT,
        "version": transfer.VERSION,
        "project": {
            "code": project.get("code", "MODELE"),
            "title": project.get("title", ""),
            "kind": project.get("kind", "mixte"),
            "status": "a_faire",
            "window_start": None,
            "window_end": None,
            "rollback_deadline": None,
            "window_minutes": _minutes(start, end),
            "rollback_minutes": _minutes(start, rollback),
        },
        "people": people,
        "nodes": nodes,
        "dependencies": src.get("dependencies", []),
        "plans": src.get("plans", []) if include_addressing else [],
        "assets": src.get("assets", []) if include_addressing else [],
        "mappings": [
            {**m, "status": "a_faire", "switched_at": None} for m in src.get("mappings", []) if include_addressing
        ],
        "deliverables": [
            {
                "kind": d.get("kind", "autre"),
                "title": d["title"],
                "status": "brouillon",
                "owner": d.get("owner") if include_people else None,
            }
            for d in src.get("deliverables", [])
        ],
        "incidents": [],
        "report": None,
    }
    return out


def instantiate(content: dict[str, Any], *, code: str, title: str, window_start: datetime | None) -> dict[str, Any]:
    """Contenu prêt à importer pour créer une intervention depuis un modèle."""
    data = copy.deepcopy(content)
    project = data.setdefault("project", {})
    project["code"] = code
    project["title"] = title
    start = window_start if window_start is None or window_start.tzinfo else window_start.replace(tzinfo=UTC)

    def shifted(minutes: Any) -> str | None:
        if start is None or not isinstance(minutes, int | float):
            return None
        return (start + timedelta(minutes=minutes)).isoformat()

    project["window_start"] = start.isoformat() if start else None
    project["window_end"] = shifted(project.pop("window_minutes", None))
    project["rollback_deadline"] = shifted(project.pop("rollback_minutes", None))
    for n in data.get("nodes") or []:
        if not isinstance(n, dict):
            continue
        n["due_at"] = shifted(n.pop(OFFSET, None))
    return data


def stats(content: dict[str, Any]) -> dict[str, int]:
    nodes = content.get("nodes", [])
    return {
        "tasks": len(nodes),
        "checklist_items": sum(len(n.get("checklist", [])) for n in nodes),
        "dependencies": len(content.get("dependencies", [])),
        "people": len(content.get("people", [])),
        "plans": len(content.get("plans", [])),
        "mappings": len(content.get("mappings", [])),
        "deliverables": len(content.get("deliverables", [])),
    }


def wrap(name: str, description: str | None, kind: str, content: dict[str, Any]) -> dict[str, Any]:
    """Fichier de partage d'un modèle."""
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": datetime.now(UTC).isoformat(),
        "name": name,
        "description": description,
        "kind": kind,
        "content": content,
    }


def unwrap(raw: Any) -> tuple[str | None, str | None, dict[str, Any]]:
    """Lit un fichier de modèle, ou un export d'intervention qu'on transforme en modèle.

    Renvoie (nom, description, contenu). Le contenu est vérifié avec les règles de l'import
    d'intervention ; lève transfer.ImportProblem si le fichier ne convient pas.
    """
    if isinstance(raw, dict) and raw.get("format") == transfer.FORMAT:
        # Export d'intervention : on garde tout sauf l'avancement, comme à l'enregistrement d'un modèle.
        transfer.parse(copy.deepcopy(raw))
        content = from_export(raw, include_people=True, include_addressing=True)
        return None, None, content
    if not isinstance(raw, dict) or raw.get("format") != FORMAT:
        raise transfer.ImportProblem(["ce fichier n'est ni un modèle ni un export d'intervention Mind Mapper"])
    version = raw.get("version")
    if not isinstance(version, int) or version < 1:
        raise transfer.ImportProblem(["version du fichier illisible"])
    if version > VERSION:
        raise transfer.ImportProblem(
            [
                f"modèle au format {version}, plus récent que cette installation (format {VERSION}) : "
                "mettez Mind Mapper à jour avant d'importer"
            ]
        )
    content = raw.get("content")
    if not isinstance(content, dict):
        raise transfer.ImportProblem(["contenu du modèle manquant"])
    name = raw.get("name") if isinstance(raw.get("name"), str) else None
    description = raw.get("description") if isinstance(raw.get("description"), str) else None
    # Le contenu suit le format d'export : mêmes vérifications, mêmes montées de version.
    checked = check(content)
    return name, description, checked


def check(content: dict[str, Any]) -> dict[str, Any]:
    """Vérifie un contenu de modèle et le renvoie au format courant, champs du modèle compris."""
    if not isinstance(content.get("project"), dict) or not isinstance(content.get("nodes", []), list):
        raise transfer.ImportProblem(["contenu du modèle illisible"])
    title = str(content["project"].get("title") or "Modèle")
    transfer.parse(instantiate(content, code="MODELE", title=title, window_start=None))
    version = content.get("version")
    if isinstance(version, int) and version < transfer.VERSION:
        upgraded = copy.deepcopy(content)
        while upgraded["version"] < transfer.VERSION:
            upgraded = transfer.UPGRADES[upgraded["version"]](upgraded)
            upgraded["version"] += 1
        return upgraded
    return copy.deepcopy(content)
