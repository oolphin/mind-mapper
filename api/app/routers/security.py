"""Écran « Sécurité » de l'onglet Serveur : politique en vigueur, blocages et événements."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, bruteforce
from ..config import get_settings
from ..db import get_db
from ..deps import client_ip, require_admin
from ..models import AuditLog, User

router = APIRouter(prefix="/admin/security", tags=["admin"])

EVENTS = (
    "login",
    "login_failed",
    "login_locked",
    "ip_blocked",
    "reauth_failed",
    "unblock",
    "user_unlock",
    "password_change",
    "password_reset",
    "mfa_enable",
    "mfa_disable",
    "mfa_reset",
    "break_glass",
    "mfa_enable_failed",
    "tls_custom",
    "tls_internal",
    "tls_export",
    "tls_key_export_request",
    "tls_key_exported",
    "https_port",
    "radius_config",
    "radius_test",
    "radius_challenge",
    "radius_unreachable",
    "radius_role",
    "sso_config",
    "sso_test",
    "sso_refused",
    "sso_failed",
    "sso_link",
    "sso_role",
    "sso_teams",
    "portal_access",
    "portal_revoke",
    "portal_login_failed",
)


class Blocked(BaseModel):
    value: str
    seconds: int


class Event(BaseModel):
    at: datetime
    action: str
    ip: str | None
    who: str | None
    detail: dict | None


class Policy(BaseModel):
    login_max_failures: int
    login_lock_minutes: int
    login_lock_max_minutes: int
    login_ip_max_failures: int
    login_ip_window_minutes: int
    login_ip_lock_minutes: int
    api_rate_per_minute: int
    session_ttl_hours: int
    session_idle_minutes: int
    max_sessions_per_user: int


class SecurityOut(BaseModel):
    policy: Policy
    blocked_emails: list[Blocked]
    blocked_ips: list[Blocked]
    events: list[Event]
    admins_without_mfa: list[str]


class Unblock(BaseModel):
    kind: Literal["email", "ip"]
    value: str = Field(min_length=1, max_length=254)


@router.get("", response_model=SecurityOut)
async def overview(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    cfg = get_settings()
    blocked = await bruteforce.blocked_now(db)
    rows = (
        await db.execute(
            select(AuditLog, User.email)
            .outerjoin(User, User.id == AuditLog.user_id)
            .where(AuditLog.action.in_(EVENTS))
            .order_by(AuditLog.id.desc())
            .limit(200)
        )
    ).all()
    admins = (
        (
            await db.execute(
                select(User.email).where(
                    User.is_admin.is_(True),
                    User.is_active.is_(True),
                    User.has_login.is_(True),
                    User.mfa_secret.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    return SecurityOut(
        policy=Policy(**{k: getattr(cfg, k) for k in Policy.model_fields}),
        blocked_emails=blocked["emails"],
        blocked_ips=blocked["ips"],
        events=[Event(at=a.at, action=a.action, ip=a.ip, who=email, detail=a.after) for a, email in rows],
        admins_without_mfa=[a for a in admins if a],
    )


@router.post("/unblock", status_code=204)
async def unblock(
    body: Unblock, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    if body.kind == "email":
        email = bruteforce.normalize(body.value)
        await bruteforce.record(db, email, None, "reset")
        user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user:
            user.locked_until = None
    else:
        await bruteforce.record(db, "", body.value, "reset")
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="unblock",
        object_type="login",
        after={body.kind: body.value},
    )
    await db.commit()
