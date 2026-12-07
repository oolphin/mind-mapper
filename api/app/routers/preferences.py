"""Préférences personnelles de l'utilisateur connecté : mode clair, sombre ou système, langue,
et façon de déplacer les tâches sur la carte."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..deps import current_user_any
from ..models import User
from ..schemas import MeOut, Preferences

router = APIRouter(prefix="/me", tags=["auth"])


@router.put("/preferences", response_model=MeOut)
async def save_preferences(
    body: Preferences, user: User = Depends(current_user_any), db: AsyncSession = Depends(get_db)
):
    """Mode, langue et déplacement suivent l'utilisateur d'un poste à l'autre.

    Vide : valeur par défaut de l'installation."""
    for field in body.model_fields_set:
        setattr(user, field, getattr(body, field))
    await db.commit()
    return MeOut.model_validate(user)
