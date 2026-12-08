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

python -m app.cli reset-admin admin@exemple.fr [--reset-mfa]
    Dépannage sans question (utilisé par install.sh --reset-admin) : nouveau mot de passe
    provisoire, compte débloqué, sessions fermées ; --reset-mfa retire aussi le TOTP.

python -m app.cli secours
    Accès de secours interactif, lancé en root par la commande mind-mapper-secours : choix du
    compte, mot de passe généré ou saisi sans affichage, TOTP retiré ou gardé, adresses IP
    débloquées, récapitulatif à valider. « < » revient à la question précédente, « q » quitte.
"""

import asyncio
import getpass
import sys

from sqlalchemy import delete, select

from . import breakglass, bruteforce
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


async def reset_admin(email: str, *flags: str) -> None:
    unknown = [f for f in flags if f != "--reset-mfa"]
    if unknown:
        sys.exit(f"Option inconnue : {unknown[0]}")
    async with SessionLocal() as db:
        user = (
            await db.execute(select(User).where(User.email == email.lower(), User.is_admin.is_(True)))
        ).scalar_one_or_none()
        if user is None:
            sys.exit(f"Aucun administrateur avec l'adresse {email}")
        if user.auth_source != "local":
            sys.exit(f"{email} est un compte du domaine (RADIUS) : son mot de passe se change dans l'annuaire.")
        result = await breakglass.apply(
            db, user, breakglass.Choices(user=user, generate=True, reset_mfa="--reset-mfa" in flags)
        )
        await db.commit()
        _print_credentials(result.email, result.password)


async def secours() -> None:
    if not sys.stdin.isatty():
        sys.exit("L'accès de secours se lance depuis un terminal. Sans terminal : reset-admin ADRESSE.")
    print("Mind Mapper, accès de secours d'un administrateur")
    print("Tapez < pour revenir à la question précédente, q pour quitter sans rien changer.")
    async with SessionLocal() as db:
        admins = await breakglass.local_admins(db)
        if not admins:
            sys.exit("Aucun administrateur local dans la base. Pour en créer un : create-admin ADRESSE NOM.")
        blocked = (await bruteforce.blocked_now(db))["ips"]
        try:
            choices = breakglass.Wizard(admins, blocked).run()
        except (breakglass.Abandon, KeyboardInterrupt, EOFError):
            print("\nAbandon : rien n'a été modifié.")
            return
        result = await breakglass.apply(db, choices.user, choices)
        await db.commit()
    print("\nC'est fait.")
    print(f"  Compte            {result.email}")
    if result.password:
        print(f"  Mot de passe      {result.password}")
        print("                    (provisoire, affiché une seule fois, à changer à la connexion)")
    print(f"  Sessions fermées  {result.sessions_closed}")
    if result.mfa_reset:
        print("  Double authentification retirée : elle sera reconfigurée à la connexion.")
    if result.ips_unblocked:
        print(f"  Adresses débloquées  {', '.join(result.ips_unblocked)}")
    print("  L'opération est inscrite dans le journal d'audit (Administration > Sécurité).")


if __name__ == "__main__":
    commands = {
        "create-admin": (create_admin, 2),
        "bootstrap-admin": (bootstrap_admin, 2),
        "reset-admin": (reset_admin, 1),
        "secours": (secours, 0),
    }
    # reset-admin accepte en plus l'option --reset-mfa
    extra = 1 if len(sys.argv) > 1 and sys.argv[1] == "reset-admin" else 0
    if (
        len(sys.argv) < 2
        or sys.argv[1] not in commands
        or not commands[sys.argv[1]][1] + 2 <= len(sys.argv) <= commands[sys.argv[1]][1] + 2 + extra
    ):
        sys.exit(__doc__)
    asyncio.run(commands[sys.argv[1]][0](*sys.argv[2:]))
