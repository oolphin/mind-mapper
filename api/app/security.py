"""Mots de passe, sessions et autorisations."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .models import ProjectRole

_ph = PasswordHasher()  # argon2id, paramètres par défaut recommandés par la bibliothèque
_DUMMY_HASH = _ph.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Le mot de passe doit faire au moins 12 caractères.")
    return _ph.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Vérifie en temps constant, même quand le compte n'existe pas."""
    try:
        return _ph.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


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
