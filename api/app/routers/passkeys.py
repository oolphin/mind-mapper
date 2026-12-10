"""Clés d'accès (passkeys, WebAuthn).

Une clé d'accès vit dans le téléphone, l'ordinateur (Windows Hello, Touch ID) ou une clé de
sécurité (YubiKey…). Le serveur ne garde que sa clé publique : rien à voler en base, rien à
hameçonner (la clé ne répond qu'au nom de domaine de l'application). La vérification de
l'utilisateur (code ou biométrie de l'appareil) est exigée : une clé d'accès vaut donc à elle
seule une double authentification.

- Mon compte : ajouter, renommer, retirer ses clés (ajout et retrait demandent une
  authentification récente, comme les réglages sensibles).
- Écran de connexion : « Se connecter avec une clé d'accès », sans saisir d'identifiant.
- Ressaisie : une clé d'accès remplace le mot de passe pour le mode administrateur renforcé.

L'administrateur peut couper les clés d'accès, ou les imposer aux administrateurs qui en ont
une (écran Sécurité, politique des comptes).
"""

import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .. import audit, bruteforce, custom
from ..config import get_settings
from ..db import get_db
from ..deps import client_ip, current_session, current_user, current_user_enrolling
from ..models import AccountLock, Passkey, SsoFlow, User, UserSession
from ..security import token_digest
from ..sessions import recently_authenticated
from ..sso.session import open_session
from .auth import GENERIC, LoginOut, MeOut, too_many, user_agent

router = APIRouter(prefix="/auth", tags=["auth"])

FLOW_TTL = timedelta(minutes=5)
MAX_KEYS = 10
PROVIDER = "passkey"


def rp(request: Request) -> tuple[str, list[str]]:
    """Identifiant de la partie de confiance (nom de domaine) et origines acceptées.

    En production, le nom vient de MM_DOMAIN (choisi à l'installation) et les origines de
    MM_ALLOWED_ORIGINS : jamais de l'en-tête Host, qu'un client pourrait forger."""
    cfg = get_settings()
    origins = [o.rstrip("/") for o in cfg.allowed_origins if o]
    if cfg.domain:
        return cfg.domain, origins
    host = urlsplit(origins[0]).hostname if origins else None
    return host or (request.url.hostname or "localhost"), origins


async def _policy(db: AsyncSession) -> custom.AccountSecurity:
    policy = await custom.load(db, "account_security")
    if not policy.passkeys:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Les clés d'accès sont désactivées sur cette installation")
    return policy


async def _new_flow(db: AsyncSession, purpose: str, challenge: bytes, user_id: uuid.UUID | None) -> str:
    now = datetime.now(UTC)
    await db.execute(
        delete(SsoFlow)
        .where(SsoFlow.provider == PROVIDER, SsoFlow.created_at < now - FLOW_TTL)
        .execution_options(synchronize_session=False)
    )
    token = secrets.token_urlsafe(32)
    db.add(
        SsoFlow(
            id=token_digest(token),
            provider=PROVIDER,
            purpose=purpose,
            data={"challenge": bytes_to_base64url(challenge)},
            created_by=user_id,
            created_at=now,
        )
    )
    return token


async def _take_flow(db: AsyncSession, token: str, purpose: str, user_id: uuid.UUID | None) -> bytes:
    """Défi de la demande, utilisable une seule fois et pendant cinq minutes."""
    flow = await db.get(SsoFlow, token_digest(token)) if token and len(token) <= 128 else None
    now = datetime.now(UTC)
    if flow is None or flow.provider != PROVIDER or flow.purpose != purpose or flow.created_by != user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La demande de clé d'accès a expiré, recommencez")
    created = flow.created_at if flow.created_at.tzinfo else flow.created_at.replace(tzinfo=UTC)
    await db.delete(flow)
    if now - created > FLOW_TTL:
        await db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La demande de clé d'accès a expiré, recommencez")
    return base64url_to_bytes(flow.data["challenge"])


def _transports(values: list) -> list[AuthenticatorTransport]:
    out = []
    for v in values or []:
        try:
            out.append(AuthenticatorTransport(v))
        except ValueError:
            continue
    return out


def _descriptors(keys: list[Passkey]) -> list[PublicKeyCredentialDescriptor]:
    return [
        PublicKeyCredentialDescriptor(id=base64url_to_bytes(k.credential_id), transports=_transports(k.transports))
        for k in keys
    ]


async def _keys(db: AsyncSession, user_id: uuid.UUID) -> list[Passkey]:
    q = select(Passkey).where(Passkey.user_id == user_id).order_by(Passkey.created_at)
    return list((await db.execute(q)).scalars())


class Options(BaseModel):
    flow: str
    # Options WebAuthn, telles que navigator.credentials.create()/get() les attendent (base64url)
    options: dict


