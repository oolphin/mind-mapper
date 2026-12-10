"""Temps passé : saisie par tâche, prévu / réel, feuille de temps et fichiers exportés.

Prévu
-----
La charge prévue d'une tâche, c'est sa durée dans la chronologie multipliée par le nombre de
personnes affectées (au moins une) : à deux pendant 3 h, on prévoit 6 h de travail. Un jalon ne
pèse rien. Une phase additionne ses sous-tâches, comme le temps passé.

Qui saisit
----------
- chacun saisit son propre temps sur les interventions où il peut faire avancer les tâches
  (technicien ou chef de projet) ;
- un chef de projet saisit pour toute personne qui travaille sur son intervention, ce qui
  couvre les intervenants sans connexion ;
- un manager d'équipe (ou un administrateur) saisit pour ses membres.

Une ligne par personne, tâche et jour : saisir deux fois le même jour additionne.
"""

import csv
import io
import uuid
from collections import defaultdict
from datetime import date

import xlsxwriter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import teams
from .availability import project_people
from .models import NodeAssignee, PlanNode, ProjectRole, TimeEntry, User
from .security import Action, is_allowed

MAX_DAY = 1440


async def spent_by_node(db: AsyncSession, project_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[uuid.UUID, int]]:
    """Minutes saisies par tâche puis par personne (seule source du temps passé, lue aussi par les coûts).
    Le temps d'une tâche partie à la corbeille n'est rattaché à rien et n'apparaît pas ici."""
    out: dict[uuid.UUID, dict[uuid.UUID, int]] = defaultdict(dict)
    if not project_ids:
        return out
    q = (
        select(TimeEntry.node_id, TimeEntry.user_id, func.sum(TimeEntry.minutes))
        .where(TimeEntry.project_id.in_(project_ids), TimeEntry.node_id.is_not(None))
        .group_by(TimeEntry.node_id, TimeEntry.user_id)
    )
    for nid, uid, total in (await db.execute(q)).all():
        out[nid][uid] = int(total or 0)
    return out


def split_minutes(total: int, last: date) -> list[tuple[date, int]]:
    """Découpe un temps global en journées de 24 h au plus, en remontant depuis le dernier jour."""
    out: list[tuple[date, int]] = []
    day = last
    while total > 0:
        chunk = min(total, MAX_DAY)
        out.append((day, chunk))
        total -= chunk
        day = date.fromordinal(day.toordinal() - 1)
    return out


async def can_log(db: AsyncSession, viewer: User, project_id: uuid.UUID, person_id: uuid.UUID) -> bool:
    """Le lecteur peut-il saisir du temps pour cette personne sur cette intervention ?"""
    role = await teams.role_on(db, project_id, viewer.id)
    if teams.admin_bypass(viewer):
        return True
    if person_id == viewer.id:
        return is_allowed(role, Action.update_progress)
    if role == ProjectRole.chef_projet:
        return True
    # Manager d'une équipe de la personne : il saisit pour elle s'il peut lui-même avancer des
    # tâches sur cette intervention (un lecteur ne saisit pour personne).
    return is_allowed(role, Action.update_progress) and await teams.person_access(db, viewer, person_id) == "full"


async def works_on(db: AsyncSession, project_id: uuid.UUID, person_id: uuid.UUID) -> bool:
    return person_id in await project_people(db, {project_id})


async def planned(db: AsyncSession, sched: dict) -> dict[uuid.UUID, int]:
    """Charge prévue en minutes par ligne de la chronologie (phases = somme des sous-tâches)."""
    items = sched["items"]
    ids = [i["id"] for i in items]
    rows = (await db.execute(select(NodeAssignee.node_id).where(NodeAssignee.node_id.in_(ids)))).scalars().all()
    count: dict = defaultdict(int)
    for nid in rows:
        count[nid] += 1
    parents = {i["parent_id"] for i in items if i["parent_id"]}
    parent_of = {i["id"]: i["parent_id"] for i in items}
    out: dict = defaultdict(int)
    for it in items:
        if it["id"] in parents or it["kind"] == "jalon":
            continue
        m = it["duration_min"] * max(1, count[it["id"]])
        cur = it["id"]
        seen = set()
        while cur is not None and cur not in seen:
            seen.add(cur)
            out[cur] += m
            cur = parent_of.get(cur)
    return dict(out)


