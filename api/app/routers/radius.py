"""Onglet administrateur « RADIUS » : serveurs, règles des comptes du domaine et test en direct."""

import base64

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, secretbox
from ..db import get_db
from ..deps import client_ip, require_admin, sudo
from ..models import User
from ..radius import client
from ..radius import settings as rs

router = APIRouter(prefix="/admin/radius", tags=["admin"], dependencies=[Depends(sudo)])

HOST = r"^[A-Za-z0-9.:\-\[\]]+$"


class ServerOut(BaseModel):
    host: str
    port: int
    label: str
    has_secret: bool


class ConfigOut(BaseModel):
    enabled: bool
    servers: list[ServerOut]
    method: str
    timeout: int
    retries: int
    nas_identifier: str
    nas_ip: str
    require_message_authenticator: bool
    domains: list[str]
    user_format: str
    netbios: str
    auto_create: bool
    default_admin: bool
    group_attribute: str
    group_rules: list[rs.GroupRule]
    required_groups: list[str]
    require_app_totp: bool
    # Comptes déjà créés par RADIUS, et clé de chiffrement disponible pour enregistrer un secret
    radius_accounts: int
    can_store_secret: bool
    local_admins: int


class ServerIn(BaseModel):
    host: str = Field(min_length=1, max_length=255, pattern=HOST)
    port: int = Field(default=1812, ge=1, le=65535)
    label: str = Field(default="", max_length=60)
    # Absent : on garde le secret enregistré pour ce serveur (même position et même hôte).
    secret: str | None = Field(default=None, min_length=1, max_length=128)


class ConfigIn(BaseModel):
    enabled: bool = False
    servers: list[ServerIn] = Field(default_factory=list, max_length=4)
    method: str = Field(default="pap", pattern="^(pap|chap|mschap|mschapv2|eap-md5|eap-mschapv2)$")
    timeout: int = Field(default=3, ge=1, le=30)
    retries: int = Field(default=1, ge=0, le=5)
    nas_identifier: str = Field(default="mind-mapper", max_length=64)
    nas_ip: str = Field(default="", max_length=15, pattern=r"^(\d{1,3}(\.\d{1,3}){3})?$")
    require_message_authenticator: bool = True
    domains: list[str] = Field(default_factory=list, max_length=20)
    user_format: str = Field(default="as_typed", pattern="^(as_typed|strip|netbios)$")
    netbios: str = Field(default="", max_length=15, pattern=r"^[A-Za-z0-9\-_.]*$")
    auto_create: bool = True
    default_admin: bool = False
    group_attribute: str = Field(default="class", pattern="^(class|filter_id)$")
    group_rules: list[rs.GroupRule] = Field(default_factory=list, max_length=50)
    required_groups: list[str] = Field(default_factory=list, max_length=50)
    require_app_totp: bool = False


async def _out(db: AsyncSession, cfg: rs.Config) -> ConfigOut:
    count = (
        await db.execute(
            select(func.count()).select_from(User).where(User.auth_source == "radius", User.deleted_at.is_(None))
        )
    ).scalar_one()
    local_admins = (
        await db.execute(
            select(func.count())
            .select_from(User)
            .where(
                User.is_admin.is_(True),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
                User.auth_source != "radius",
                User.password_hash.is_not(None),
            )
        )
    ).scalar_one()
    data = cfg.model_dump(exclude={"servers"})
    return ConfigOut(
        **data,
        servers=[
            ServerOut(host=s.host, port=s.port, label=s.label, has_secret=bool(s.secret_enc)) for s in cfg.servers
        ],
        radius_accounts=count,
        can_store_secret=secretbox.available(),
        local_admins=local_admins,
    )


