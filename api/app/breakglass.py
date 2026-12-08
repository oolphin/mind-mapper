"""Accès de secours : reprendre la main sur un compte administrateur depuis le serveur.

C'est la procédure « brise-glace » pour le jour où l'administrateur a perdu son mot de passe,
son téléphone TOTP, ou s'est fait bloquer par la protection anti force brute, et qu'il n'y a
plus personne pour le débloquer depuis l'interface. Elle n'existe qu'en ligne de commande, sur
le serveur, en root (commande mind-mapper-secours installée dans /usr/local/sbin) : aucune
route web ne permet d'y arriver.

Ne concerne que les comptes locaux. Un compte du domaine (RADIUS) se gère dans l'annuaire.

Chaque passage laisse une trace « break_glass » dans le journal d'audit, visible dans
Administration > Sécurité, sans jamais y écrire de mot de passe.

Copyright Guy SOW / LAB-INF0. Licence AGPL-3.0.
"""

import getpass
import os
import pwd
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import audit, bruteforce
from .models import User, UserSession
from .security import hash_password, password_problems, temporary_password

BACK = "<"
QUIT = "q"


class Abandon(Exception):
    """L'opérateur a quitté : rien n'est écrit en base."""


@dataclass
class Choices:
    user: User | None = None
    generate: bool = True
    password: str | None = None
    force_change: bool = True
    reset_mfa: bool = False
    unblock_ips: list[str] = field(default_factory=list)


@dataclass
class Result:
    email: str
    password: str | None
    sessions_closed: int
    mfa_reset: bool
    ips_unblocked: list[str]


def operator() -> str:
    """Compte système qui a lancé la commande (celui derrière sudo s'il y en a un)."""
    name = os.environ.get("SUDO_USER") or os.environ.get("MM_OPERATOR")
    if name:
        return name[:64]
    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return str(os.getuid())


async def local_admins(db: AsyncSession) -> list[User]:
    q = (
        select(User)
        .where(
            User.is_admin.is_(True),
            User.has_login.is_(True),
            User.deleted_at.is_(None),
            User.auth_source == "local",
        )
        .order_by(User.created_at)
    )
    return list((await db.execute(q)).scalars().all())


async def apply(db: AsyncSession, user: User, c: Choices) -> Result:
    """Applique les choix dans la transaction en cours. L'appelant valide (commit)."""
    if user.auth_source != "local":
        raise ValueError("Un compte du domaine (RADIUS) se gère dans l'annuaire, pas ici.")
    secret = temporary_password() if c.generate else c.password
    if not secret:
        raise ValueError("Mot de passe manquant.")
    user.password_hash = hash_password(secret)
    user.must_change_password = c.generate or c.force_change
    if not user.must_change_password:
        user.password_changed_at = datetime.now(UTC)
    user.is_active = True
    user.failed_logins = 0
    user.locked_until = None
    if c.reset_mfa:
        user.mfa_secret = user.mfa_pending = None
        user.mfa_last_step = None
    # Un administrateur sans TOTP doit le configurer à sa prochaine connexion.
    user.must_enroll_mfa = not user.mfa_secret
    if user.email:
        await bruteforce.record(db, bruteforce.normalize(user.email), None, "reset")
    for ip in c.unblock_ips:
        await bruteforce.record(db, "", ip, "reset")
    sessions = (
        await db.execute(select(func.count()).select_from(UserSession).where(UserSession.user_id == user.id))
    ).scalar_one()
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    after = {
        "compte": user.email,
        "origine": "ligne de commande du serveur",
        "opérateur": operator(),
        "mot de passe": "provisoire généré" if c.generate else "saisi par l'opérateur",
        "à changer": "oui" if user.must_change_password else "non",
        "double authentification": "retirée" if c.reset_mfa else ("gardée" if user.mfa_secret else "à configurer"),
        "sessions fermées": sessions,
    }
    if c.unblock_ips:
        after["adresses débloquées"] = ", ".join(c.unblock_ips)
    await audit.record(
        db, user_id=None, ip=None, action="break_glass", object_type="user", object_id=user.id, after=after
    )
    return Result(
        email=user.email or "",
        password=secret if c.generate else None,
        sessions_closed=sessions,
        mfa_reset=c.reset_mfa,
        ips_unblocked=list(c.unblock_ips),
    )


# --- Assistant interactif ------------------------------------------------------------------