class Finish(BaseModel):
    flow: str = Field(min_length=20, max_length=128)
    # Réponse du navigateur (PublicKeyCredential sérialisée en JSON, base64url)
    credential: dict
    name: str | None = Field(default=None, max_length=80)


class PasskeyOut(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime
    last_used_at: datetime | None


class PasskeyPatch(BaseModel):
    name: str = Field(min_length=1, max_length=80)


def _credential_size(credential: dict) -> None:
    if len(json.dumps(credential)) > 64_000:
        raise HTTPException(422, "Clé d'accès refusée")


# --- Mon compte : enregistrer ses clés -------------------------------------------------------


def _recent(sess: UserSession) -> None:
    # Ajouter ou retirer une clé change la façon de se connecter : même règle que pour les
    # réglages sensibles, sinon une session volée pourrait s'installer une porte dérobée.
    if not recently_authenticated(sess):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "reauth_required")


@router.get("/passkeys", response_model=list[PasskeyOut])
async def list_passkeys(user: User = Depends(current_user_enrolling), db: AsyncSession = Depends(get_db)):
    return [
        PasskeyOut(id=k.id, name=k.name, created_at=k.created_at, last_used_at=k.last_used_at)
        for k in await _keys(db, user.id)
    ]


@router.post("/passkeys/begin", response_model=Options)
async def begin_register(
    request: Request,
    sess: UserSession = Depends(current_session),
    user: User = Depends(current_user_enrolling),
    db: AsyncSession = Depends(get_db),
):
    await _policy(db)
    _recent(sess)
    keys = await _keys(db, user.id)
    if len(keys) >= MAX_KEYS:
        raise HTTPException(422, f"{MAX_KEYS} clés d'accès au plus par compte")
    rp_id, _ = rp(request)
    opts = generate_registration_options(
        rp_id=rp_id,
        rp_name="Mind Mapper",
        user_id=user.id.bytes,
        user_name=user.email or user.display_name,
        user_display_name=user.display_name,
        exclude_credentials=_descriptors(keys),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    flow = await _new_flow(db, "pk_new", opts.challenge, user.id)
    await db.commit()
    return Options(flow=flow, options=json.loads(options_to_json(opts)))


@router.post("/passkeys/finish", response_model=PasskeyOut, status_code=201)
async def finish_register(
    body: Finish,
    request: Request,
    sess: UserSession = Depends(current_session),
    user: User = Depends(current_user_enrolling),
    db: AsyncSession = Depends(get_db),
):
    await _policy(db)
    _recent(sess)
    _credential_size(body.credential)
    challenge = await _take_flow(db, body.flow, "pk_new", user.id)
    rp_id, origins = rp(request)
    try:
        v = verify_registration_response(
            credential=body.credential,
            expected_challenge=challenge,
            expected_rp_id=rp_id,
            expected_origin=origins,
            require_user_verification=True,
        )
    except (InvalidRegistrationResponse, ValueError, KeyError, TypeError) as e:
        await db.commit()
        raise HTTPException(422, "Clé d'accès refusée") from e
    cred_id = bytes_to_base64url(v.credential_id)
    if (await db.execute(select(Passkey.id).where(Passkey.credential_id == cred_id))).first():
        await db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette clé d'accès est déjà enregistrée")
    transports = [t for t in (body.credential.get("response") or {}).get("transports") or [] if isinstance(t, str)]
    count = (await db.execute(select(func.count()).select_from(Passkey).where(Passkey.user_id == user.id))).scalar_one()
    key = Passkey(
        user_id=user.id,
        credential_id=cred_id,
        public_key=v.credential_public_key,
        sign_count=v.sign_count,
        transports=transports[:8],
        name=(body.name or "").strip()[:80] or f"Clé d'accès {count + 1}",
    )
    db.add(key)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="passkey_add",
        object_type="user",
        object_id=user.id,
        after={"name": key.name},
    )
    await db.commit()
    return PasskeyOut(id=key.id, name=key.name, created_at=key.created_at, last_used_at=None)


async def _mine(db: AsyncSession, user: User, key_id: uuid.UUID) -> Passkey:
    key = await db.get(Passkey, key_id)
    if key is None or key.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clé d'accès introuvable")
    return key


@router.patch("/passkeys/{key_id}", response_model=PasskeyOut)
async def rename_passkey(
    key_id: uuid.UUID,
    body: PasskeyPatch,
    user: User = Depends(current_user_enrolling),
    db: AsyncSession = Depends(get_db),
):
    key = await _mine(db, user, key_id)
    key.name = body.name.strip()
    await db.commit()
    return PasskeyOut(id=key.id, name=key.name, created_at=key.created_at, last_used_at=key.last_used_at)


@router.delete("/passkeys/{key_id}", status_code=204)
async def delete_passkey(
    key_id: uuid.UUID,
    request: Request,
    sess: UserSession = Depends(current_session),
    user: User = Depends(current_user_enrolling),
    db: AsyncSession = Depends(get_db),
):
    _recent(sess)
    key = await _mine(db, user, key_id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="passkey_delete",
        object_type="user",
        object_id=user.id,
        before={"name": key.name},
    )
    await db.delete(key)
    await db.commit()


