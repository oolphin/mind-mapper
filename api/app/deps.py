import hmac
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import custom, sessions, teams
from .config import get_settings
from .db import get_db
from .models import Project, ProjectRole, User, UserSession
from .security import Action, is_allowed, token_digest

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def session_cookie_name() -> str:
    """En HTTPS, préfixe __Host- : le navigateur refuse alors un cookie posé par un sous-domaine,
    sans l'attribut Secure ou pour un autre chemin que /."""
    cfg = get_settings()
    return f"__Host-{cfg.session_cookie}" if cfg.cookie_secure else cfg.session_cookie


async def current_session(request: Request, db: AsyncSession = Depends(get_db)) -> UserSession:
    cfg = get_settings()
    token = request.cookies.get(session_cookie_name())
    if not token or len(token) > 128:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise")
    sess = await db.get(UserSession, token_digest(token))
    now = datetime.now(UTC)
    if sess is None or _aware(sess.expires_at) < now or not sess.user.is_active or not sess.user.has_login:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expirée")
    seen = _aware(sess.last_seen_at or sess.created_at)
    if now - seen > timedelta(minutes=cfg.session_idle_minutes):
        await db.execute(delete(UserSession).where(UserSession.token_hash == sess.token_hash))
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expirée après inactivité")
    policy = await custom.load(db, "account_security")
    mismatch = sessions.binding_problem(policy, sess, client_ip(request), request.headers.get("user-agent") or "")
    if mismatch:
        # Cookie rejoué depuis une autre adresse ou un autre navigateur : la session est fermée
        # (le vrai titulaire se reconnecte), l'événement part au journal de sécurité.
        await sessions.reject(db, sess, client_ip(request), mismatch)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session refusée depuis cet appareil")
    if request.method in UNSAFE:
        sent = request.headers.get("X-CSRF-Token", "")
        if not hmac.compare_digest(sent.encode(), sess.csrf_token.encode()):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Jeton CSRF invalide")
    if sess.replaced_at is None and sessions.due_for_rotation(policy, sess, now):
        sess = await sessions.rotate(db, sess, request, now)
    # Activité notée au plus une fois par minute, pour ne pas écrire à chaque appel.
    elif now - seen > timedelta(minutes=1):
        sess.last_seen_at = now
        await db.commit()
    return sess


async def current_user_any(sess: UserSession = Depends(current_session)) -> User:
    """Utilisateur connecté, même s'il doit encore changer son mot de passe."""
    return sess.user


async def current_user_enrolling(user: User = Depends(current_user_any)) -> User:
    """Mot de passe définitif choisi, double authentification éventuellement encore à configurer.
    Ne sert qu'aux routes de configuration du TOTP."""
    if user.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "password_change_required")
    return user


async def current_user(user: User = Depends(current_user_enrolling)) -> User:
    if user.mfa_required:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "mfa_enrollment_required")
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
    return user


async def sudo(
    request: Request, sess: UserSession = Depends(current_session), _: User = Depends(require_admin)
) -> None:
    """Mode administrateur renforcé : une modification sensible (comptes, SSO, RADIUS, réglages,
    certificats…) demande une authentification de moins de dix minutes sur CETTE session.
    Sinon 403 « reauth_required » : l'interface redemande le mot de passe (ou la clé d'accès)
    puis rejoue la requête. Une session volée ne suffit donc pas à changer ces réglages."""
    if request.method not in UNSAFE:
        return
    if not sessions.recently_authenticated(sess):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "reauth_required")


def admin_bypass(user: User) -> bool:
    return user.is_admin and get_settings().admin_sees_all_projects


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def project_role(db: AsyncSession, project_id: uuid.UUID, user: User) -> ProjectRole | None:
    """Rôle effectif : celui donné dans Membres ou par une équipe rattachée, le plus élevé."""
    return await teams.role_on(db, project_id, user.id)


def require(action: Action):
    """Dépendance FastAPI : vérifie le droit de l'utilisateur sur le projet de l'URL."""

    async def checker(
        project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
    ) -> User:
        deleted = (await db.execute(select(Project.deleted_at).where(Project.id == project_id))).first()
        if deleted is None or deleted[0] is not None:
            # Intervention inconnue ou à la corbeille : plus aucune route n'y touche.
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
        role = await project_role(db, project_id, user)
        bypass = admin_bypass(user)
        if role is None and not bypass:
            # 404 plutôt que 403 : on ne révèle pas l'existence d'un projet aux non-membres
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
        if not is_allowed(role, action, is_admin=bypass):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Action non autorisée pour ce rôle")
        return user

    return checker
