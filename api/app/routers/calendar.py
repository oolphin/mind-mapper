"""Abonnements d'agenda : gestion depuis « Mon compte » et flux ICS public par jeton.

Le flux est lu par Outlook, Google Agenda ou Thunderbird, qui ne savent pas ouvrir de session :
l'adresse porte donc un jeton secret. Seule son empreinte est gardée en base ; il n'est montré
qu'une fois, à la création ou au renouvellement. Le révoquer coupe l'accès tout de suite.

À chaque lecture, les droits sont revérifiés : compte désactivé, personne retirée de
l'intervention ou intervention à la corbeille, et le flux ne montre plus rien.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, calendar_ics, notify, teams
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user
from ..models import CalendarFeed, Project, User
from ..security import new_token, token_digest

me = APIRouter(prefix="/me/calendars", tags=["agenda"])
public = APIRouter(prefix="/calendar", tags=["agenda"])

MAX_FEEDS = 20
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,128}$")


class FeedOptions(BaseModel):
    tasks: bool = True
    milestones: bool = True
    done: bool = True
    window: bool = True
    alarm: int = Field(default=0, ge=0, le=10080)


class FeedIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scope: Literal["mine", "project"] = "mine"
    project_id: uuid.UUID | None = None
    options: FeedOptions = FeedOptions()


class FeedOut(BaseModel):
    id: uuid.UUID
    name: str
    scope: str
    project_id: uuid.UUID | None
    project_code: str | None
    options: FeedOptions
    created_at: datetime
    last_used_at: datetime | None


class FeedCreated(FeedOut):
    # Chemin du flux, à préfixer par l'adresse du serveur. Montré une seule fois.
    path: str


class ProjectRef(BaseModel):
    id: uuid.UUID
    code: str
    title: str


class FeedList(BaseModel):
    items: list[FeedOut]
    projects: list[ProjectRef]
    public_url: str


async def _projects(db: AsyncSession, user: User) -> list[Project]:
    q = select(Project).where(Project.deleted_at.is_(None)).order_by(Project.code)
    rows = (await db.execute(q)).scalars().all()
    if admin_bypass(user):
        return list(rows)
    roles = await teams.project_roles(db, user.id)
    return [p for p in rows if p.id in roles]


async def _out(db: AsyncSession, f: CalendarFeed) -> FeedOut:
    code = (await db.get(Project, f.project_id)).code if f.project_id else None
    return FeedOut(
        id=f.id,
        name=f.name,
        scope=f.scope,
        project_id=f.project_id,
        project_code=code,
        options=FeedOptions.model_validate(f.options or {}),
        created_at=f.created_at,
        last_used_at=f.last_used_at,
    )


async def _mine(db: AsyncSession, user: User, feed_id: uuid.UUID) -> CalendarFeed:
    f = await db.get(CalendarFeed, feed_id)
    if f is None or f.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Abonnement introuvable")
    return f


def _path(token: str) -> str:
    return f"/api/calendar/{token}.ics"


@me.get("", response_model=FeedList)
async def list_feeds(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        (await db.execute(select(CalendarFeed).where(CalendarFeed.user_id == user.id).order_by(CalendarFeed.name)))
        .scalars()
        .all()
    )
    cfg = await notify.load_config(db)
    return FeedList(
        items=[await _out(db, f) for f in rows],
        projects=[ProjectRef(id=p.id, code=p.code, title=p.title) for p in await _projects(db, user)],
        public_url=cfg.public_url.rstrip("/"),
    )


@me.post("", response_model=FeedCreated, status_code=201)
async def create_feed(
    body: FeedIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    count = (
        await db.execute(select(func.count()).select_from(CalendarFeed).where(CalendarFeed.user_id == user.id))
    ).scalar_one()
    if count >= MAX_FEEDS:
        raise HTTPException(422, "20 abonnements d'agenda au maximum par personne")
    project_id = None
    if body.scope == "project":
        if body.project_id is None or body.project_id not in {p.id for p in await _projects(db, user)}:
            raise HTTPException(422, "Choisissez une intervention dont vous êtes membre")
        project_id = body.project_id
    token, digest = new_token()
    f = CalendarFeed(
        user_id=user.id,
        token_hash=digest,
        scope=body.scope,
        project_id=project_id,
        name=body.name.strip(),
        options=body.options.model_dump(),
        created_at=datetime.now(UTC),
    )
    db.add(f)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="calendar_feed",
        object_id=f.id,
        after={"scope": f.scope, "project_id": str(project_id) if project_id else None},
    )
    await db.commit()
    return FeedCreated(**(await _out(db, f)).model_dump(), path=_path(token))


@me.put("/{feed_id}", response_model=FeedOut)
async def update_feed(
    feed_id: uuid.UUID, body: FeedIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """Nom et options seulement : changer de périmètre, c'est créer un autre abonnement."""
    f = await _mine(db, user, feed_id)
    f.name = body.name.strip()
    f.options = body.options.model_dump()
    await db.commit()
    return await _out(db, f)


@me.post("/{feed_id}/renew", response_model=FeedCreated)
async def renew_feed(
    feed_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """Nouvelle adresse : l'ancienne cesse aussitôt de marcher (lien partagé par erreur…)."""
    f = await _mine(db, user, feed_id)
    token, f.token_hash = new_token()
    f.last_used_at = None
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="renew", object_type="calendar_feed", object_id=f.id
    )
    await db.commit()
    return FeedCreated(**(await _out(db, f)).model_dump(), path=_path(token))


@me.delete("/{feed_id}", status_code=204)
async def delete_feed(
    feed_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    f = await _mine(db, user, feed_id)
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="revoke", object_type="calendar_feed", object_id=f.id
    )
    await db.delete(f)
    await db.commit()


def _ics(text: str, name: str) -> Response:
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", name)[:60] or "agenda"
    return Response(
        text.encode(),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'inline; filename="{safe}.ics"', "Cache-Control": "private, max-age=300"},
    )


@public.get("/{token}.ics")
async def feed(token: str, db: AsyncSession = Depends(get_db)):
    # Même réponse pour un jeton mal formé, inconnu ou révoqué : rien n'est révélé.
    if not TOKEN_RE.match(token):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agenda introuvable")
    f = (
        await db.execute(select(CalendarFeed).where(CalendarFeed.token_hash == token_digest(token)))
    ).scalar_one_or_none()
    user = await db.get(User, f.user_id) if f else None
    if f is None or user is None or not user.is_active or user.deleted_at is not None or not user.has_login:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agenda introuvable")
    now = datetime.now(UTC)
    last = f.last_used_at
    if last is None or (last if last.tzinfo else last.replace(tzinfo=UTC)) < now - timedelta(minutes=10):
        f.last_used_at = now
        await db.commit()
    opts = calendar_ics.Options.of(f.options)
    lang = user.lang if user.lang in ("fr", "en") else "fr"
    cfg = await notify.load_config(db)
    allowed = await _projects(db, user)
    if f.scope == "project":
        project = next((p for p in allowed if p.id == f.project_id), None)
        events = await calendar_ics.project_feed(db, project, opts, lang, cfg) if project else []
        title = f"{project.code} · {project.title}" if project else f.name
    else:
        events = await calendar_ics.my_feed(db, user, allowed, opts, lang, cfg)
        title = f"{calendar_ics.LABELS[lang]['mine']} · {user.display_name}"
    events.sort(key=lambda e: e.start)
    return _ics(calendar_ics.render(title, events, now=now, alarm=opts.alarm), f.name)
