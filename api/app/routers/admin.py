"""Gestion des comptes, réservée aux administrateurs."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..db import get_db
from ..deps import client_ip, current_user, require_admin
from ..models import User, UserSession
from ..schemas import DirectoryEntry, UserCreate, UserOut, UserPatch, UserWithPassword
from ..security import hash_password, temporary_password

router = APIRouter(prefix="/admin/users", tags=["admin"])
directory = APIRouter(prefix="/users", tags=["users"])


async def _get(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    return user


async def _active_admins(db: AsyncSession) -> int:
    q = select(func.count()).select_from(User).where(User.is_admin.is_(True), User.is_active.is_(True))
    return (await db.execute(q)).scalar_one()


@router.get("", response_model=list[UserOut])
async def list_users(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return (await db.execute(select(User).order_by(User.display_name))).scalars().all()


@router.post("", response_model=UserWithPassword, status_code=201)
async def create_user(
    body: UserCreate, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    email = body.email.lower()
    if (await db.execute(select(User.id).where(User.email == email))).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Un compte existe déjà avec cette adresse")
    temp = temporary_password()
    user = User(
        email=email,
        display_name=body.display_name,
        is_admin=body.is_admin,
        password_hash=hash_password(temp),
        must_change_password=True,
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
        after={"email": email, "is_admin": body.is_admin},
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
    temp = temporary_password()
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None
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
    await audit.record(
        db, user_id=admin.id, ip=client_ip(request), action="user_unlock", object_type="user", object_id=user.id
    )
    await db.commit()
    return user


@directory.get("", response_model=list[DirectoryEntry])
async def list_directory(_: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Annuaire minimal (nom, adresse) pour ajouter des membres à une intervention."""
    q = select(User).where(User.is_active.is_(True)).order_by(User.display_name)
    return (await db.execute(q)).scalars().all()