# --- Connexion et ressaisie ------------------------------------------------------------------


@router.post("/passkey/begin", response_model=Options)
async def begin_login(request: Request, db: AsyncSession = Depends(get_db)):
    """Connexion sans identifiant : le navigateur propose les clés d'accès de ce site."""
    await _policy(db)
    wait = await bruteforce.ip_wait(db, client_ip(request))
    if wait:
        raise too_many(wait)
    rp_id, _ = rp(request)
    opts = generate_authentication_options(rp_id=rp_id, user_verification=UserVerificationRequirement.REQUIRED)
    flow = await _new_flow(db, "pk_login", opts.challenge, None)
    await db.commit()
    return Options(flow=flow, options=json.loads(options_to_json(opts)))


async def _verify(db: AsyncSession, request: Request, credential: dict, challenge: bytes) -> Passkey | None:
    _credential_size(credential)
    raw_id = credential.get("rawId") or credential.get("id")
    if not isinstance(raw_id, str) or len(raw_id) > 1400:
        return None
    key = (await db.execute(select(Passkey).where(Passkey.credential_id == raw_id))).scalar_one_or_none()
    if key is None:
        return None
    rp_id, origins = rp(request)
    try:
        v = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=rp_id,
            expected_origin=origins,
            credential_public_key=key.public_key,
            credential_current_sign_count=key.sign_count,
            require_user_verification=True,
        )
    except (InvalidAuthenticationResponse, ValueError, KeyError, TypeError):
        return None
    # Le compteur d'une clé copiée finit par revenir en arrière : py_webauthn le refuse alors.
    key.sign_count = v.new_sign_count
    key.last_used_at = datetime.now(UTC)
    return key


@router.post("/passkey/finish", response_model=LoginOut)
async def finish_login(
    body: Finish,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    await _policy(db)
    ip = client_ip(request)
    wait = await bruteforce.ip_wait(db, ip)
    if wait:
        raise too_many(wait)
    challenge = await _take_flow(db, body.flow, "pk_login", None)
    key = await _verify(db, request, body.credential, challenge)
    user = await db.get(User, key.user_id) if key is not None else None
    if key is None or user is None or not user.is_active or not user.has_login or user.deleted_at is not None:
        await bruteforce.record(db, "passkey:?", ip, "failed", agent=user_agent(request), source="passkey")
        await audit.record(
            db, user_id=None, ip=ip, action="login_failed", object_type="user", after={"source": "passkey"}
        )
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC)
    email = bruteforce.normalize(user.email or "")
    # Verrou permanent posé par l'administrateur ou après des échecs répétés : il tient aussi ici.
    if email and await db.get(AccountLock, email) is not None:
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC)
    outbox = await open_session(db, user, request, ip, PROVIDER, response, method="passkey")
    await db.commit()
    background.add_task(outbox.flush)
    sess = (
        await db.execute(
            select(UserSession).where(UserSession.user_id == user.id).order_by(UserSession.created_at.desc()).limit(1)
        )
    ).scalar_one()
    return LoginOut(user=MeOut.model_validate(user), csrf_token=sess.csrf_token)


@router.post("/reauth/passkey/begin", response_model=Options)
async def begin_reauth(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Ressaisie par clé d'accès : seules les clés du compte connecté sont proposées."""
    await _policy(db)
    keys = await _keys(db, user.id)
    if not keys:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clé d'accès introuvable")
    rp_id, _ = rp(request)
    opts = generate_authentication_options(
        rp_id=rp_id, allow_credentials=_descriptors(keys), user_verification=UserVerificationRequirement.REQUIRED
    )
    flow = await _new_flow(db, "pk_reauth", opts.challenge, user.id)
    await db.commit()
    return Options(flow=flow, options=json.loads(options_to_json(opts)))


@router.post("/reauth/passkey/finish", status_code=204)
async def finish_reauth(
    body: Finish,
    request: Request,
    sess: UserSession = Depends(current_session),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    await _policy(db)
    challenge = await _take_flow(db, body.flow, "pk_reauth", user.id)
    key = await _verify(db, request, body.credential, challenge)
    if key is None or key.user_id != user.id:
        await audit.record(
            db, user_id=user.id, ip=client_ip(request), action="reauth_failed", object_type="user", object_id=user.id
        )
        await db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Clé d'accès refusée")
    sess.auth_at = datetime.now(UTC)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="reauth",
        object_type="user",
        object_id=user.id,
        after={"source": "passkey"},
    )
    await db.commit()


async def has_passkey(db: AsyncSession, user_id: uuid.UUID) -> bool:
    return (await db.execute(select(Passkey.id).where(Passkey.user_id == user_id).limit(1))).first() is not None
