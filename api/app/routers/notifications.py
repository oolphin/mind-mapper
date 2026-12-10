"""Notifications : la cloche de chaque personne, ses réglages, et les canaux ouverts par l'administrateur."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, notify
from ..db import get_db
from ..deps import client_ip, current_user, require_admin, sudo
from ..models import Notification, NotifyPref, Project, User
from ..schemas import Email

me = APIRouter(prefix="/me", tags=["notifications"])
admin = APIRouter(prefix="/admin/notifications", tags=["admin"], dependencies=[Depends(sudo)])

KEEP_DAYS = 60
MAX_LIST = 50


# --- La cloche -----------------------------------------------------------------------------


class NotificationOut(BaseModel):
    id: uuid.UUID
    event: str
    title: str
    body: str | None
    project_id: uuid.UUID | None
    project_code: str | None = None
    node_id: uuid.UUID | None
    created_at: datetime
    read: bool


class Inbox(BaseModel):
    unread: int
    items: list[NotificationOut]


@me.get("/notifications", response_model=Inbox)
async def inbox(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    # Ménage au passage : rien à planifier sur le serveur.
    await db.execute(
        delete(Notification).where(Notification.created_at < datetime.now(UTC) - timedelta(days=KEEP_DAYS))
    )
    await db.commit()
    rows = (
        await db.execute(
            select(Notification, Project.code)
            .outerjoin(Project, Project.id == Notification.project_id)
            .where(Notification.user_id == user.id)
            .order_by(Notification.created_at.desc())
            .limit(MAX_LIST)
        )
    ).all()
    unread = (
        await db.execute(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        )
    ).scalar_one()
    return Inbox(
        unread=unread,
        items=[
            NotificationOut(
                id=n.id,
                event=n.event,
                title=n.title,
                body=n.body,
                project_id=n.project_id,
                project_code=code,
                node_id=n.node_id,
                created_at=n.created_at,
                read=n.read_at is not None,
            )
            for n, code in rows
        ],
    )


class ReadIn(BaseModel):
    # Vide : tout marquer comme lu
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)


@me.post("/notifications/read", status_code=204)
async def mark_read(body: ReadIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if body.ids:
        q = q.where(Notification.id.in_(body.ids))
    await db.execute(q.values(read_at=datetime.now(UTC)))
    await db.commit()


@me.delete("/notifications", status_code=204)
async def clear(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(Notification).where(Notification.user_id == user.id))
    await db.commit()


# --- Réglages personnels ---------------------------------------------------------------------


class Events(BaseModel):
    assigned: bool = True
    dependency_done: bool = True
    blocked: bool = True
    acceptance: bool = True
    change: bool = True
    mention: bool = True
    comment: bool = True
    security: bool = True


class Channels(BaseModel):
    """Canaux ouverts par l'administrateur : la personne ne voit que ceux-là."""

    email: bool
    teams: bool
    webhook: bool
    allow_private: bool


class MySettings(BaseModel):
    email: bool = True
    teams_url: str | None = Field(default=None, max_length=1000)
    webhook_url: str | None = Field(default=None, max_length=1000)
    events: Events = Events()


class MySettingsOut(MySettings):
    address: str | None
    available: Channels


def _channels(cfg: notify.Config) -> Channels:
    return Channels(
        email=cfg.email and bool(cfg.smtp.host and cfg.smtp.sender),
        teams=cfg.teams,
        webhook=cfg.webhook,
        allow_private=cfg.allow_private,
    )


async def _mine(db: AsyncSession, user: User) -> MySettingsOut:
    pref = await db.get(NotifyPref, user.id)
    cfg = await notify.load_config(db)
    base = (
        MySettings(
            email=pref.email,
            teams_url=pref.teams_url,
            webhook_url=pref.webhook_url,
            events=Events.model_validate(pref.events or {}),
        )
        if pref
        else MySettings()
    )
    return MySettingsOut(**base.model_dump(), address=user.email, available=_channels(cfg))