class Wizard:
    """Questions posées une par une. « < » revient à la question précédente, « q » quitte.

    Rien n'est écrit tant que le récapitulatif n'a pas été validé.
    """

    def __init__(
        self,
        admins: list[User],
        blocked_ips: list[dict],
        ask: Callable[[str], str] = input,
        secret: Callable[[str], str] = getpass.getpass,
        say: Callable[[str], None] = print,
    ):
        self.admins = admins
        self.blocked_ips = blocked_ips
        self.ask, self.secret, self.say = ask, secret, say
        self.c = Choices()

    # Chaque étape renvoie True pour avancer, False pour revenir en arrière, None si elle est
    # sautée (on garde alors le sens de déplacement).
    def _read(self, prompt: str) -> str:
        answer = self.ask(prompt).strip()
        if answer.lower() == QUIT:
            raise Abandon
        return answer

    def _yes_no(self, question: str, default: bool) -> bool | str:
        hint = "[O/n]" if default else "[o/N]"
        while True:
            a = self._read(f"{question} {hint} ").lower()
            if a == BACK:
                return BACK
            if a == "":
                return default
            if a in ("o", "oui", "y", "yes"):
                return True
            if a in ("n", "non", "no"):
                return False
            self.say("  Répondez o (oui), n (non), < (question précédente) ou q (quitter).")

    def step_account(self) -> bool | None:
        self.say("\nComptes administrateurs locaux :")
        for i, u in enumerate(self.admins, 1):
            state = []
            if not u.is_active:
                state.append("désactivé")
            state.append("TOTP actif" if u.mfa_secret else "sans TOTP")
            if u.must_change_password:
                state.append("mot de passe provisoire en attente")
            self.say(f"  {i}. {u.email}  ({u.display_name}, {', '.join(state)})")
        default = 1 if len(self.admins) == 1 else None
        while True:
            hint = f" [{default}]" if default else ""
            a = self._read(f"Numéro ou adresse du compte à débloquer{hint} : ")
            if a == BACK:
                self.say("  C'est la première question : q pour quitter.")
                continue
            if a == "" and default:
                a = str(default)
            user = None
            if a.isdigit() and 1 <= int(a) <= len(self.admins):
                user = self.admins[int(a) - 1]
            else:
                user = next((u for u in self.admins if (u.email or "").lower() == a.lower()), None)
            if user is None:
                self.say("  Ce compte n'est pas dans la liste.")
                continue
            self.c.user = user
            return True

    def step_password_mode(self) -> bool | None:
        self.say(
            "\nNouveau mot de passe :\n"
            "  1. Générer un mot de passe provisoire, affiché une seule fois (conseillé)\n"
            "  2. Le saisir moi-même, sans affichage à l'écran"
        )
        while True:
            a = self._read(f"Votre choix [{1 if self.c.generate else 2}] : ")
            if a == BACK:
                return False
            if a == "":
                return True
            if a in ("1", "2"):
                self.c.generate = a == "1"
                return True
            self.say("  Répondez 1, 2, < ou q.")

    def step_password(self) -> bool | None:
        if self.c.generate:
            self.c.password = None
            return None
        email = self.c.user.email or ""
        while True:
            first = self.secret("Mot de passe (vide pour revenir) : ")
            if first == "":
                return False
            problems = password_problems(first, email)
            if problems:
                self.say("  Refusé : " + ", ".join(problems) + ".")
                continue
            if self.secret("Confirmation : ") != first:
                self.say("  Les deux saisies ne correspondent pas, on recommence.")
                continue
            self.c.password = first
            return True

    def step_force_change(self) -> bool | None:
        if self.c.generate:
            self.c.force_change = True
            return None
        a = self._yes_no("L'obliger à changer ce mot de passe à sa prochaine connexion ?", self.c.force_change)
        if a == BACK:
            return False
        self.c.force_change = bool(a)
        return True

    def step_mfa(self) -> bool | None:
        if not self.c.user.mfa_secret:
            self.c.reset_mfa = False
            self.say("\nCe compte n'a pas de double authentification : elle sera demandée à la prochaine connexion.")
            return None
        a = self._yes_no(
            "\nRetirer la double authentification (téléphone perdu) ? Elle sera à reconfigurer à la connexion.",
            self.c.reset_mfa,
        )
        if a == BACK:
            return False
        self.c.reset_mfa = bool(a)
        return True

    def step_ips(self) -> bool | None:
        if not self.blocked_ips:
            self.c.unblock_ips = []
            return None
        ips = ", ".join(b["value"] for b in self.blocked_ips)
        a = self._yes_no(f"\nAdresses IP bloquées en ce moment : {ips}. Les débloquer aussi ?", True)
        if a == BACK:
            return False
        self.c.unblock_ips = [b["value"] for b in self.blocked_ips] if a else []
        return True

    def step_confirm(self) -> bool | None:
        c, u = self.c, self.c.user
        lines = [
            "\nRécapitulatif, rien n'est encore modifié :",
            f"  Compte                     {u.email} ({u.display_name})",
            "  Mot de passe               "
            + ("provisoire, généré et affiché à la fin" if c.generate else "celui que vous venez de saisir"),
            "  À changer à la connexion   " + ("oui" if c.generate or c.force_change else "non"),
        ]
        if u.mfa_secret:
            lines.append("  Double authentification   " + ("retirée, à reconfigurer" if c.reset_mfa else "gardée"))
        else:
            lines.append("  Double authentification   à configurer à la prochaine connexion")
        lines.append("  Blocage anti force brute   levé pour ce compte")
        if c.unblock_ips:
            lines.append(f"  Adresses IP débloquées     {', '.join(c.unblock_ips)}")
        lines.append("  Sessions ouvertes          toutes fermées")
        lines.append("  Journal d'audit            une ligne « accès de secours » sera ajoutée")
        self.say("\n".join(lines))
        while True:
            a = self._read("\nValider ? o (oui), < (revenir), q (quitter sans rien changer) : ").lower()
            if a == BACK:
                return False
            if a in ("o", "oui", "y", "yes"):
                return True
            self.say("  Répondez o, < ou q.")

    def run(self) -> Choices:
        steps = [
            self.step_account,
            self.step_password_mode,
            self.step_password,
            self.step_force_change,
            self.step_mfa,
            self.step_ips,
            self.step_confirm,
        ]
        i, forward = 0, True
        while i < len(steps):
            r = steps[i]()
            if r is None:
                r = forward
            forward = r
            i = i + 1 if r else max(i - 1, 0)
        return self.c
