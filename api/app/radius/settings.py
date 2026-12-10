"""Réglages RADIUS de l'administrateur et règles de connexion des comptes du domaine.

Rangés dans app_setting (clé « radius »), comme les notifications. Le secret partagé de chaque
serveur y est chiffré (voir secretbox) et n'est jamais renvoyé à l'interface : elle sait
seulement s'il est enregistré.

Qui passe par RADIUS ?

- un compte local (créé dans l'application, avec un mot de passe) se connecte toujours en
  local, même si son adresse est dans un domaine routé vers RADIUS : c'est le compte de
  secours de l'administrateur quand le serveur RADIUS ne répond plus ;
- un compte marqué « domaine » se connecte toujours par RADIUS ;
- un identifiant inconnu passe par RADIUS s'il se termine par un des domaines configurés
  (ou si la liste est vide), et le compte est créé à la première connexion réussie quand la
  création automatique est active.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from .. import secretbox
from ..models import AppSetting, User
from . import client

SETTING_KEY = "radius"
PURPOSE = "radius-secret"
CHALLENGE_PURPOSE = "radius-challenge"
CHALLENGE_TTL = 180


class ServerCfg(BaseModel):
    host: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9.:\-\[\]]+$")
    port: int = Field(default=1812, ge=1, le=65535)
    label: str = Field(default="", max_length=60)
    # Secret partagé chiffré (jamais en clair en base, jamais renvoyé)
    secret_enc: str = ""


class GroupRule(BaseModel):
    """Valeur d'attribut renvoyée par le serveur (Class ou Filter-Id) et ce qu'elle donne."""

    value: str = Field(min_length=1, max_length=200)
    admin: bool = False


class Config(BaseModel):
    enabled: bool = False
    servers: list[ServerCfg] = Field(default_factory=list, max_length=4)
    method: Literal["pap", "chap", "mschap", "mschapv2", "eap-md5", "eap-mschapv2"] = "pap"
    timeout: int = Field(default=3, ge=1, le=30)
    retries: int = Field(default=1, ge=0, le=5)
    nas_identifier: str = Field(default="mind-mapper", max_length=64)
    nas_ip: str = Field(default="", max_length=15, pattern=r"^(\d{1,3}(\.\d{1,3}){3})?$")
    require_message_authenticator: bool = True
    # Domaines dont les identifiants vont vers RADIUS (corp.local…). Vide : tout identifiant
    # sans compte local.
    domains: list[str] = Field(default_factory=list, max_length=20)
    # Nom envoyé au serveur : tel que saisi (jdupont@corp.local), sans le domaine (jdupont) ou
    # au format Windows NETBIOS\jdupont.
    user_format: Literal["as_typed", "strip", "netbios"] = "as_typed"
    netbios: str = Field(default="", max_length=15, pattern=r"^[A-Za-z0-9\-_.]*$")
    auto_create: bool = True
    default_admin: bool = False
    group_attribute: Literal["class", "filter_id"] = "class"
    group_rules: list[GroupRule] = Field(default_factory=list, max_length=50)
    # Seuls les comptes qui reçoivent une de ces valeurs peuvent entrer (vide : tous).
    required_groups: list[str] = Field(default_factory=list, max_length=50)
    # Les comptes du domaine doivent aussi activer le TOTP de l'application.
    require_app_totp: bool = False

    @field_validator("domains", "required_groups")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        out = []
        for item in v:
            item = item.strip().lstrip("@").lower() if item else ""
            if item and item not in out:
                out.append(item[:200])
        return out


async def load(db: AsyncSession) -> Config:
    row = await db.get(AppSetting, SETTING_KEY)
    return Config.model_validate(row.value) if row else Config()


async def save(db: AsyncSession, cfg: Config) -> None:
    from datetime import UTC, datetime

    row = await db.get(AppSetting, SETTING_KEY)
    data = cfg.model_dump(mode="json")
    if row is None:
        db.add(AppSetting(key=SETTING_KEY, value=data, updated_at=datetime.now(UTC)))
    else:
        row.value, row.updated_at = data, datetime.now(UTC)


def encrypt_secret(secret: str) -> str:
    return secretbox.encrypt(secret, PURPOSE)


def servers(cfg: Config) -> list[client.Server]:
    out = []
    for s in cfg.servers:
        secret = secretbox.decrypt(s.secret_enc, PURPOSE)
        if secret:
            out.append(client.Server(s.host.strip("[]"), s.port, secret.encode(), s.label))
    return out


def options(cfg: Config, calling_station: str | None = None) -> client.Options:
    return client.Options(
        timeout=float(cfg.timeout),
        retries=cfg.retries,
        nas_identifier=cfg.nas_identifier or "mind-mapper",
        nas_ip=cfg.nas_ip,
        require_message_authenticator=cfg.require_message_authenticator,
        calling_station=calling_station or "",
    )


def domain_of(identifier: str) -> str:
    return identifier.rsplit("@", 1)[1] if "@" in identifier else ""


def routes_to_radius(cfg: Config, identifier: str, user: User | None) -> bool:
    if user is not None:
        return user.auth_source == "radius"
    if not cfg.enabled:
        return False
    if cfg.user_format != "as_typed" and len(cfg.domains) != 1:
        # Le domaine est retiré avant l'envoi : sans un domaine unique, alice@a.fr et alice@b.fr
        # seraient le même compte de l'annuaire. Pas de création de compte dans ce cas.
        return False
    return not cfg.domains or domain_of(identifier) in cfg.domains


def radius_name(cfg: Config, identifier: str) -> str:
    """Nom d'utilisateur envoyé au serveur RADIUS."""
    local = identifier.rsplit("@", 1)[0]
    if cfg.user_format == "strip":
        return local
    if cfg.user_format == "netbios" and cfg.netbios:
        return f"{cfg.netbios.upper()}\\{local}"
    return identifier


