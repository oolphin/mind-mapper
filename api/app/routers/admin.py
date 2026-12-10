"""Gestion des comptes, réservée aux administrateurs."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, availability, bruteforce, custom, teams
from ..db import get_db
from ..deps import client_ip, current_user, require_admin, sudo
from ..models import (
    Assignment,
    NodeAssignee,
    Notification,
    NotifyPref,
    ProjectMember,
    ProjectRole,
    TeamMember,
    User,
    UserSession,
)
from ..schemas import DirectoryEntry, GrantAccess, UserCreate, UserOut, UserPatch, UserWithPassword
from ..security import hash_password, temporary_password

router = APIRouter(prefix="/admin/users", tags=["admin"], dependencies=[Depends(sudo)])
directory = APIRouter(prefix="/users", tags=["users"])


async def _get(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    return user


async def _active_admins(db: AsyncSession) -> int:
    q = (
        select(func.count())
        .select_from(User)
        .where(User.is_admin.is_(True), User.is_active.is_(True), User.deleted_at.is_(None))
    )
    return (await db.execute(q)).scalar_one()


@router.get("", response_model=list[UserOut])
async def list_users(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    q = select(User).where(User.deleted_at.is_(None)).order_by(User.display_name)
    return (await db.execute(q)).scalars().all()


@router.post("", response_model=UserWithPassword, status_code=201)
async def create_user(
    body: UserCreate, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    email = body.email.lower()
    if (await db.execute(select(User.id).where(User.email == email))).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Un compte existe déjà avec cette adresse")
    # Compte du domaine (RADIUS) ou SSO : pas de mot de passe dans l'application
    radius = body.auth_source in ("radius", "sso")
    temp = "" if radius else temporary_password()
    user = User(
        email=email,
        display_name=body.display_name,
        is_admin=body.is_admin,
        auth_source=body.auth_source,
        password_hash=None if radius else hash_password(temp),
        must_change_password=not radius,
    )
    db.add(user)
    await db.flush()
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="user_create",
        object_type="user",
        object_id=user.id,
        after={"email": email, "is_admin": body.is_admin, "source": body.auth_source},
    )
    await db.commit()
    return UserWithPassword(user=UserOut.model_validate(user), temporary_password=temp)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID,
    body: UserPatch,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await _get(db, user_id)
    changes = body.model_dump(exclude_unset=True)
    removing_admin = changes.get("is_admin") is False or changes.get("is_active") is False
    if user.id == admin.id and removing_admin:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Vous ne pouvez pas retirer vos propres droits ni désactiver votre compte"
        )
    if removing_admin and user.is_admin and await _active_admins(db) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "Il doit rester au moins un administrateur actif")

    before = {k: getattr(user, k) for k in changes}
    for k, v in changes.items():
        setattr(user, k, v)
    if changes.get("is_active") is False:
        await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="user_update",
        object_type="user",
        object_id=user.id,
        before=before,
        after=changes,
    )
    await db.commit()
    return user


@router.post("/{user_id}/reset-password", response_model=UserWithPassword)
async def reset_password(
    user_id: uuid.UUID, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    user = await _get(db, user_id)
    if not user.has_login:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cet intervenant n'a pas d'accès : utilisez « Ouvrir un accès »")
    if user.auth_source == "radius":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Le mot de passe d'un compte du domaine se change dans l'annuaire, pas ici"
        )
    if user.auth_source == "sso":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Un compte SSO n'a pas de mot de passe ici : il se connecte par son fournisseur"
        )
    temp = temporary_password()
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None
    user.mfa_last_step = None
    if user.email:
        await bruteforce.unlock(db, bruteforce.normalize(user.email))
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    await audit.record(
        db, user_id=admin.id, ip=client_ip(request), action="password_reset", object_type="user", object_id=user.id
    )
    await db.commit()
    return UserWithPassword(user=UserOut.model_validate(user), temporary_password=temp)


@router.post("/{user_id}/unlock", response_model=UserOut)
async def unlock(
    user_id: uuid.UUID, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    user = await _get(db, user_id)
    user.failed_logins = 0
    user.locked_until = None
    if user.email:
        await bruteforce.unlock(db, bruteforce.normalize(user.email))
    await audit.record(
        db, user_id=admin.id, ip=client_ip(request), action="user_unlock", object_type="user", object_id=user.id
    )
    await db.commit()
    return user


@router.post("/{user_id}/reset-mfa", response_model=UserOut)
async def reset_mfa(
    user_id: uuid.UUID, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Téléphone perdu : retire la double authentification et ferme les sessions du compte."""
    user = await _get(db, user_id)
    if user.id == admin.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Désactivez votre propre TOTP depuis « Mon compte »")
    user.mfa_secret = user.mfa_pending = None
    user.mfa_last_step = None
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    await audit.record(
        db, user_id=admin.id, ip=client_ip(request), action="mfa_reset", object_type="user", object_id=user.id
    )
    await db.commit()
    return user


