"""Demandes de changement : circuit d'approbation, fenêtres de maintenance et périodes de gel.

Cycle
-----
1. Brouillon : le demandeur (technicien ou chef de projet) décrit le changement, son analyse
   de risque et d'impact, le retour arrière, les tests et le créneau prévu.
2. Soumis : les approbateurs donnent leur avis. Un changement standard est pré-approuvé : il
   passe directement à « approuvé ». Un refus, avec son motif, arrête le passage.
3. Approuvé : l'intervention peut avoir lieu. Le premier démarrage d'une tâche (carte ou jour J)
   le fait passer « en cours ».
4. Terminé : on note le résultat (réussi, partiel, échec, retour arrière) et le bilan.

Revoir un changement soumis, refusé ou approuvé le renvoie en brouillon avec un nouveau
passage : les avis déjà donnés tombent, puisque le changement a bougé. On peut l'annuler
tant qu'il n'a pas commencé.

Qui approuve
------------
- les approbateurs désignés sur la demande, s'il y en a : ils doivent tous être d'accord ;
- sinon le comité (CAB) de la Personnalisation, avec le quorum choisi ;
- sinon les chefs de projet de l'intervention, avec le même quorum ;
- l'administrateur qui voit toutes les interventions, dans tous les cas.

Le demandeur ne s'approuve pas lui-même, sauf s'il a été désigné nommément. Un changement
urgent (CAB d'urgence) passe avec un seul avis favorable.

Créneau
-------
Les fenêtres de maintenance et les périodes de gel valent pour toutes les interventions, ou
pour une seule. Une période de gel bloque la soumission d'un changement standard ou normal
(réglable) ; un changement urgent passe, avec un avertissement. Hors de toute fenêtre de
maintenance, la demande reçoit un avertissement, sans être bloquée.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import custom
from .acceptance import leads
from .models import ChangeRequest, ChangeWindow, User
from .teams import admin_bypass

CATEGORIES = ("standard", "normal", "urgent")
STATES = ("brouillon", "soumis", "approuve", "refuse", "en_cours", "termine", "annule")
OUTCOMES = ("succes", "partiel", "echec", "retour_arriere")
# États où le changement occupe son créneau (pour les chevauchements)
ACTIVE = ("soumis", "approuve", "en_cours")
WEEK = timedelta(days=7)
MAX_OCCURRENCES = 400


def now() -> datetime:
    return datetime.now(UTC)


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def risk_level(probability: int, impact: int) -> str:
    """Niveau de risque d'après la matrice 5 × 5 : faible, moyen, élevé, critique."""
    score = probability * impact
    if score >= 15:
        return "critique"
    if score >= 9:
        return "eleve"
    if score >= 4:
        return "moyen"
    return "faible"


# --- Approbateurs -------------------------------------------------------------------------------


def _uuids(values) -> set[uuid.UUID]:
    out = set()
    for v in values or []:
        try:
            out.add(uuid.UUID(str(v)))
        except ValueError:
            continue
    return out


def designated(ch: ChangeRequest) -> set[uuid.UUID]:
    return _uuids(ch.approvers)


@dataclass
class Board:
    """Qui approuve un changement, et combien d'avis favorables il faut."""

    people: set[uuid.UUID]
    needed: int
    source: str  # designes, cab, chefs


async def board(db: AsyncSession, ch: ChangeRequest, policy: custom.ChangePolicy | None = None) -> Board:
    # Le demandeur ne s'approuve jamais lui-même, même désigné avant ce contrôle.
    mine = {ch.requested_by} if ch.requested_by else set()
    chosen = designated(ch) - mine
    if ch.category == "urgent":
        needed_fixed = 1
    else:
        needed_fixed = None
    if chosen:
        return Board(chosen, needed_fixed or len(chosen), "designes")
    policy = policy or await custom.load(db, "changes")
    cab = await active_accounts(db, _uuids(policy.cab)) - mine
    if cab:
        return Board(cab, needed_fixed or min(policy.quorum, len(cab)), "cab")
    chefs = await leads(db, ch.project_id) - mine
    return Board(chefs, needed_fixed or max(1, min(policy.quorum, len(chefs))), "chefs")


async def active_accounts(db: AsyncSession, ids: set[uuid.UUID]) -> set[uuid.UUID]:
    if not ids:
        return set()
    q = select(User.id).where(User.id.in_(ids), User.is_active, User.has_login, User.deleted_at.is_(None))
    return set((await db.execute(q)).scalars())


async def can_decide(db: AsyncSession, ch: ChangeRequest, user: User, b: Board | None = None) -> bool:
    if ch.state != "soumis":
        return False
    if admin_bypass(user):
        return True
    b = b or await board(db, ch)
    return user.id in b.people


def tally(ch: ChangeRequest) -> tuple[int, int]:
    """Avis favorables et défavorables du passage en cours."""
    yes = sum(1 for a in ch.approvals or [] if a.get("decision") == "approuve")
    no = sum(1 for a in ch.approvals or [] if a.get("decision") == "refuse")
    return yes, no


def log(ch: ChangeRequest, user: User | None, action: str, comment: str | None = None, **extra: Any) -> None:
    """Ajoute une étape à l'historique (nouvelle liste pour que SQLAlchemy voie le changement)."""
    entry = {
        "at": now().isoformat(),
        "by": str(user.id) if user else None,
        "action": action,
        "state": ch.state,
        "round": ch.round,
    }
    if comment:
        entry["comment"] = comment
    entry |= extra
    ch.history = [*(ch.history or []), entry]