def groups(cfg: Config, result: client.Result) -> list[str]:
    values = result.classes if cfg.group_attribute == "class" else result.filter_ids
    return [v.strip().lower() for v in values]


def allowed(cfg: Config, found: list[str]) -> bool:
    return not cfg.required_groups or any(g in found for g in cfg.required_groups)


def admin_from_groups(cfg: Config, found: list[str]) -> bool | None:
    """True/False si des règles de groupe existent, None sinon (le rôle reste celui du compte)."""
    if not cfg.group_rules:
        return None
    return any(r.admin and r.value.strip().lower() in found for r in cfg.group_rules)


async def authenticate(
    cfg: Config, identifier: str, password: str, ip: str | None, *, state: bytes = b"", server_index: int = 0
) -> client.Result:
    return await client.authenticate(
        servers(cfg),
        options(cfg, ip),
        radius_name(cfg, identifier),
        password,
        cfg.method,
        state=state,
        server_index=server_index,
    )


# --- Jeton de second facteur (Access-Challenge) ---------------------------------------------
# Le State du serveur et l'identifiant sont chiffrés dans un jeton court remis au navigateur :
# aucun état à garder côté serveur, et le jeton expire au bout de trois minutes.


def challenge_token(identifier: str, result: client.Result) -> str:
    import base64
    import json

    payload = {"u": identifier, "s": base64.b64encode(result.state).decode(), "i": result.server_index}
    return secretbox.encrypt(json.dumps(payload), CHALLENGE_PURPOSE)


def read_challenge(token: str, identifier: str) -> tuple[bytes, int] | None:
    import base64
    import json

    raw = secretbox.decrypt(token, CHALLENGE_PURPOSE, ttl=CHALLENGE_TTL)
    if not raw:
        return None
    data = json.loads(raw)
    if data.get("u") != identifier:
        return None
    return base64.b64decode(data["s"]), int(data["i"])
