"""Chiffrement des secrets gardés en base (secret partagé RADIUS…).

La clé vient de MM_SECRET_KEY, que l'installation génère dans /etc/mind-mapper/api.env
(lisible par root et le groupe mindmapper seulement). Une copie de la base seule ne suffit
donc pas à retrouver les secrets. Si la clé change, les secrets déjà enregistrés deviennent
illisibles : il faut les saisir de nouveau dans l'interface.

Sans clé configurée, en développement et dans les tests, une clé fixe sert à la place ; en
production on refuse d'enregistrer un secret plutôt que de le protéger avec une clé connue.
"""

import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import get_settings

_DEV_KEY = "mind-mapper-dev-only-key-not-secret"  # noqa: S105


class SecretKeyMissing(Exception):
    pass


def _fernet(purpose: str) -> Fernet:
    cfg = get_settings()
    key = cfg.secret_key
    if not key:
        if cfg.env == "prod":
            raise SecretKeyMissing
        key = _DEV_KEY
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=purpose.encode()).derive(key.encode())
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt(value: str, purpose: str = "secret") -> str:
    return _fernet(purpose).encrypt(value.encode()).decode()


def decrypt(token: str, purpose: str = "secret", ttl: int | None = None) -> str | None:
    """Valeur en clair, ou None si le jeton est illisible (clé changée, expiré, modifié)."""
    if not token:
        return None
    try:
        return _fernet(purpose).decrypt(token.encode(), ttl=ttl).decode()
    except (InvalidToken, SecretKeyMissing, ValueError):
        return None


def available() -> bool:
    cfg = get_settings()
    return bool(cfg.secret_key) or cfg.env != "prod"
