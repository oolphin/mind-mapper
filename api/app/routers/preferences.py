"""Préférences personnelles de l'utilisateur connecté (mode clair, sombre ou système)."""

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
    """Le mode d'affichage suit l'utilisateur d'un poste à l'autre. Vide : celui choisi par l'administrateur."""
    user.theme_mode = body.theme_mode
    await db.commit()
    return MeOut.model_validate(user)
