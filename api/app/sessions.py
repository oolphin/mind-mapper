"""Protection des sessions contre le vol de cookie.

Le cookie de session est déjà HttpOnly, Secure, SameSite=Strict et préfixé __Host- : un script
de la page ne peut pas le lire et un autre site ne peut pas s'en servir. Reste le cas d'un
cookie copié sur le poste (logiciel malveillant, profil de navigateur emporté). Trois parades,
réglées par l'administrateur dans l'écran Sécurité (rubrique « account_security ») :

- liaison au navigateur et/ou à l'adresse IP de la connexion : un cookie rejoué ailleurs est
  refusé, la session est fermée et l'événement part au journal de sécurité ;
- renouvellement du jeton toutes les N minutes : la copie cesse de servir peu après, alors que
  le vrai navigateur reçoit le nouveau jeton sans s'en rendre compte ;
- mode administrateur renforcé (deps.sudo) : les réglages sensibles demandent une
  authentification récente sur la session elle-même.
"""

import ipaddress
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Request, Response
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from . import audit, custom
from .models import UserSession
from .security import new_token

# Ancien jeton encore accepté après un renouvellement : requêtes parties juste avant, onglets
# ouverts en parallèle. Assez court pour qu'une copie volée ne serve presque à rien.
GRACE = timedelta(seconds=90)
# Durée du mode administrateur renforcé après une authentification
SUDO = timedelta(minutes=10)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _network(ip: str | None) -> str | None:
    if not ip:
        return None
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    prefix = 24 if addr.version == 4 else 64
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False))


def binding_problem(policy: custom.AccountSecurity, sess: UserSession, ip: str | None, agent: str) -> str | None:
    """Raison du refus si la session n'est pas utilisée depuis l'appareil de sa connexion."""
    if policy.session_bind_agent and sess.user_agent and agent[:300] != sess.user_agent:
        return "agent"
    if policy.session_bind_ip == "exact" and sess.ip and ip != sess.ip:
        return "ip"
    if policy.session_bind_ip == "network" and sess.ip and _network(ip) != _network(sess.ip):
        return "ip"
    return None


async def reject(db: AsyncSession, sess: UserSession, ip: str | None, why: str) -> None:
    await db.execute(delete(UserSession).where(UserSession.token_hash == sess.token_hash))
    await audit.record(
        db,
        user_id=sess.user_id,
        ip=ip,
        action="session_hijack",
        object_type="user",
        object_id=sess.user_id,
        after={"reason": why, "login_ip": sess.ip},
    )
    await db.commit()


def due_for_rotation(policy: custom.AccountSecurity, sess: UserSession, now: datetime) -> bool:
    if policy.session_rotate_minutes <= 0:
        return False
    return now - _aware(sess.created_at) >= timedelta(minutes=policy.session_rotate_minutes)


async def rotate(db: AsyncSession, sess: UserSession, request: Request, now: datetime) -> UserSession:
    """Nouveau jeton pour la même session (même jeton CSRF, mêmes dates d'authentification).
    L'ancien reste valable GRACE secondes, puis disparaît. Le cookie est posé par le middleware
    (main.security_headers) sur la réponse, quelle qu'elle soit, même une erreur de la route."""
    token, digest = new_token()
    fresh = UserSession(
        token_hash=digest,
        user_id=sess.user_id,
        csrf_token=sess.csrf_token,
        created_at=now,
        expires_at=sess.expires_at,
        ip=sess.ip,
        user_agent=sess.user_agent,
        last_seen_at=now,
        auth_at=sess.auth_at,
        auth_method=sess.auth_method,
    )
    db.add(fresh)
    sess.replaced_at = now
    sess.expires_at = min(_aware(sess.expires_at), now + GRACE)
    await db.commit()
    request.state.mm_new_session = (token, max(int((_aware(fresh.expires_at) - now).total_seconds()), 0))
    await db.refresh(fresh, ["user"])
    return fresh


def set_cookie(response: Response, token: str, max_age: int) -> None:
    from .config import get_settings
    from .deps import session_cookie_name

    response.set_cookie(
        session_cookie_name(),
        token,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="strict",
        max_age=max_age,
        path="/",
    )


def recently_authenticated(sess: UserSession, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    return sess.auth_at is not None and now - _aware(sess.auth_at) < SUDO


def new_csrf() -> str:
    return secrets.token_urlsafe(32)