@router.post("/{user_id}/grant-access", response_model=UserWithPassword)
async def grant_access(
    user_id: uuid.UUID,
    body: GrantAccess,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Transforme un intervenant créé depuis la carte en compte de connexion."""
    user = await _get(db, user_id)
    if user.has_login:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce compte a déjà un accès")
    email = (body.email or user.email or "").lower()
    if not email:
        raise HTTPException(422, {"problems": ["une adresse est nécessaire pour se connecter"]})
    taken = await db.execute(select(User.id).where(User.email == email, User.id != user.id))
    if taken.first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Un compte existe déjà avec cette adresse")
    temp = temporary_password()
    user.email = email
    user.has_login = True
    user.is_active = True
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="user_grant_access",
        object_type="user",
        object_id=user.id,
        after={"email": email},
    )
    await db.commit()
    return UserWithPassword(user=UserOut.model_validate(user), temporary_password=temp)


@router.delete("/{user_id}", status_code=204)
async def delete_user(
    user_id: uuid.UUID, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Supprime un compte ou un intervenant.

    La ligne reste en base, anonymisée, parce que le journal d'audit (en ajout seul) y fait
    référence. Pour tout le reste, le compte disparaît : plus de connexion possible, retiré des
    interventions et des équipes, ses tâches redeviennent non affectées, et son adresse est
    libérée pour un nouveau compte.
    """
    user = await _get(db, user_id)
    if user.id == admin.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Vous ne pouvez pas supprimer votre propre compte")
    if user.is_admin and user.is_active and await _active_admins(db) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "Il doit rester au moins un administrateur actif")
    before = {"email": user.email, "display_name": user.display_name, "is_admin": user.is_admin}
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    await db.execute(delete(ProjectMember).where(ProjectMember.user_id == user.id))
    await db.execute(delete(TeamMember).where(TeamMember.user_id == user.id))
    await db.execute(delete(Assignment).where(Assignment.user_id == user.id))
    await db.execute(delete(NodeAssignee).where(NodeAssignee.user_id == user.id))
    # Réglages et notifications : le compte n'en recevra plus, et ses adresses de webhook disparaissent.
    await db.execute(delete(NotifyPref).where(NotifyPref.user_id == user.id))
    await db.execute(delete(Notification).where(Notification.user_id == user.id))
    user.email = None
    user.display_name = "Compte supprimé"
    user.password_hash = None
    user.mfa_secret = None
    user.has_login = False
    user.is_admin = False
    user.is_active = False
    user.deleted_at = datetime.now(UTC)
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="user_delete",
        object_type="user",
        object_id=user.id,
        before=before,
    )
    await db.commit()


@directory.get("", response_model=list[DirectoryEntry])
async def list_directory(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Annuaire minimal (nom, adresse) : membres des interventions et personnes affectables.

    Avec la politique « shared » (écran Sécurité), une personne qui n'est ni administrateur ni
    chef de projet ne voit que celles avec qui elle partage une intervention ou une équipe."""
    q = select(User).where(User.is_active.is_(True), User.deleted_at.is_(None)).order_by(User.display_name)
    policy = await custom.load(db, "account_security")
    if policy.directory_scope == "shared" and not user.is_admin:
        roles = await teams.project_roles(db, user.id)
        if ProjectRole.chef_projet not in roles.values():
            q = q.where(User.id.in_(await availability.visible_people(db, user)))
    return (await db.execute(q)).scalars().all()