@me.get("/notification-settings", response_model=MySettingsOut)
async def my_settings(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await _mine(db, user)


def _check(url: str | None, cfg: notify.Config, https_only: bool) -> str | None:
    url = (url or "").strip() or None
    if url is None:
        return None
    try:
        # Pas de résolution DNS ici : le serveur peut être hors ligne au moment du réglage.
        # L'adresse est revérifiée, résolution comprise, à chaque envoi.
        notify.check_url(url, allow_private=cfg.allow_private, https_only=https_only, resolve=False)
    except notify.UnsafeTarget as e:
        raise HTTPException(422, f"Adresse refusée : {e}") from e
    return url


@me.put("/notification-settings", response_model=MySettingsOut)
async def save_my_settings(body: MySettings, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    cfg = await notify.load_config(db)
    teams = _check(body.teams_url, cfg, https_only=True)
    webhook = _check(body.webhook_url, cfg, https_only=False)
    pref = await db.get(NotifyPref, user.id)
    if pref is None:
        pref = NotifyPref(user_id=user.id)
        db.add(pref)
    pref.email, pref.teams_url, pref.webhook_url = body.email, teams, webhook
    pref.events = body.events.model_dump()
    await db.commit()
    return await _mine(db, user)


class TestResult(BaseModel):
    channel: str
    ok: bool
    error: str | None = None


def _test_message(lang: str, name: str) -> notify.Message:
    if lang == "en":
        return notify.Message(event="test", title="Test notification", body=f"Hello {name}, notifications work.")
    return notify.Message(
        event="test", title="Notification de test", body=f"Bonjour {name}, les notifications marchent."
    )


@me.post("/notification-settings/test", response_model=list[TestResult])
async def test_mine(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Envoie un message d'essai sur chaque canal réglé et renvoie le résultat de chacun."""
    cfg = await notify.load_config(db)
    mine = await _mine(db, user)
    message = _test_message(user.lang or "fr", user.display_name)
    message.lang = user.lang or "fr"
    message.link = notify.link(cfg)
    db.add(
        Notification(
            user_id=user.id, event="test", title=message.title, body=message.body, created_at=datetime.now(UTC)
        )
    )
    await db.commit()
    out = [TestResult(channel="app", ok=True)]
    deliveries: list[notify.Delivery] = []
    if mine.available.email and mine.email and user.email:
        deliveries.append(notify.Delivery("email", user.email, message, user.display_name))
    if mine.available.teams and mine.teams_url:
        deliveries.append(notify.Delivery("teams", mine.teams_url, message))
    if mine.available.webhook and mine.webhook_url:
        deliveries.append(notify.Delivery("webhook", mine.webhook_url, message))
    for d, err in await notify.deliver(cfg, deliveries):
        out.append(TestResult(channel=d.channel, ok=err is None, error=err))
    return out


# --- Administration --------------------------------------------------------------------------


class SmtpOut(BaseModel):
    host: str
    port: int
    security: str
    username: str
    sender: str
    has_password: bool


class ConfigOut(BaseModel):
    email: bool
    teams: bool
    webhook: bool
    allow_private: bool
    public_url: str
    report_external: bool
    smtp: SmtpOut


class SmtpIn(BaseModel):
    host: str = Field(default="", max_length=255)
    port: int = Field(default=587, ge=1, le=65535)
    security: str = Field(default="starttls", pattern="^(starttls|ssl|none)$")
    username: str = Field(default="", max_length=255)
    # Absent : on garde le mot de passe enregistré. Chaîne vide : on l'efface.
    password: str | None = Field(default=None, max_length=255)
    sender: str = Field(default="", max_length=254)


class ConfigIn(BaseModel):
    email: bool = False
    teams: bool = False
    webhook: bool = False
    allow_private: bool = False
    public_url: str = Field(default="", max_length=300, pattern=r"^(https?://[^\s]+)?$")
    report_external: bool = False
    smtp: SmtpIn = SmtpIn()


def _out(cfg: notify.Config) -> ConfigOut:
    s = cfg.smtp
    return ConfigOut(
        email=cfg.email,
        teams=cfg.teams,
        webhook=cfg.webhook,
        allow_private=cfg.allow_private,
        public_url=cfg.public_url,
        report_external=cfg.report_external,
        smtp=SmtpOut(
            host=s.host,
            port=s.port,
            security=s.security,
            username=s.username,
            sender=s.sender,
            has_password=bool(s.password),
        ),
    )


@admin.get("", response_model=ConfigOut)
async def get_config(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return _out(await notify.load_config(db))


@admin.put("", response_model=ConfigOut)
async def put_config(
    body: ConfigIn, request: Request, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    current = await notify.load_config(db)
    smtp = body.smtp.model_dump()
    if smtp["password"] is None:
        smtp["password"] = current.smtp.password
    if body.email and not (body.smtp.host and body.smtp.sender):
        raise HTTPException(422, "Pour activer le mail, indiquez le serveur et l'adresse d'expédition")
    cfg = notify.Config(**{**body.model_dump(exclude={"smtp"}), "smtp": notify.Smtp(**smtp)})
    await notify.save_config(db, cfg)
    after = _out(cfg).model_dump()
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="update", object_type="notifications", after=after
    )
    await db.commit()
    return _out(cfg)


class MailTest(BaseModel):
    to: Email


@admin.post("/test", response_model=TestResult)
async def test_mail(body: MailTest, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Envoie un mail d'essai avec la configuration enregistrée, même si le canal n'est pas encore activé."""
    cfg = await notify.load_config(db)
    message = _test_message(user.lang or "fr", user.display_name)
    message.lang = user.lang or "fr"
    message.link = notify.link(cfg)
    [(_, err)] = await notify.deliver(cfg, [notify.Delivery("email", str(body.to), message)])
    return TestResult(channel="email", ok=err is None, error=err)
