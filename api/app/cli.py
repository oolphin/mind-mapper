"""Outils d'administration.

python -m app.cli create-admin admin@exemple.fr "Nom affiché"
    Demande un mot de passe définitif au clavier.

python -m app.cli bootstrap-admin admin@exemple.fr "Nom affiché"
    Utilisé par l'installation automatique : crée le premier administrateur avec un mot de
    passe provisoire affiché une seule fois, à changer à la première connexion. Ne fait rien
    si un administrateur existe déjà.
"""

import asyncio
import getpass
import sys

from sqlalchemy import select

from .db import SessionLocal
from .models import User
from .schemas import _email
from .security import hash_password, password_problems, temporary_password


async def create_admin(email: str, name: str) -> None:
    password = getpass.getpass("Mot de passe : ")
    problems = password_problems(password, email)
    if problems:
        sys.exit("Mot de passe refusé : " + ", ".join(problems) + ".")
    if password != getpass.getpass("Confirmation : "):
        sys.exit("Les deux saisies ne correspondent pas.")
    async with SessionLocal() as db:
        db.add(User(email=email.lower(), display_name=name, password_hash=hash_password(password), is_admin=True))
        await db.commit()
    print(f"Administrateur {email} créé.")


async def bootstrap_admin(email: str, name: str) -> None:
    try:
        email = _email(email)
    except ValueError:
        sys.exit(f"Adresse d'administrateur invalide : {email}")
    async with SessionLocal() as db:
        if (await db.execute(select(User.id).where(User.is_admin.is_(True)))).first():
            print("Un administrateur existe déjà, rien à faire.")
            return
        temp = temporary_password()
        db.add(
            User(
                email=email.lower(),
                display_name=name,
                password_hash=hash_password(temp),
                is_admin=True,
                must_change_password=True,
            )
        )
        await db.commit()
    print(f"ADMIN_EMAIL={email.lower()}")
    print(f"ADMIN_TEMP_PASSWORD={temp}")


if __name__ == "__main__":
    commands = {"create-admin": create_admin, "bootstrap-admin": bootstrap_admin}
    if len(sys.argv) != 4 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    asyncio.run(commands[sys.argv[1]](sys.argv[2], sys.argv[3]))
