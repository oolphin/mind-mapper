"""Mots de passe, sessions et autorisations."""

import hashlib
import hmac
import secrets
import time
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from . import passwords, secretbox
from .models import ProjectRole

_ph = PasswordHasher()  # argon2id, paramètres par défaut recommandés par la bibliothèque
_DUMMY_HASH = _ph.hash(secrets.token_hex(16))


_WEAK = {"motdepasse123", "password1234", "azertyuiop12", "123456789012", "administrateur"}


def password_problems(
    password: str, email: str = "", *, min_length: int = 12, banned_words: tuple[str, ...] = ()
) -> list[str]:
    """Règles de mot de passe, renvoyées en clair à l'utilisateur.

    En plus de la longueur et de la variété, le mot de passe est comparé hors ligne aux listes
    de mots de passe divulgués et aux mots qui servent de base aux plus courants (passwords.py).
    """
    problems = []
    if len(password) < min_length:
        problems.append(f"au moins {min_length} caractères")
    if len(password) > 256:
        problems.append("256 caractères au maximum")
    classes = sum(
        [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        problems.append("au moins trois types de caractères parmi minuscules, majuscules, chiffres et symboles")
    local = email.split("@")[0].lower()
    if password.lower() in _WEAK or (len(local) >= 4 and local in password.lower()):
        problems.append("trop facile à deviner")
    elif len(password) <= 256:
        found = passwords.common_problem(password, extra_words=banned_words)
        if found:
            problems.append(found)
    return problems


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Le mot de passe doit faire au moins 12 caractères.")
    return _ph.hash(password)


def temporary_password() -> str:
    """Mot de passe provisoire lisible, à changer à la première connexion."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
    core = "".join(secrets.choice(alphabet) for _ in range(16))
    return f"{core[:4]}-{core[4:8]}-{core[8:12]}-{core[12:]}"


def verify_password(password: str, password_hash: str | None) -> bool:
    """Vérifie en temps constant, même quand le compte n'existe pas."""
    try:
        return _ph.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


_SEALED = "v1:"


def seal_totp(secret: str) -> str:
    """Secret TOTP tel qu'il est rangé en base : chiffré par MM_SECRET_KEY quand elle existe.

    Une copie de la base (sauvegarde égarée, injection SQL en lecture) ne suffit alors plus
    à générer les codes. Sans clé en production, le secret reste en clair plutôt que d'empêcher
    l'activation de la double authentification ; l'écran Sécurité le signale.
    """
    if not secretbox.available():
        return secret
    return _SEALED + secretbox.encrypt(secret, "totp")


def open_totp(stored: str | None) -> str | None:
    """Secret TOTP en clair, que la valeur en base soit chiffrée ou d'avant le chiffrement."""
    if not stored:
        return None
    if stored.startswith(_SEALED):
        return secretbox.decrypt(stored[len(_SEALED) :], "totp")
    return stored


def totp_is_sealed(stored: str | None) -> bool:
    return bool(stored) and stored.startswith(_SEALED)


def totp_step(secret: str, code: str | None, last_step: int | None, at: float | None = None) -> int | None:
    """Pas de temps du code TOTP s'il est valable (un pas d'écart toléré), sinon None.

    Un code déjà accepté (pas inférieur ou égal au dernier utilisé) est refusé : un code
    intercepté ne peut pas être rejoué dans les 30 à 90 secondes où il reste valable.
    Le secret peut être donné chiffré (valeur en base) ou en clair.
    """
    if not code or not code.isdigit() or len(code) != 6:
        return None
    secret = open_totp(secret) or ""
    if not secret:
        return None
    totp = pyotp.TOTP(secret)
    now = time.time() if at is None else at
    current = int(now // totp.interval)
    for step in (current, current - 1, current + 1):
        if hmac.compare_digest(totp.generate_otp(step), code):
            if last_step is not None and step <= last_step:
                return None
            return step
    return None


def new_token() -> tuple[str, str]:
    """Jeton envoyé au navigateur et son empreinte, seule stockée en base."""
    token = secrets.token_urlsafe(32)
    return token, token_digest(token)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def expiry(hours: int) -> datetime:
    return datetime.now(UTC) + timedelta(hours=hours)


class Action(StrEnum):
    view = "view"
    edit_structure = "edit_structure"
    update_progress = "update_progress"
    edit_addressing = "edit_addressing"
    update_ip_status = "update_ip_status"
    update_monitoring = "update_monitoring"
    manage_deliverables = "manage_deliverables"
    edit_report = "edit_report"
    declare_incident = "declare_incident"
    manage_members = "manage_members"
    delete_project = "delete_project"


_ALL = set(Action)
_TECH = {
    Action.view,
    Action.update_progress,
    Action.update_ip_status,
    Action.update_monitoring,
    Action.declare_incident,
}

PERMISSIONS: dict[ProjectRole, set[Action]] = {
    ProjectRole.chef_projet: _ALL,
    ProjectRole.technicien: _TECH,
    ProjectRole.lecteur: {Action.view},
}


def is_allowed(role: ProjectRole | None, action: Action, *, is_admin: bool = False) -> bool:
    if is_admin:
        return True
    if role is None:
        return False
    return action in PERMISSIONS[role]
