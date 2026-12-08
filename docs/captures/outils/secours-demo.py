"""Passe une fois l'accès de secours sur le compte admin@demo.fr du jeu de démonstration.

La capture du journal de sécurité montre ainsi la ligne « Accès de secours depuis le serveur ».
Le mot de passe reste celui de la démo et la configuration du TOTP n'est pas exigée ensuite :
le script de capture se connecte normalement. À lancer depuis api/, avec MM_DATABASE_URL pointant sur la démo.

Copyright Guy SOW / LAB-INF0. Licence AGPL-3.0.
"""

import asyncio
import os
import sys

from sqlalchemy import select

from app import breakglass
from app.db import SessionLocal
from app.models import User

PASS = "Demo-Vitrine-2027!"  # noqa: S105  (mot de passe public du jeu de démo)


async def main() -> None:
    os.environ.setdefault("MM_OPERATOR", "exploitation")
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == "admin@demo.fr"))).scalar_one_or_none()
        if user is None:
            sys.exit("admin@demo.fr absent : lancez d'abord scripts.seed_vitrine")
        choices = breakglass.Choices(user=user, generate=False, password=PASS, force_change=False)
        enroll = user.must_enroll_mfa
        await breakglass.apply(db, user, choices)
        # Le compte de démo n'a pas de TOTP : en vrai, il devrait le configurer à la connexion.
        # On garde l'état d'avant pour que le script de capture arrive directement sur l'appli.
        user.must_enroll_mfa = enroll
        await db.commit()
    print("Accès de secours inscrit au journal pour admin@demo.fr")


asyncio.run(main())
