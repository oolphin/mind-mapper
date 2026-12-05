"""Outils d'administration : python -m app.cli create-admin admin@exemple.fr "Nom affiché"."""

import asyncio
import getpass
import sys

from .db import SessionLocal
from .models import User
from .security import hash_password


async def create_admin(email: str, name: str) -> None:
    password = getpass.getpass("Mot de passe (12 caractères minimum) : ")
    if password != getpass.getpass("Confirmation : "):
        sys.exit("Les deux saisies ne correspondent pas.")
    async with SessionLocal() as db:
        db.add(User(email=email.lower(), display_name=name, password_hash=hash_password(password), is_admin=True))
        await db.commit()
    print(f"Administrateur {email} créé. Pensez à activer le TOTP à la première connexion.")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "create-admin":
        sys.exit(__doc__)
    asyncio.run(create_admin(sys.argv[2], sys.argv[3]))
