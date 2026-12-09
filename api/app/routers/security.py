"""Écran « Sécurité » de l'onglet Serveur : politique en vigueur, blocages et événements."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, bruteforce, custom, secretbox
from ..config import get_settings
from ..db import get_db
from ..deps import client_ip, require_admin
from ..models import AuditLog, User
from .auth import reauthenticate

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
    "login_new_ip",
    "sessions_closed",
    "security_policy",
    "account_locked",
    "lockout_policy",
    "logs_settings",
    "logs_export",
    "syslog_test",
)


class Blocked(BaseModel):
    value: str
    seconds: int
    # Verrouillé jusqu'à l'intervention d'un administrateur
    permanent: bool = False
    failures: int = 0
    last_ip: str | None = None
    since: datetime | None = None
    # Compte qui porte cet identifiant (vide si l'identifiant ne correspond à aucun compte)
    account: str | None = None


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
    accounts: custom.AccountSecurity
    lockout: custom.Lockout
    blocked_emails: list[Blocked]
    blocked_ips: list[Blocked]
    events: list[Event]
    admins_without_mfa: list[str]
    # Secrets TOTP chiffrés en base : False si MM_SECRET_KEY manque en production
    totp_encrypted: bool
    totp_plain_count: int


class AccountPolicyIn(BaseModel):
    """Nouvelle politique des comptes, avec le mot de passe (et le code TOTP) de l'administrateur."""

    accounts: custom.AccountSecurity
    password: str = Field(min_length=1, max_length=256)
    otp: str | None = Field(default=None, max_length=12)


class LockoutIn(BaseModel):
    """Nouveau réglage du verrouillage, avec le mot de passe (et le code TOTP) de l'administrateur."""

    lockout: custom.Lockout
    password: str = Field(min_length=1, max_length=256)
    otp: str | None = Field(default=None, max_length=12)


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
    plain = (
        await db.execute(select(func.count()).where(User.mfa_secret.is_not(None), User.mfa_secret.not_like("v1:%")))
    ).scalar_one()
    lockout = await custom.load(db, "lockout")
    names = dict(
        (
            await db.execute(
                select(User.email, User.display_name).where(User.email.in_([b["value"] for b in blocked["emails"]]))
            )
        ).all()
    )
    for b in blocked["emails"]:
        b["account"] = names.get(b["value"])
    # Valeurs en vigueur : celles de l'écran Sécurité, qui priment sur api.env
    effective = {k: getattr(cfg, k) for k in Policy.model_fields} | {
        "login_max_failures": lockout.max_failures,
        "login_lock_minutes": lockout.lock_minutes,
        "login_lock_max_minutes": lockout.max_minutes,
        "login_ip_max_failures": lockout.ip_max_failures,
        "login_ip_window_minutes": lockout.ip_window_minutes,
        "login_ip_lock_minutes": lockout.ip_lock_minutes,
    }
    return SecurityOut(
        policy=Policy(**effective),
        lockout=lockout,
        accounts=await custom.load(db, "account_security"),
        totp_encrypted=secretbox.available(),
        totp_plain_count=plain,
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
        await bruteforce.unlock(db, email)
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


@router.put("/accounts", response_model=custom.AccountSecurity)
async def save_account_policy(
    body: AccountPolicyIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Politique des comptes. Ressaisie du mot de passe : assouplir la sécurité ne doit pas être
    à la portée de quelqu'un qui a seulement trouvé une session ouverte."""
    await reauthenticate(db, request, admin, body.password, body.otp)
    before = await custom.load(db, "account_security")
    value = body.accounts
    await custom.save(db, "account_security", value)
    # Double authentification imposée : les comptes concernés la configurent dès leur prochaine
    # requête, sans attendre de se reconnecter.
    target = None
    if value.mfa_everyone:
        target = select(User.id).where(User.mfa_secret.is_(None), User.has_login.is_(True))
    elif value.mfa_admins:
        target = select(User.id).where(User.mfa_secret.is_(None), User.is_admin.is_(True))
    if target is not None:
        await db.execute(update(User).where(User.id.in_(target)).values(must_enroll_mfa=True))
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="security_policy",
        object_type="server",
        before=before.model_dump(),
        after=value.model_dump(),
    )
    await db.commit()
    return value


@router.put("/lockout", response_model=custom.Lockout)
async def save_lockout(
    body: LockoutIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Seuils de verrouillage. Ressaisie du mot de passe, comme pour la politique des comptes :
    relâcher ces seuils ouvre la porte à la force brute."""
    await reauthenticate(db, request, admin, body.password, body.otp)
    before = await custom.load(db, "lockout")
    await custom.save(db, "lockout", body.lockout)
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="lockout_policy",
        object_type="server",
        before=before.model_dump(),
        after=body.lockout.model_dump(),
    )
    await db.commit()
    return body.lockout
