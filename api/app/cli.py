"""Outils d'administration.

python -m app.cli create-admin admin@exemple.fr "Nom affiché"
    Demande un mot de passe définitif au clavier.

python -m app.cli bootstrap-admin admin@exemple.fr "Nom affiché"
    Utilisé par l'installation automatique : crée le premier administrateur avec un mot de
    passe provisoire affiché une seule fois. À la première connexion, il choisit son mot de
    passe puis configure la double authentification (TOTP) avant d'accéder à l'application.
    Si les administrateurs existants n'ont encore jamais choisi leur mot de passe (une
    installation interrompue avant l'affichage, par exemple), un nouveau mot de passe
    provisoire est généré pour le premier d'entre eux. Sinon, rien n'est modifié.

python -m app.cli reset-admin admin@exemple.fr
    Dépannage : donne un nouveau mot de passe provisoire à un administrateur, débloque son
    compte et ferme ses sessions.
"""

import asyncio
import getpass
import sys

from sqlalchemy import delete, select

from .db import SessionLocal
from .models import User, UserSession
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


def _print_credentials(email: str, temp: str) -> None:
    print(f"ADMIN_EMAIL={email}")
    print(f"ADMIN_TEMP_PASSWORD={temp}")


async def _give_temporary_password(db, user: User) -> str:
    temp = temporary_password()
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    # Sans double authentification, elle sera demandée juste après le nouveau mot de passe.
    user.must_enroll_mfa = not user.mfa_secret
    user.failed_logins = 0
    user.locked_until = None
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    return temp


async def bootstrap_admin(email: str, name: str) -> None:
    try:
        email = _email(email)
    except ValueError:
        sys.exit(f"Adresse d'administrateur invalide : {email}")
    async with SessionLocal() as db:
        admins = (
            (await db.execute(select(User).where(User.is_admin.is_(True)).order_by(User.created_at))).scalars().all()
        )
        if not admins:
            temp = temporary_password()
            user = User(
                email=email.lower(),
                display_name=name,
                password_hash=hash_password(temp),
                is_admin=True,
                must_change_password=True,
                must_enroll_mfa=True,
            )
            db.add(user)
            await db.commit()
            _print_credentials(user.email, temp)
            return
        if any(a.password_changed_at is not None or not a.must_change_password for a in admins):
            print("Un administrateur a déjà choisi son mot de passe, rien à faire.")
            return
        # Aucun administrateur n'a jamais pu se connecter : le mot de passe provisoire
        # n'a sans doute jamais été vu. On en donne un nouveau.
        user = admins[0]
        temp = await _give_temporary_password(db, user)
        await db.commit()
        _print_credentials(user.email, temp)


async def reset_admin(email: str) -> None:
    async with SessionLocal() as db:
        user = (
            await db.execute(select(User).where(User.email == email.lower(), User.is_admin.is_(True)))
        ).scalar_one_or_none()
        if user is None:
            sys.exit(f"Aucun administrateur avec l'adresse {email}")
        user.is_active = True
        temp = await _give_temporary_password(db, user)
        await db.commit()
        _print_credentials(user.email, temp)


if __name__ == "__main__":
    commands = {
        "create-admin": (create_admin, 2),
        "bootstrap-admin": (bootstrap_admin, 2),
        "reset-admin": (reset_admin, 1),
    }
    if len(sys.argv) < 2 or sys.argv[1] not in commands or len(sys.argv) != commands[sys.argv[1]][1] + 2:
        sys.exit(__doc__)
    asyncio.run(commands[sys.argv[1]][0](*sys.argv[2:]))
