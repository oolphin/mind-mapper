"""Ouverture de la session après une connexion SSO réussie : mêmes règles que la connexion
par mot de passe (nombre de sessions par compte, durée, cookie __Host-, jeton CSRF)."""

import secrets
from datetime import UTC, datetime

from fastapi import Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, bruteforce
from ..config import get_settings
from ..deps import session_cookie_name
from ..models import User, UserSession
from ..security import expiry, new_token


async def open_session(db: AsyncSession, user: User, ip: str | None, provider: str, response: Response) -> None:
    cfg = get_settings()
    now = datetime.now(UTC)
    if user.email:
        await bruteforce.record(db, bruteforce.normalize(user.email), ip, "ok")
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    await db.execute(delete(UserSession).where(UserSession.expires_at < now))
    open_sessions = (
        (
            await db.execute(
                select(UserSession.token_hash)
                .where(UserSession.user_id == user.id)
                .order_by(UserSession.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    extra = open_sessions[max(cfg.max_sessions_per_user - 1, 0) :]
    if extra:
        await db.execute(delete(UserSession).where(UserSession.token_hash.in_(extra)))
    token, digest = new_token()
    db.add(
        UserSession(
            token_hash=digest,
            user_id=user.id,
            csrf_token=secrets.token_urlsafe(32),
            expires_at=expiry(cfg.session_ttl_hours),
            last_seen_at=now,
            ip=ip,
        )
    )
    await audit.record(
        db,
        user_id=user.id,
        ip=ip,
        action="login",
        object_type="user",
        object_id=user.id,
        after={"source": f"sso:{provider}"},
    )
    response.set_cookie(
        session_cookie_name(),
        token,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="strict",
        max_age=cfg.session_ttl_hours * 3600,
        path="/",
    )
