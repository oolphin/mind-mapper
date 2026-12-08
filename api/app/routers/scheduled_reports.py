"""Rapports planifiés d'une intervention : liste, réglage, aperçu et envoi immédiat.

Lire la liste demande le droit de lecture ; créer, modifier, supprimer ou envoyer un rapport
demande le droit de rédiger le rapport (chefs de projet). La logique est dans app/scheduled.py.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, notify, scheduled
from ..acceptance import project_people
from ..db import get_db
from ..deps import admin_bypass, client_ip, project_role, require
from ..models import Project, ScheduledReport, User
from ..security import Action, is_allowed

router = APIRouter(prefix="/projects", tags=["rapports planifiés"])


class Recipients(BaseModel):
    users: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    roles: list[Literal["chef_projet", "technicien", "lecteur"]] = Field(default_factory=list, max_length=3)
    emails: list[str] = Field(default_factory=list, max_length=50)
    teams_url: str | None = Field(default=None, max_length=1000)
    webhook_url: str | None = Field(default=None, max_length=1000)

    @field_validator("emails")
    @classmethod
    def _emails(cls, v: list[str]) -> list[str]:
        out = []
        for e in v:
            e = e.strip()
            if not e:
                continue
            if not scheduled.EMAIL_RE.match(e):
                raise ValueError(f"adresse mail invalide : {e}")
            if e.lower() not in {x.lower() for x in out}:
                out.append(e)
        return out


class Content(BaseModel):
    sections: list[Literal["kpi", "blocked", "late", "upcoming", "milestones", "done", "acceptance"]] = Field(
        default_factory=lambda: list(scheduled.DEFAULT_SECTIONS), max_length=7
    )
    formats: list[Literal["pdf", "xlsx", "pptx", "csv"]] = Field(default_factory=lambda: ["pdf"], max_length=4)


class ReportIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    enabled: bool = True
    frequency: Literal["daily", "weekly", "monthly"] = "weekly"
    weekday: int = Field(default=0, ge=0, le=6)
    monthday: int = Field(default=1, ge=1, le=28)
    hour: int = Field(default=8, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    timezone: str = Field(default="Europe/Paris", max_length=64)
    workdays: bool = True
    lang: Literal["fr", "en"] = "fr"
    content: Content = Content()
    theme: str | None = Field(default=None, max_length=60)
    recipients: Recipients = Recipients()
    version: int | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if scheduled.zone(v).key != v:
            raise ValueError("fuseau horaire inconnu")
        return v


class ReportOut(BaseModel):
    id: uuid.UUID
    name: str
    enabled: bool
    frequency: str
    weekday: int
    monthday: int
    hour: int
    minute: int
    timezone: str
    workdays: bool
    lang: str
    content: Content
    theme: str | None
    recipients: Recipients
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_status: str | None
    last_detail: str | None
    version: int


class Person(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    has_email: bool


class Channels(BaseModel):
    email: bool
    teams: bool
    webhook: bool
    external: bool


class ReportList(BaseModel):
    items: list[ReportOut]
    can_manage: bool
    people: list[Person]
    channels: Channels


class SendOut(BaseModel):
    status: str
    sent: int
    failed: list[str]
    notes: list[str]
    attachments: list[str]
    last_run_at: datetime | None


class Preview(BaseModel):
    subject: str
    body: str


def _out(r: ScheduledReport) -> ReportOut:
    return ReportOut(
        id=r.id,
        name=r.name,
        enabled=r.enabled,
        frequency=r.frequency,
        weekday=r.weekday,
        monthday=r.monthday,
        hour=r.hour,
        minute=r.minute,
        timezone=r.timezone,
        workdays=r.workdays,
        lang=r.lang,
        content=Content.model_validate(r.content or {}),
        theme=r.theme,
        recipients=Recipients.model_validate(r.recipients or {}),
        # SQLite rend des dates sans fuseau : elles sont en UTC.
        next_run_at=scheduled._aware(r.next_run_at),
        last_run_at=scheduled._aware(r.last_run_at),
        last_status=r.last_status,
        last_detail=r.last_detail,
        version=r.version,
    )


def _channels(cfg: notify.Config) -> Channels:
    return Channels(
        email=cfg.email and bool(cfg.smtp.host and cfg.smtp.sender),
        teams=cfg.teams,
        webhook=cfg.webhook,
        external=cfg.report_external,
    )


async def _get(db: AsyncSession, project_id: uuid.UUID, report_id: uuid.UUID) -> ScheduledReport:
    r = await db.get(ScheduledReport, report_id)
    if r is None or r.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rapport planifié introuvable")
    return r


def _url(url: str | None, cfg: notify.Config, https_only: bool) -> str | None:
    url = (url or "").strip() or None
    if url is None:
        return None
    try:
        notify.check_url(url, allow_private=cfg.allow_private, https_only=https_only, resolve=False)
    except notify.UnsafeTarget as e:
        raise HTTPException(422, f"Adresse refusée : {e}") from e
    return url


async def _apply(db: AsyncSession, r: ScheduledReport, body: ReportIn, project_id: uuid.UUID) -> None:
    cfg = await notify.load_config(db)
    rec = body.recipients
    people = await project_people(db, project_id)
    unknown = [u for u in rec.users if u not in people]
    if unknown:
        # Un administrateur sans rôle sur l'intervention peut tout de même la recevoir.
        admins = set((await db.execute(select(User.id).where(User.id.in_(unknown), User.is_admin))).scalars().all())
        if set(unknown) - admins:
            raise HTTPException(422, "Un destinataire doit avoir un rôle sur l'intervention")
    if rec.emails and not cfg.report_external:
        raise HTTPException(422, "L'envoi à des adresses sans compte n'est pas permis par l'administrateur")
    teams = _url(rec.teams_url, cfg, https_only=True)
    webhook = _url(rec.webhook_url, cfg, https_only=False)
    if not (rec.users or rec.roles or rec.emails or teams or webhook):
        raise HTTPException(422, "Choisissez au moins un destinataire")
    r.name = body.name.strip()
    r.enabled = body.enabled
    r.frequency, r.weekday, r.monthday = body.frequency, body.weekday, body.monthday
    r.hour, r.minute, r.timezone, r.workdays = body.hour, body.minute, body.timezone, body.workdays
    r.lang = body.lang
    r.content = body.content.model_dump()
    r.theme = (body.theme or "").strip() or None
    r.recipients = {
        "users": [str(u) for u in dict.fromkeys(rec.users)],
        "roles": list(dict.fromkeys(rec.roles)),
        "emails": rec.emails,
        "teams_url": teams,
        "webhook_url": webhook,
    }
    r.next_run_at = scheduled.next_run(r, datetime.now(UTC)) if r.enabled else None


def _audit_view(r: ScheduledReport) -> dict:
    rec = dict(r.recipients or {})
    # Les adresses de webhook contiennent souvent un secret : seul l'hôte va au journal.
    for k in ("teams_url", "webhook_url"):
        if rec.get(k):
            rec[k] = notify._redact(rec[k])
    return {
        "name": r.name,
        "enabled": r.enabled,
        "frequency": r.frequency,
        "at": f"{r.hour:02d}:{r.minute:02d} {r.timezone}",
        "content": r.content,
        "recipients": rec,
    }


@router.get("/{project_id}/scheduled-reports", response_model=ReportList)
async def list_reports(
    project_id: uuid.UUID, user: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    rows = (
        (
            await db.execute(
                select(ScheduledReport).where(ScheduledReport.project_id == project_id).order_by(ScheduledReport.name)
            )
        )
        .scalars()
        .all()
    )
    role = await project_role(db, project_id, user)
    can = is_allowed(role, Action.edit_report, is_admin=admin_bypass(user))
    people = await project_people(db, project_id)
    users = (
        (await db.execute(select(User).where(User.id.in_(people), User.is_active, User.deleted_at.is_(None))))
        .scalars()
        .all()
        if people
        else []
    )
    persons = sorted(
        (Person(id=u.id, name=u.display_name, role=people[u.id].value, has_email=bool(u.email)) for u in users),
        key=lambda p: p.name.lower(),
    )
    cfg = await notify.load_config(db)
    return ReportList(items=[_out(r) for r in rows], can_manage=can, people=persons, channels=_channels(cfg))


@router.post("/{project_id}/scheduled-reports", response_model=ReportOut, status_code=201)
async def create_report(
    project_id: uuid.UUID,
    body: ReportIn,
    request: Request,
    user: User = Depends(require(Action.edit_report)),
    db: AsyncSession = Depends(get_db),
):
    count = (
        await db.execute(
            select(func.count()).select_from(ScheduledReport).where(ScheduledReport.project_id == project_id)
        )
    ).scalar_one()
    if count >= scheduled.MAX_PER_PROJECT:
        raise HTTPException(422, "Trop de rapports planifiés sur cette intervention (20 au maximum)")
    r = ScheduledReport(project_id=project_id, created_by=user.id)
    await _apply(db, r, body, project_id)
    db.add(r)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="scheduled_report",
        object_id=r.id,
        after=_audit_view(r),
    )
    await db.commit()
    await db.refresh(r)
    return _out(r)


@router.put("/{project_id}/scheduled-reports/{report_id}", response_model=ReportOut)
async def update_report(
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    body: ReportIn,
    request: Request,
    user: User = Depends(require(Action.edit_report)),
    db: AsyncSession = Depends(get_db),
):
    r = await _get(db, project_id, report_id)
    if body.version is not None and body.version != r.version:
        raise HTTPException(409, "Ce rapport a été modifié entre-temps : rechargez la page")
    before = _audit_view(r)
    await _apply(db, r, body, project_id)
    r.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="scheduled_report",
        object_id=r.id,
        before=before,
        after=_audit_view(r),
    )
    await db.commit()
    await db.refresh(r)
    return _out(r)


@router.delete("/{project_id}/scheduled-reports/{report_id}", status_code=204)
async def delete_report(
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_report)),
    db: AsyncSession = Depends(get_db),
):
    r = await _get(db, project_id, report_id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="scheduled_report",
        object_id=r.id,
        before=_audit_view(r),
    )
    await db.delete(r)
    await db.commit()


@router.get("/{project_id}/scheduled-reports/{report_id}/preview", response_model=Preview)
async def preview(
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    _: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Le texte tel qu'il partirait maintenant, sans rien envoyer."""
    r = await _get(db, project_id, report_id)
    project = await db.get(Project, project_id)
    now = datetime.now(UTC)
    ds = await scheduled.dataset(db, r, project, now)
    text = await scheduled.compose(db, r, ds, now)
    return Preview(subject=text.subject, body=text.body)


@router.post("/{project_id}/scheduled-reports/{report_id}/send", response_model=SendOut)
async def send_now(
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    user: User = Depends(require(Action.edit_report)),
    db: AsyncSession = Depends(get_db),
):
    """Envoie le rapport tout de suite, sans changer la date du prochain envoi."""
    r = await _get(db, project_id, report_id)
    res = await scheduled.run(db, r, actor=user)
    return SendOut(
        status=res.status,
        sent=res.sent,
        failed=res.failed,
        notes=res.notes,
        attachments=res.attachments,
        last_run_at=scheduled._aware(r.last_run_at),
    )