@router.get("", response_model=ConfigOut)
async def get_config(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await _out(db, await rs.load(db))


@router.put("", response_model=ConfigOut)
async def put_config(
    body: ConfigIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    current = await rs.load(db)
    servers: list[rs.ServerCfg] = []
    for s in body.servers:
        if s.secret is not None:
            if not secretbox.available():
                raise HTTPException(
                    409, "Clé de chiffrement des secrets absente : relancez l'installation pour la créer"
                )
            enc = rs.encrypt_secret(s.secret)
        else:
            # Retrouvé par adresse et port : déplacer un serveur dans la liste garde son secret
            old = next((o for o in current.servers if o.host == s.host and o.port == s.port), None)
            enc = old.secret_enc if old else ""
        servers.append(rs.ServerCfg(host=s.host, port=s.port, label=s.label, secret_enc=enc))
    if body.enabled and not any(s.secret_enc for s in servers):
        raise HTTPException(422, "Pour activer RADIUS, indiquez au moins un serveur avec son secret partagé")
    if body.user_format == "netbios" and not body.netbios:
        raise HTTPException(422, "Indiquez le nom NetBIOS du domaine (CORP par exemple)")
    cfg = rs.Config(**{**body.model_dump(exclude={"servers"}), "servers": servers})
    before = (await _out(db, current)).model_dump(exclude={"radius_accounts", "can_store_secret", "local_admins"})
    await rs.save(db, cfg)
    out = await _out(db, cfg)
    changed_secrets = [s.host for s in body.servers if s.secret is not None]
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="radius_config",
        object_type="radius",
        before=before,
        after={
            **out.model_dump(exclude={"radius_accounts", "can_store_secret", "local_admins"}),
            "secrets_changed": changed_secrets,
        },
    )
    await db.commit()
    return out


class TestIn(BaseModel):
    """Essai d'authentification. Sans host, on teste les serveurs enregistrés dans l'ordre, comme
    à la connexion ; avec host, seulement ce serveur, avec le secret saisi ou celui enregistré."""

    host: str | None = Field(default=None, max_length=255, pattern=HOST)
    port: int = Field(default=1812, ge=1, le=65535)
    secret: str | None = Field(default=None, min_length=1, max_length=128)
    method: str | None = Field(default=None, pattern="^(pap|chap|mschap|mschapv2|eap-md5|eap-mschapv2)$")
    timeout: int | None = Field(default=None, ge=1, le=30)
    username: str = Field(min_length=1, max_length=253)
    password: str = Field(min_length=1, max_length=128)
    # Réponse à un Access-Challenge renvoyé par un essai précédent
    state: str | None = Field(default=None, max_length=700)
    server_index: int = Field(default=0, ge=0, le=3)


class Attribute(BaseModel):
    name: str
    value: str


class TestOut(BaseModel):
    outcome: str
    server: str
    message: str
    reply_messages: list[str]
    attributes: list[Attribute]
    message_authenticator: str
    server_proof: bool | None
    elapsed_ms: int
    tried: list[str]
    state: str | None = None
    server_index: int = 0
    # Ce que donnerait une vraie connexion avec ces groupes
    groups: list[str]
    would_be_allowed: bool
    would_be_admin: bool | None
    sent_username: str


@router.post("/test", response_model=TestOut)
async def test(
    body: TestIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    cfg = await rs.load(db)
    opts = rs.options(cfg, client_ip(request))
    if body.timeout:
        opts.timeout = float(body.timeout)
    method = body.method or cfg.method
    if body.host:
        secret = body.secret
        if secret is None:
            saved = next((s for s in cfg.servers if s.host == body.host and s.port == body.port), None)
            secret = secretbox.decrypt(saved.secret_enc, rs.PURPOSE) if saved else None
        if not secret:
            raise HTTPException(422, "Indiquez le secret partagé de ce serveur")
        servers = [client.Server(body.host.strip("[]"), body.port, secret.encode())]
    else:
        servers = rs.servers(cfg)
        if not servers:
            raise HTTPException(422, "Aucun serveur RADIUS enregistré : renseignez un serveur à tester")
    # Un identifiant au format adresse passe par la même transformation qu'à la connexion
    name = rs.radius_name(cfg, body.username.strip()) if "@" in body.username else body.username.strip()
    state = base64.b64decode(body.state) if body.state else b""
    result = await client.authenticate(
        servers,
        opts,
        name,
        body.password,
        method,
        state=state,
        server_index=body.server_index if state else 0,
    )
    found = rs.groups(cfg, result)
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="radius_test",
        object_type="radius",
        after={
            "server": result.server or ", ".join(result.tried),
            "method": method,
            "username": name,
            "outcome": result.outcome,
        },
    )
    await db.commit()
    return TestOut(
        outcome=result.outcome,
        server=result.server,
        message=result.message,
        reply_messages=result.reply_messages,
        attributes=[Attribute(name=n, value=v) for n, v in result.attributes],
        message_authenticator=result.message_authenticator,
        server_proof=result.server_proof,
        elapsed_ms=result.elapsed_ms,
        tried=result.tried,
        state=base64.b64encode(result.state).decode() if result.outcome == "challenge" else None,
        server_index=result.server_index,
        groups=found,
        would_be_allowed=result.ok and rs.allowed(cfg, found),
        would_be_admin=rs.admin_from_groups(cfg, found) if result.ok else None,
        sent_username=name,
    )
