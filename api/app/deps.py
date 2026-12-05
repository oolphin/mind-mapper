import hmac
import uuid
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_db
from .models import ProjectMember, ProjectRole, User, UserSession
from .security import Action, is_allowed, token_digest

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def current_session(request: Request, db: AsyncSession = Depends(get_db)) -> UserSession:
    token = request.cookies.get(get_settings().session_cookie)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise")
    sess = await db.get(UserSession, token_digest(token))
    if sess is None or _aware(sess.expires_at) < datetime.now(UTC) or not sess.user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expirée")
    if request.method in UNSAFE:
        sent = request.headers.get("X-CSRF-Token", "")
        if not hmac.compare_digest(sent, sess.csrf_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Jeton CSRF invalide")
    return sess


async def current_user_any(sess: UserSession = Depends(current_session)) -> User:
    """Utilisateur connecté, même s'il doit encore changer son mot de passe."""
    return sess.user


async def current_user(user: User = Depends(current_user_any)) -> User:
    if user.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "password_change_required")
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
    return user


def admin_bypass(user: User) -> bool:
    return user.is_admin and get_settings().admin_sees_all_projects


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def project_role(db: AsyncSession, project_id: uuid.UUID, user: User) -> ProjectRole | None:
    res = await db.execute(
        select(ProjectMember.role).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user.id)
    )
    return res.scalar_one_or_none()


def require(action: Action):
    """Dépendance FastAPI : vérifie le droit de l'utilisateur sur le projet de l'URL."""

    async def checker(
        project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
    ) -> User:
        role = await project_role(db, project_id, user)
        bypass = admin_bypass(user)
        if role is None and not bypass:
            # 404 plutôt que 403 : on ne révèle pas l'existence d'un projet aux non-membres
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
        if not is_allowed(role, action, is_admin=bypass):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Action non autorisée pour ce rôle")
        return user

    return checker