def spent(entries: list[TimeEntry], nodes: list[PlanNode]) -> dict[uuid.UUID, int]:
    """Temps passé par tâche, remonté dans les tâches maîtres."""
    parent_of = {n.id: n.parent_id for n in nodes}
    out: dict = defaultdict(int)
    for e in entries:
        cur = e.node_id
        seen = set()
        while cur is not None and cur not in seen:
            seen.add(cur)
            out[cur] += e.minutes
            cur = parent_of.get(cur)
    return dict(out)


# --- Fichiers ---------------------------------------------------------------------------

HEAD = {
    "fr": ["Date", "Personne", "Intervention", "Tâche", "Temps (h)", "Minutes", "Commentaire"],
    "en": ["Date", "Person", "Intervention", "Task", "Time (h)", "Minutes", "Comment"],
}
SUMMARY_HEAD = {
    "fr": ["Tâche", "Prévu (h)", "Passé (h)", "Écart (h)", "Consommé (%)"],
    "en": ["Task", "Planned (h)", "Spent (h)", "Variance (h)", "Used (%)"],
}
SHEETS = {"fr": ("Temps passé", "Prévu et réel"), "en": ("Time spent", "Planned vs actual")}


def _safe(v):
    """Une cellule qui commence par = + - @ serait lue comme une formule par le tableur."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def rows_out(entries: list[dict]) -> list[list]:
    return [
        [
            e["day"].isoformat() if isinstance(e["day"], date) else e["day"],
            e["person"],
            e["project"],
            e["task"],
            round(e["minutes"] / 60, 2),
            e["minutes"],
            e.get("note") or "",
        ]
        for e in entries
    ]


def to_csv(entries: list[dict], lang: str) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(HEAD[lang])
    for r in rows_out(entries):
        w.writerow([_safe(c) for c in r])
    # BOM : Excel ouvre alors le fichier en UTF-8 sans demander
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(entries: list[dict], summary: list[dict] | None, lang: str, title: str) -> bytes:
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    wb.set_properties({"title": title, "author": "Mind Mapper"})
    bold = wb.add_format({"bold": True, "bg_color": "#E8EEF8", "border": 1})
    hours = wb.add_format({"num_format": "0.00"})
    pct = wb.add_format({"num_format": "0%"})
    ws = wb.add_worksheet(SHEETS[lang][0])
    ws.write_row(0, 0, HEAD[lang], bold)
    data = rows_out(entries)
    for i, r in enumerate(data, start=1):
        ws.write_row(i, 0, r[:4])
        ws.write_number(i, 4, r[4], hours)
        ws.write_number(i, 5, r[5])
        ws.write_string(i, 6, r[6])
    if data:
        ws.add_table(
            0,
            0,
            len(data),
            len(HEAD[lang]) - 1,
            {"columns": [{"header": h} for h in HEAD[lang]], "style": "Table Style Light 9"},
        )
    ws.set_column(0, 0, 12)
    ws.set_column(1, 3, 28)
    ws.set_column(4, 5, 10)
    ws.set_column(6, 6, 40)
    ws.freeze_panes(1, 0)
    if summary is not None:
        ws2 = wb.add_worksheet(SHEETS[lang][1])
        ws2.write_row(0, 0, SUMMARY_HEAD[lang], bold)
        for i, s in enumerate(summary, start=1):
            ws2.write_string(i, 0, ("    " * s["level"]) + s["title"])
            ws2.write_number(i, 1, round(s["planned"] / 60, 2), hours)
            ws2.write_number(i, 2, round(s["spent"] / 60, 2), hours)
            ws2.write_number(i, 3, round((s["spent"] - s["planned"]) / 60, 2), hours)
            if s["planned"]:
                ws2.write_number(i, 4, s["spent"] / s["planned"], pct)
        ws2.set_column(0, 0, 48)
        ws2.set_column(1, 4, 13)
        ws2.freeze_panes(1, 0)
    wb.close()
    return buf.getvalue()
