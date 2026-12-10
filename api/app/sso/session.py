"""Ouverture de la session après une connexion SSO réussie : mêmes règles que la connexion
par mot de passe (nombre de sessions par compte, durée, cookie __Host-, jeton CSRF, politique
de double authentification, alerte de connexion depuis une nouvelle adresse)."""

import secrets
from datetime import UTC, datetime

from fastapi import Request, Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, bruteforce, notify, secretbox
from ..config import get_settings
from ..deps import session_cookie_name
from ..models import User, UserSession
from ..routers.auth import _account_policy, _new_ip_alert, mfa_imposed
from ..security import expiry, new_token, seal_totp, totp_is_sealed


async def open_session(
    db: AsyncSession,
    user: User,
    request: Request,
    ip: str | None,
    provider: str,
    response: Response,
    method: str = "sso",
) -> notify.Outbox:
    """Ouvre la session et renvoie les avis à envoyer une fois la transaction validée."""
    cfg = get_settings()
    now = datetime.now(UTC)
    if user.email:
        await bruteforce.record(
            db,
            bruteforce.normalize(user.email),
            ip,
            "ok",
            agent=(request.headers.get("user-agent") or "")[:300],
            source=method,
        )
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    if user.mfa_secret and not totp_is_sealed(user.mfa_secret) and secretbox.available():
        user.mfa_secret = seal_totp(user.mfa_secret)
    policy = await _account_policy(db)
    if method == "passkey":
        # Clé d'accès avec vérification de l'utilisateur (code ou biométrie) : c'est déjà une
        # authentification forte, le TOTP n'est pas exigé en plus pour cette connexion.
        user.must_enroll_mfa = False
    elif mfa_imposed(policy, user) and not user.mfa_secret:
        user.must_enroll_mfa = True
    agent = (request.headers.get("user-agent") or "")[:300]
    outbox = notify.Outbox()
    if policy.alert_new_ip:
        await _new_ip_alert(db, outbox, user, ip, agent)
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
            user_agent=agent or None,
            auth_at=now,
            auth_method=method,
        )
    )
    await audit.record(
        db,
        user_id=user.id,
        ip=ip,
        action="login",
        object_type="user",
        object_id=user.id,
        after={"source": f"sso:{provider}" if method == "sso" else method},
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
    return outbox