def brief(ch: ChangeRequest) -> dict[str, Any]:
    return {
        "id": str(ch.id),
        "ref": ref(ch),
        "title": ch.title,
        "state": ch.state,
        "category": ch.category,
        "planned_start": ch.planned_start.isoformat() if ch.planned_start else None,
        "planned_end": ch.planned_end.isoformat() if ch.planned_end else None,
    }


def ref(ch: ChangeRequest) -> str:
    return f"RFC-{ch.number:03d}"


# --- Fenêtres et gel ----------------------------------------------------------------------------


def occurrences(w: ChangeWindow, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    """Créneaux de la fenêtre qui touchent [start, end]. Une fenêtre hebdomadaire se répète
    chaque semaine à partir de sa première date, jusqu'à « until »."""
    a, b = aware(w.starts_at), aware(w.ends_at)
    if a is None or b is None or b <= a:
        return []
    if not w.weekly:
        return [(a, b)] if a < end and b > start else []
    until = aware(w.until)
    # Première semaine qui peut encore toucher la plage
    k = max(0, int((start - b) / WEEK))
    out = []
    while len(out) < MAX_OCCURRENCES:
        s, e = a + k * WEEK, b + k * WEEK
        if s >= end or (until and s > until):
            break
        if e > start:
            out.append((s, e))
        k += 1
    return out


@dataclass
class Issue:
    code: str  # dates, gel, hors_fenetre, chevauchement, prevenance
    blocking: bool
    detail: str = ""
    at: datetime | None = None


def check_slot(
    ch: ChangeRequest,
    windows: list[ChangeWindow],
    others: list[ChangeRequest],
    policy: custom.ChangePolicy,
    when: datetime | None = None,
) -> list[Issue]:
    """Ce qui cloche dans le créneau prévu. Fonction pure, testée telle quelle."""
    start, end = aware(ch.planned_start), aware(ch.planned_end)
    if start is None or end is None:
        return [Issue("dates", True, "")]
    if end <= start:
        return [Issue("dates", True, "fin")]
    out: list[Issue] = []
    for w in windows:
        if w.kind != "gel":
            continue
        hits = occurrences(w, start, end)
        if hits:
            blocking = policy.freeze_blocks and ch.category != "urgent"
            out.append(Issue("gel", blocking, w.title, hits[0][0]))
    maint = [w for w in windows if w.kind == "maintenance"]
    if maint:
        inside = any(s <= start and end <= e for w in maint for s, e in occurrences(w, start, end))
        if not inside:
            out.append(Issue("hors_fenetre", False, ""))
    for o in others:
        if o.id == ch.id or o.state not in ACTIVE:
            continue
        os_, oe = aware(o.planned_start), aware(o.planned_end)
        if os_ and oe and os_ < end and oe > start:
            out.append(Issue("chevauchement", False, ref(o) if o.project_id == ch.project_id else "", os_))
    if ch.category == "normal" and policy.lead_days:
        ref_time = aware(ch.submitted_at) if ch.state != "brouillon" and ch.submitted_at else (when or now())
        if start - ref_time < timedelta(days=policy.lead_days):
            out.append(Issue("prevenance", False, str(policy.lead_days)))
    return out


async def windows_for(db: AsyncSession, project_id: uuid.UUID | None) -> list[ChangeWindow]:
    q = select(ChangeWindow).where(
        ChangeWindow.project_id.is_(None)
        if project_id is None
        else (ChangeWindow.project_id.is_(None)) | (ChangeWindow.project_id == project_id)
    )
    return list((await db.execute(q.order_by(ChangeWindow.starts_at))).scalars())


async def slot_issues(db: AsyncSession, ch: ChangeRequest, policy: custom.ChangePolicy | None = None) -> list[Issue]:
    policy = policy or await custom.load(db, "changes")
    windows = await windows_for(db, ch.project_id)
    start, end = aware(ch.planned_start), aware(ch.planned_end)
    others: list[ChangeRequest] = []
    if start and end and end > start:
        q = select(ChangeRequest).where(
            ChangeRequest.state.in_(ACTIVE),
            ChangeRequest.planned_start < end,
            ChangeRequest.planned_end > start,
            ChangeRequest.id != ch.id,
        )
        others = list((await db.execute(q)).scalars())
    return check_slot(ch, windows, others, policy)


# --- Lien avec le jour J ------------------------------------------------------------------------


async def project_changes(db: AsyncSession, project_id: uuid.UUID) -> list[ChangeRequest]:
    q = select(ChangeRequest).where(ChangeRequest.project_id == project_id).order_by(ChangeRequest.number)
    return list((await db.execute(q)).scalars())


def ready_for_dayj(changes: list[ChangeRequest]) -> bool:
    """Au moins un changement approuvé (ou déjà en cours) : on peut commencer."""
    return any(c.state in ("approuve", "en_cours") for c in changes)


async def on_task_started(db: AsyncSession, project_id: uuid.UUID, user: User | None) -> list[ChangeRequest]:
    """Une tâche démarre : les changements approuvés de l'intervention passent « en cours »."""
    started = []
    for ch in await project_changes(db, project_id):
        if ch.state == "approuve":
            ch.state = "en_cours"
            ch.started_at = now()
            log(ch, user, "start", auto=True)
            started.append(ch)
    return started
