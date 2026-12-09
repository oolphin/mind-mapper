"""Réglages SSO de l'administrateur : fournisseurs OIDC et SAML, règles de groupes.

Rangés dans app_setting (clé « sso »), comme RADIUS. Le secret client OIDC est chiffré
(voir secretbox) et ne revient jamais à l'interface : elle sait seulement s'il est enregistré.

Règles qui ne changent pas, quel que soit le réglage :

- un compte local (avec mot de passe) ou RADIUS ne se connecte jamais par SSO, même si le
  fournisseur annonce la même adresse : le compte local de l'administrateur reste l'accès de
  secours quand le fournisseur d'identité ne répond plus ;
- la double authentification TOTP d'un compte qui l'a activée est demandée aussi après le SSO ;
- seule la connexion lancée depuis l'application est acceptée (pas de réponse SAML non
  sollicitée), et chaque réponse ne sert qu'une fois.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from .. import secretbox
from ..config import get_settings
from ..models import AppSetting

SETTING_KEY = "sso"
PURPOSE = "sso-client-secret"
SLUG = r"^[a-z0-9][a-z0-9-]{1,39}$"


@dataclass
class Identity:
    """Ce que le fournisseur dit de la personne, OIDC comme SAML."""

    subject: str
    email: str | None
    email_verified: bool
    name: str | None
    groups: list[str] = field(default_factory=list)
    claims: dict = field(default_factory=dict)


class GroupRule(BaseModel):
    """Un groupe reçu du fournisseur et ce qu'il donne : administrateur, membre d'une équipe."""

    value: str = Field(min_length=1, max_length=200)
    admin: bool = False
    team_id: uuid.UUID | None = None
    team_role: Literal["membre", "manager"] = "membre"


class Provider(BaseModel):
    id: str = Field(pattern=SLUG)
    kind: Literal["oidc", "saml"]
    label: str = Field(min_length=1, max_length=60)
    enabled: bool = True
    # --- OIDC
    issuer: str = Field(default="", max_length=300)
    client_id: str = Field(default="", max_length=200)
    client_secret_enc: str = ""
    client_auth: Literal["basic", "post", "none"] = "basic"
    scopes: str = Field(default="openid profile email", max_length=300)
    subject_claim: str = Field(default="sub", max_length=80)
    email_claim: str = Field(default="email", max_length=80)
    name_claim: str = Field(default="name", max_length=80)
    groups_claim: str = Field(default="groups", max_length=80)
    # Adresse prise seulement si le fournisseur la dit vérifiée (email_verified)
    require_email_verified: bool = True
    use_userinfo: bool = False
    # Autorité de certification interne (PEM) pour joindre un fournisseur à certificat privé
    ca_pem: str = Field(default="", max_length=20000)
    # --- SAML
    idp_entity_id: str = Field(default="", max_length=300)
    idp_sso_url: str = Field(default="", max_length=500)
    idp_certs: list[str] = Field(default_factory=list, max_length=4)
    sp_entity_id: str = Field(default="", max_length=300)
    email_attribute: str = Field(default="", max_length=200)
    name_attribute: str = Field(default="", max_length=200)
    groups_attribute: str = Field(default="", max_length=200)
    # SHA-1 refusé par défaut ; certains vieux ADFS ne savent rien d'autre
    allow_sha1: bool = False
    # --- Commun
    domains: list[str] = Field(default_factory=list, max_length=20)
    auto_create: bool = True
    default_admin: bool = False
    rules: list[GroupRule] = Field(default_factory=list, max_length=50)
    required_groups: list[str] = Field(default_factory=list, max_length=50)
    # Retire des équipes gérées par les règles les personnes qui n'ont plus le groupe
    remove_from_teams: bool = False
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


class Config(BaseModel):
    providers: list[Provider] = Field(default_factory=list, max_length=8)
    # Adresse publique de l'application, vue par le navigateur (https://planning.exemple.fr).
    # Vide : déduite du nom DNS choisi à l'installation.
    public_url: str = Field(default="", max_length=300)
    # Masque le formulaire mot de passe derrière un lien (les comptes locaux restent possibles)
    sso_first: bool = False


async def load(db: AsyncSession) -> Config:
    row = await db.get(AppSetting, SETTING_KEY)
    return Config.model_validate(row.value) if row else Config()


async def save(db: AsyncSession, cfg: Config) -> None:
    row = await db.get(AppSetting, SETTING_KEY)
    data = cfg.model_dump(mode="json")
    if row is None:
        db.add(AppSetting(key=SETTING_KEY, value=data, updated_at=datetime.now(UTC)))
    else:
        row.value, row.updated_at = data, datetime.now(UTC)


def find(cfg: Config, provider_id: str, *, enabled_only: bool = True) -> Provider | None:
    for p in cfg.providers:
        if p.id == provider_id and (p.enabled or not enabled_only):
            return p
    return None


def client_secret(p: Provider) -> str | None:
    return secretbox.decrypt(p.client_secret_enc, PURPOSE)


def encrypt_secret(value: str) -> str:
    return secretbox.encrypt(value, PURPOSE)


def secure_url(url: str) -> bool:
    """HTTPS obligatoire ; HTTP toléré pour localhost (essais sur le poste de l'administrateur)."""
    parts = urlsplit(url)
    if parts.scheme == "https" and parts.netloc:
        return True
    return parts.scheme == "http" and (parts.hostname or "") in ("localhost", "127.0.0.1", "::1")


def base_url(cfg: Config, request_base: str) -> str:
    """Adresse publique de l'application, sans / final."""
    if cfg.public_url:
        return cfg.public_url.rstrip("/")
    s = get_settings()
    if s.domain:
        port = "" if s.public_port == 443 else f":{s.public_port}"
        return f"https://{s.domain}{port}"
    return request_base.rstrip("/")


def redirect_uri(base: str, p: Provider) -> str:
    return f"{base}/api/auth/sso/{p.id}/callback"


def acs_url(base: str, p: Provider) -> str:
    return f"{base}/api/auth/sso/{p.id}/acs"


def sp_entity_id(base: str, p: Provider) -> str:
    return p.sp_entity_id or f"{base}/api/auth/sso/{p.id}/metadata"


# --- Groupes reçus -------------------------------------------------------------------------------


def normalize_groups(values: list[str]) -> list[str]:
    out: list[str] = []
    for v in values:
        v = str(v).strip().lower()
        if v and v not in out:
            out.append(v[:300])
    return out[:500]


def allowed(p: Provider, groups: list[str]) -> bool:
    return not p.required_groups or any(g in groups for g in p.required_groups)


def admin_from_groups(p: Provider, groups: list[str]) -> bool | None:
    """True/False si une règle donne le rôle administrateur, None sinon (rôle du compte gardé)."""
    if not any(r.admin for r in p.rules):
        return None
    return any(r.admin and r.value.strip().lower() in groups for r in p.rules)


def teams_from_groups(p: Provider, groups: list[str]) -> tuple[dict[uuid.UUID, str], set[uuid.UUID]]:
    """Équipes données par les groupes (avec le rôle le plus fort) et équipes gérées par les règles."""
    managed: set[uuid.UUID] = set()
    wanted: dict[uuid.UUID, str] = {}
    for r in p.rules:
        if r.team_id is None:
            continue
        managed.add(r.team_id)
        if r.value.strip().lower() in groups:
            if wanted.get(r.team_id) != "manager":
                wanted[r.team_id] = r.team_role
    return wanted, managed


def claim(data: dict, path: str):
    """Valeur d'une revendication, chemin à points accepté (realm_access.roles chez Keycloak)."""
    if not path:
        return None
    if path in data:
        return data[path]
    cur = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list | tuple):
        return [str(v) for v in value if isinstance(v, str | int)]
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return [str(value)]
