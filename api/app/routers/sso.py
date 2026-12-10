"""Connexion SSO (OIDC et SAML) : départ, retour du fournisseur, second facteur, onglet admin.

Le navigateur part de /api/auth/sso/{id}/start et revient sur /callback (OIDC) ou /acs (SAML).
Entre les deux, un cookie court garde le jeton du flux ; la ligne sso_flow correspondante
porte state, nonce, vérificateur PKCE ou identifiant de demande SAML. Le cookie est en
SameSite=None (avec Secure) parce que la réponse SAML arrive par un POST d'un autre site :
il ne porte rien d'autre que ce jeton à usage unique.

À la fin, le navigateur est renvoyé vers l'application : / en cas de succès, /?sso=mfa si le
compte a la double authentification, /?sso_error=<raison> sinon, /?sso_test=1 après un essai.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from .. import audit, bruteforce, secretbox
from ..config import get_settings
from ..db import get_db
from ..deps import client_ip, require_admin, sudo
from ..models import AccountLock, SsoFlow, SsoIdentity, Team, User
from ..security import token_digest, totp_step
from ..sso import accounts, oidc, saml
from ..sso import settings as ss
from ..sso.session import open_session

router = APIRouter(prefix="/auth/sso", tags=["auth"])
admin = APIRouter(prefix="/admin/sso", tags=["admin"], dependencies=[Depends(sudo)])

FLOW_TTL = timedelta(minutes=10)
MFA_TTL = timedelta(minutes=5)
TEST_TTL = timedelta(minutes=15)


def _cookie(name: str) -> str:
    return f"__Host-{name}" if get_settings().cookie_secure else name


FLOW_COOKIE = "mm_sso"
MFA_COOKIE = "mm_sso_mfa"


def _set_cookie(response: Response, name: str, value: str, max_age: int, *, cross_site: bool) -> None:
    cfg = get_settings()
    response.set_cookie(
        _cookie(name),
        value,
        httponly=True,
        secure=cfg.cookie_secure,
        # SameSite=None exige Secure : sans HTTPS (développement), Lax suffit pour OIDC
        samesite="none" if cross_site and cfg.cookie_secure else ("lax" if cross_site else "strict"),
        max_age=max_age,
        path="/",
    )


def _drop_cookie(response: Response, name: str) -> None:
    response.delete_cookie(_cookie(name), path="/", secure=get_settings().cookie_secure, httponly=True)


def _back(path: str, *, clear_flow: bool = True) -> RedirectResponse:
    resp = RedirectResponse(path, status_code=status.HTTP_303_SEE_OTHER)
    if clear_flow:
        _drop_cookie(resp, FLOW_COOKIE)
    return resp


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def _provider(db: AsyncSession, provider_id: str, *, enabled_only: bool = True) -> tuple[ss.Config, ss.Provider]:
    cfg = await ss.load(db)
    p = ss.find(cfg, provider_id, enabled_only=enabled_only)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fournisseur SSO inconnu ou désactivé")
    return cfg, p


async def _new_flow(
    db: AsyncSession, p: ss.Provider, purpose: str, data: dict, created_by: uuid.UUID | None = None
) -> str:
    now = datetime.now(UTC)
    await db.execute(
        delete(SsoFlow)
        .where(
            SsoFlow.created_at < now - timedelta(hours=1),
            # Assertions SAML déjà servies : gardées un jour (voir _replayed)
            (SsoFlow.purpose != REPLAY) | (SsoFlow.created_at < now - REPLAY_TTL),
        )
        .execution_options(synchronize_session=False)
    )
    token = secrets.token_urlsafe(32)
    db.add(
        SsoFlow(
            id=token_digest(token),
            provider=p.id,
            purpose=purpose,
            data=data,
            created_by=created_by,
            created_at=now,
        )
    )
    return token


async def _begin(db: AsyncSession, request: Request, p: ss.Provider, cfg: ss.Config, purpose: str, by=None):
    """Prépare le départ vers le fournisseur : (adresse, jeton du flux)."""
    base = ss.base_url(cfg, str(request.base_url))
    state = secrets.token_urlsafe(24)
    if p.kind == "oidc":
        try:
            meta = await oidc.discover(p)
        except oidc.OidcError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Fournisseur OIDC injoignable : {exc}") from exc
        verifier, challenge = oidc.pkce()
        nonce = secrets.token_urlsafe(24)
        token = await _new_flow(
            db, p, purpose, {"state": state, "nonce": nonce, "verifier": verifier, "base": base}, by
        )
        url = oidc.authorize_url(p, meta, ss.redirect_uri(base, p), state, nonce, challenge)
    else:
        if not p.idp_sso_url or not ss.secure_url(p.idp_sso_url):
            raise HTTPException(422, "Adresse SSO du fournisseur SAML absente ou non HTTPS")
        request_id = saml.new_request_id()
        token = await _new_flow(db, p, purpose, {"state": state, "request_id": request_id, "base": base}, by)
        url = saml.authn_request(p, ss.acs_url(base, p), ss.sp_entity_id(base, p), request_id, state)
    return url, token


@router.get("/{provider_id}/start")
async def start(provider_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    cfg, p = await _provider(db, provider_id)
    try:
        url, token = await _begin(db, request, p, cfg, "login")
    except HTTPException as exc:
        await audit.record(
            db,
            user_id=None,
            ip=client_ip(request),
            action="sso_failed",
            object_type="sso",
            after={"provider": p.id, "error": str(exc.detail)[:300]},
        )
        await db.commit()
        return _back("/?sso_error=unavailable")
    await db.commit()
    resp = RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)
    _set_cookie(resp, FLOW_COOKIE, token, int(FLOW_TTL.total_seconds()), cross_site=True)
    return resp


async def _flow(db: AsyncSession, request: Request, p: ss.Provider, state: str | None) -> SsoFlow | None:
    """Flux de ce navigateur, encore valable, pour ce fournisseur et ce state ; marqué utilisé."""
    token = request.cookies.get(_cookie(FLOW_COOKIE))
    if not token or len(token) > 128:
        return None
    flow = await db.get(SsoFlow, token_digest(token))
    if flow is None or flow.provider != p.id or flow.used_at is not None or flow.purpose not in ("login", "test"):
        return None
    if datetime.now(UTC) - _aware(flow.created_at) > FLOW_TTL:
        return None
    if not state or not secrets.compare_digest(str(flow.data.get("state", "")), state):
        return None
    flow.used_at = datetime.now(UTC)
    return flow


def _trim(claims: dict) -> dict:
    """Revendications montrées à l'administrateur pendant un essai : raccourcies, sans jeton."""
    out = {}
    for k, v in list(claims.items())[:60]:
        if k.lower() in ("access_token", "id_token", "refresh_token"):
            continue
        if isinstance(v, list):
            v = [str(x)[:200] for x in v[:50]]
        elif isinstance(v, dict):
            v = {str(a)[:80]: str(b)[:200] for a, b in list(v.items())[:30]}
        elif not isinstance(v, bool | int | float) and v is not None:
            v = str(v)[:300]
        out[str(k)[:200]] = v
    return out


async def _finish(
    db: AsyncSession,
    request: Request,
    p: ss.Provider,
    flow: SsoFlow,
    ident: ss.Identity | None,
    error: str | None,
):
    ip = client_ip(request)
    if flow.purpose == "test":
        result: dict = {"provider": p.id, "label": p.label, "kind": p.kind, "at": datetime.now(UTC).isoformat()}
        if error:
            result["error"] = error[:500]
        elif ident is not None:
            decision = await accounts.decide(db, p, ident)
            result |= {
                "subject": ident.subject,
                "email": ident.email,
                "email_verified": ident.email_verified,
                "name": ident.name,
                "groups": ident.groups[:100],
                "claims": _trim(ident.claims),
                "decision": decision.summary(),
            }
        flow.result = result
        await audit.record(
            db,
            user_id=flow.created_by,
            ip=ip,
            action="sso_test",
            object_type="sso",
            after={"provider": p.id, "ok": not error, "error": (error or "")[:200], "subject": result.get("subject")},
        )
        await db.commit()
        return _back("/?sso_test=1")

    if error:
        await audit.record(
            db,
            user_id=None,
            ip=ip,
            action="sso_failed",
            object_type="sso",
            after={"provider": p.id, "error": error[:300]},
        )
        await db.commit()
        return _back("/?sso_error=invalid")
    if ident is None:
        return _back("/?sso_error=invalid")
    decision = await accounts.decide(db, p, ident)
    if not decision.ok:
        await audit.record(
            db,
            user_id=decision.user.id if decision.user is not None else None,
            ip=ip,
            action="sso_refused",
            object_type="sso",
            after={"provider": p.id, "reason": decision.reason, "email": ident.email, "subject": ident.subject},
        )
        await db.commit()
        return _back(f"/?sso_error={decision.reason}")
    user = await accounts.apply(db, p, ident, decision, ip)
    # Verrouillage permanent posé après des échecs répétés : il tient aussi pour le SSO, seul un
    # administrateur le lève. Un blocage temporaire, lui, ne gêne pas le SSO (le fournisseur a
    # authentifié la personne, et la réussite remet le compteur à zéro comme une connexion locale).
    if user.email and await db.get(AccountLock, bruteforce.normalize(user.email)) is not None:
        await audit.record(
            db,
            user_id=user.id,
            ip=ip,
            action="sso_refused",
            object_type="sso",
            after={"provider": p.id, "reason": "locked", "email": ident.email},
        )
        await db.commit()
        return _back("/?sso_error=locked")
    if user.mfa_secret:
        # Double authentification de l'application : un dernier écran demande le code
        token = await _new_flow(db, p, "mfa", {"user": str(user.id)})
        await db.commit()
        resp = _back("/?sso=mfa")
        _set_cookie(resp, MFA_COOKIE, token, int(MFA_TTL.total_seconds()), cross_site=False)
        return resp
    resp = _back("/")
    outbox = await open_session(db, user, request, ip, p.id, resp)
    await db.commit()
    resp.background = BackgroundTask(outbox.flush)
    return resp


@router.get("/{provider_id}/callback")
async def oidc_callback(
    provider_id: str,
    request: Request,
    state: str | None = None,
    code: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    _, p = await _provider(db, provider_id, enabled_only=False)
    if p.kind != "oidc":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fournisseur SSO inconnu ou désactivé")
    flow = await _flow(db, request, p, state)
    if flow is None or (flow.purpose == "login" and not p.enabled):
        await db.commit()
        return _back("/?sso_error=expired")
    if error or not code:
        msg = f"Le fournisseur a refusé : {(error_description or error or 'pas de code')[:200]}"
        if flow.purpose == "login":
            await db.commit()
            return _back("/?sso_error=denied")
        return await _finish(db, request, p, flow, None, msg)
    try:
        meta = await oidc.discover(p)
        redirect = ss.redirect_uri(flow.data.get("base", ""), p)
        tokens = await oidc.exchange(p, meta, code[:2048], redirect, flow.data["verifier"])
        claims = await oidc.verify_id_token(p, meta, tokens["id_token"], flow.data["nonce"])
        extra = await oidc.userinfo(p, meta, str(tokens.get("access_token", ""))) if p.use_userinfo else None
        ident = oidc.identity(p, claims, extra)
    except oidc.OidcError as exc:
        return await _finish(db, request, p, flow, None, str(exc))
    return await _finish(db, request, p, flow, ident, None)


@router.post("/{provider_id}/acs")
async def saml_acs(provider_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    _, p = await _provider(db, provider_id, enabled_only=False)
    if p.kind != "saml":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fournisseur SSO inconnu ou désactivé")
    body = await request.body()
    form = parse_qs(body.decode("ascii", errors="replace"), max_num_fields=10)
    response_b64 = (form.get("SAMLResponse") or [""])[0]
    relay = (form.get("RelayState") or [""])[0]
    flow = await _flow(db, request, p, relay)
    if flow is None or (flow.purpose == "login" and not p.enabled):
        await audit.record(
            db,
            user_id=None,
            ip=client_ip(request),
            action="sso_failed",
            object_type="sso",
            after={"provider": p.id, "error": "réponse sans connexion en cours (non sollicitée, expirée ou rejouée)"},
        )
        await db.commit()
        return _back("/?sso_error=expired")
    if not response_b64:
        return await _finish(db, request, p, flow, None, "Aucune réponse SAML reçue")
    base = flow.data.get("base", "")
    try:
        ident = saml.parse_response(
            response_b64,
            p,
            acs=ss.acs_url(base, p),
            entity_id=ss.sp_entity_id(base, p),
            request_id=flow.data["request_id"],
        )
    except saml.SamlError as exc:
        return await _finish(db, request, p, flow, None, str(exc))
    if await _replayed(db, p, ident):
        return await _finish(db, request, p, flow, None, "Assertion déjà utilisée (rejeu refusé)")
    return await _finish(db, request, p, flow, ident, None)


REPLAY = "replay"
REPLAY_TTL = timedelta(hours=24)


async def _replayed(db: AsyncSession, p: ss.Provider, ident: ss.Identity) -> bool:
    """Une assertion SAML ne sert qu'une fois : son identifiant est noté jusqu'à sa péremption
    (au plus un jour, bien au-delà du NotOnOrAfter habituel de quelques minutes)."""
    aid = str(ident.claims.pop("_assertion_id", "") or "")
    if not aid:
        return True
    key = token_digest(f"saml-assertion:{p.id}:{aid}")
    if await db.get(SsoFlow, key) is not None:
        return True
    db.add(SsoFlow(id=key, provider=p.id, purpose=REPLAY, data={}, created_at=datetime.now(UTC)))
    await db.flush()
    return False


@router.get("/{provider_id}/metadata")
async def sp_metadata(provider_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    cfg, p = await _provider(db, provider_id, enabled_only=False)
    if p.kind != "saml":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fournisseur SSO inconnu ou désactivé")
    base = ss.base_url(cfg, str(request.base_url))
    xml = saml.sp_metadata(ss.sp_entity_id(base, p), ss.acs_url(base, p))
    return Response(
        xml,
        media_type="application/samlmetadata+xml",
        headers={"Content-Disposition": f'attachment; filename="mind-mapper-{p.id}-metadata.xml"'},
    )


class MfaIn(BaseModel):
    otp: str = Field(pattern=r"^\d{6}$")


@router.post("/mfa", status_code=204)
async def sso_mfa(
    body: MfaIn,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Code TOTP après une connexion SSO réussie, pour un compte qui a la double authentification."""
    token = request.cookies.get(_cookie(MFA_COOKIE))
    flow = await db.get(SsoFlow, token_digest(token)) if token and len(token) <= 128 else None
    if (
        flow is None
        or flow.purpose != "mfa"
        or flow.used_at is not None
        or datetime.now(UTC) - _aware(flow.created_at) > MFA_TTL
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Connexion SSO expirée : recommencez")
    user = await db.get(User, uuid.UUID(flow.data["user"]))
    if user is None or not user.is_active or not user.mfa_secret:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Connexion SSO expirée : recommencez")
    ip = client_ip(request)
    email = bruteforce.normalize(user.email or "")
    wait = await bruteforce.wait(db, email, ip)
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            bruteforce.wait_message(wait),
            headers={"Retry-After": bruteforce.retry_after(wait)},
        )
    step = totp_step(user.mfa_secret, body.otp, user.mfa_last_step)
    if step is None:
        await bruteforce.record(
            db, email, ip, "failed", agent=(request.headers.get("user-agent") or "")[:300], source="sso"
        )
        await audit.record(
            db,
            user_id=user.id,
            ip=ip,
            action="login_failed",
            object_type="login",
            object_id=user.id,
            after={"email": email, "source": f"sso:{flow.provider}", "step": "totp"},
        )
        if await bruteforce.email_wait(db, email):
            flow.used_at = datetime.now(UTC)
        await db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code incorrect")
    flow.used_at = datetime.now(UTC)
    user.mfa_last_step = step
    outbox = await open_session(db, user, request, ip, flow.provider, response)
    _drop_cookie(response, MFA_COOKIE)
    await db.commit()
    background.add_task(outbox.flush)


# --- Administration ---------------------------------------------------------------------------


class RuleIO(BaseModel):
    value: str = Field(min_length=1, max_length=200)
    admin: bool = False
    team_id: uuid.UUID | None = None
    team_role: str = Field(default="membre", pattern="^(membre|manager)$")


class ProviderIO(BaseModel):
    """Fournisseur tel que l'interface le voit et le renvoie. Le secret client n'est jamais
    renvoyé : client_secret vide ou absent garde celui enregistré."""

    id: str = Field(pattern=ss.SLUG)
    kind: str = Field(pattern="^(oidc|saml)$")
    label: str = Field(min_length=1, max_length=60)
    enabled: bool = True
    issuer: str = Field(default="", max_length=300)
    client_id: str = Field(default="", max_length=200)
    client_secret: str | None = Field(default=None, max_length=500)
    has_secret: bool = False
    client_auth: str = Field(default="basic", pattern="^(basic|post|none)$")
    scopes: str = Field(default="openid profile email", max_length=300)
    subject_claim: str = Field(default="sub", max_length=80)
    email_claim: str = Field(default="email", max_length=80)
    name_claim: str = Field(default="name", max_length=80)
    groups_claim: str = Field(default="groups", max_length=80)
    require_email_verified: bool = True
    use_userinfo: bool = False
    ca_pem: str = Field(default="", max_length=20000)
    idp_entity_id: str = Field(default="", max_length=300)
    idp_sso_url: str = Field(default="", max_length=500)
    idp_certs: list[str] = Field(default_factory=list, max_length=4)
    sp_entity_id: str = Field(default="", max_length=300)
    email_attribute: str = Field(default="", max_length=200)
    name_attribute: str = Field(default="", max_length=200)
    groups_attribute: str = Field(default="", max_length=200)
    allow_sha1: bool = False
    domains: list[str] = Field(default_factory=list, max_length=20)
    auto_create: bool = True
    default_admin: bool = False
    rules: list[RuleIO] = Field(default_factory=list, max_length=50)
    required_groups: list[str] = Field(default_factory=list, max_length=50)
    remove_from_teams: bool = False
    require_app_totp: bool = False


class Endpoints(BaseModel):
    redirect_uri: str
    acs_url: str
    entity_id: str
    metadata_url: str
    start_url: str


class CertInfo(BaseModel):
    subject: str
    not_before: str
    not_after: str
    expired: bool
    fingerprint: str


class ProviderOut(ProviderIO):
    endpoints: Endpoints
    accounts: int
    certs: list[CertInfo] = Field(default_factory=list)


class ConfigOut(BaseModel):
    providers: list[ProviderOut]
    public_url: str
    sso_first: bool
    base_url: str
    can_store_secret: bool
    local_admins: int
    teams: list[dict]


class ConfigIn(BaseModel):
    providers: list[ProviderIO] = Field(default_factory=list, max_length=8)
    public_url: str = Field(default="", max_length=300)
    sso_first: bool = False


async def _out(db: AsyncSession, request: Request, cfg: ss.Config) -> ConfigOut:
    base = ss.base_url(cfg, str(request.base_url))
    counts = dict((await db.execute(select(SsoIdentity.provider, func.count()).group_by(SsoIdentity.provider))).all())
    local_admins = (
        await db.execute(
            select(func.count())
            .select_from(User)
            .where(
                User.is_admin.is_(True),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
                User.auth_source == "local",
                User.password_hash.is_not(None),
            )
        )
    ).scalar_one()
    teams = [
        {"id": str(tid), "name": name}
        for tid, name in (await db.execute(select(Team.id, Team.name).order_by(Team.name))).all()
    ]
    providers = []
    for p in cfg.providers:
        certs = []
        for pem in p.idp_certs:
            try:
                certs.append(CertInfo(**saml.describe_cert(pem)))
            except saml.SamlError:
                continue
        data = p.model_dump(exclude={"client_secret_enc"})
        providers.append(
            ProviderOut(
                **data,
                has_secret=bool(p.client_secret_enc),
                endpoints=Endpoints(
                    redirect_uri=ss.redirect_uri(base, p),
                    acs_url=ss.acs_url(base, p),
                    entity_id=ss.sp_entity_id(base, p),
                    metadata_url=f"{base}/api/auth/sso/{p.id}/metadata",
                    start_url=f"{base}/api/auth/sso/{p.id}/start",
                ),
                accounts=counts.get(p.id, 0),
                certs=certs,
            )
        )
    return ConfigOut(
        providers=providers,
        public_url=cfg.public_url,
        sso_first=cfg.sso_first,
        base_url=base,
        can_store_secret=secretbox.available(),
        local_admins=local_admins,
        teams=teams,
    )


def _audit_view(cfg: ss.Config) -> dict:
    return {
        "public_url": cfg.public_url,
        "sso_first": cfg.sso_first,
        "providers": [
            p.model_dump(mode="json", exclude={"client_secret_enc", "idp_certs", "ca_pem"}) for p in cfg.providers
        ],
    }


def _to_provider(body: ProviderIO, current: ss.Config) -> ss.Provider:
    old = ss.find(current, body.id, enabled_only=False)
    if body.client_secret:
        if not secretbox.available():
            raise HTTPException(409, "Clé de chiffrement des secrets absente : relancez l'installation pour la créer")
        enc = ss.encrypt_secret(body.client_secret)
    else:
        enc = old.client_secret_enc if old and old.kind == "oidc" else ""
    certs = []
    for pem in body.idp_certs:
        if not pem.strip():
            continue
        try:
            certs.append(saml.cert_pem(saml.load_cert(pem)))
        except saml.SamlError as exc:
            raise HTTPException(422, f"{body.label} : certificat du fournisseur illisible") from exc
    data = body.model_dump(exclude={"client_secret", "has_secret", "rules"})
    return ss.Provider(
        **{**data, "idp_certs": certs},
        client_secret_enc=enc,
        rules=[ss.GroupRule(**r.model_dump()) for r in body.rules],
    )


def _check_provider(p: ss.Provider) -> None:
    if p.kind == "oidc":
        if not p.issuer or not ss.secure_url(p.issuer):
            raise HTTPException(422, f"{p.label} : adresse de l'émetteur (issuer) en HTTPS attendue")
        if not p.client_id:
            raise HTTPException(422, f"{p.label} : identifiant client (client_id) attendu")
        if p.client_auth != "none" and not p.client_secret_enc:
            raise HTTPException(422, f"{p.label} : secret client attendu (ou choisissez un client public)")
    else:
        if not p.idp_sso_url or not ss.secure_url(p.idp_sso_url):
            raise HTTPException(422, f"{p.label} : adresse SSO du fournisseur en HTTPS attendue")
        if not p.idp_entity_id:
            raise HTTPException(422, f"{p.label} : identifiant (entityID) du fournisseur attendu")
        if not p.idp_certs:
            raise HTTPException(422, f"{p.label} : au moins un certificat de signature du fournisseur attendu")


@admin.get("", response_model=ConfigOut)
async def get_config(request: Request, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await _out(db, request, await ss.load(db))


@admin.put("", response_model=ConfigOut)
async def put_config(
    body: ConfigIn, request: Request, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    if body.public_url and not ss.secure_url(body.public_url):
        raise HTTPException(422, "Adresse publique en HTTPS attendue")
    ids = [p.id for p in body.providers]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Deux fournisseurs ont le même identifiant")
    current = await ss.load(db)
    providers = [_to_provider(p, current) for p in body.providers]
    for p in providers:
        if p.enabled:
            _check_provider(p)
    known_teams = set((await db.execute(select(Team.id))).scalars().all())
    for p in providers:
        for r in p.rules:
            if r.team_id is not None and r.team_id not in known_teams:
                raise HTTPException(422, f"{p.label} : équipe inconnue dans une règle de groupe")
    cfg = ss.Config(providers=providers, public_url=body.public_url.rstrip("/"), sso_first=body.sso_first)
    if cfg.sso_first and not any(p.enabled for p in providers):
        cfg.sso_first = False
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="sso_config",
        object_type="sso",
        before=_audit_view(current),
        after={**_audit_view(cfg), "secrets_changed": [p.id for p in body.providers if p.client_secret]},
    )
    await ss.save(db, cfg)
    oidc.clear_cache()
    await db.commit()
    return await _out(db, request, cfg)


class Step(BaseModel):
    label: str
    ok: bool
    detail: str = ""


class CheckOut(BaseModel):
    ok: bool
    steps: list[Step]


@admin.post("/check", response_model=CheckOut)
async def check(
    body: ProviderIO, request: Request, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Vérifie un fournisseur tel qu'il est saisi, même pas encore enregistré : découverte et clés
    pour OIDC, certificats et adresses pour SAML. Rien n'est envoyé au nom d'une personne."""
    p = _to_provider(body, await ss.load(db))
    steps: list[Step] = []
    if p.kind == "oidc":
        try:
            meta = await oidc.discover(p, fresh=True)
            steps.append(Step(label="Découverte", ok=True, detail=f"{p.issuer}/.well-known/openid-configuration"))
            algs = meta.get("id_token_signing_alg_values_supported") or []
            usable = [a for a in algs if a in oidc.ALGORITHMS]
            steps.append(
                Step(
                    label="Algorithmes de signature",
                    ok=bool(usable) or not algs,
                    detail=", ".join(algs) if algs else "non annoncés",
                )
            )
            found = await oidc.keys(p, meta, fresh=True)
            steps.append(Step(label="Clés publiques", ok=True, detail=f"{len(found)} clé(s) : {meta['jwks_uri']}"))
            methods = meta.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
            wanted = {"basic": "client_secret_basic", "post": "client_secret_post", "none": "none"}[p.client_auth]
            steps.append(
                Step(label="Authentification du client", ok=wanted in methods, detail=", ".join(map(str, methods)))
            )
            pkce = meta.get("code_challenge_methods_supported")
            steps.append(
                Step(
                    label="PKCE S256",
                    ok=pkce is None or "S256" in pkce,
                    detail=", ".join(pkce) if pkce else "non annoncé (souvent accepté quand même)",
                )
            )
            if p.use_userinfo:
                steps.append(
                    Step(
                        label="userinfo",
                        ok=bool(meta.get("userinfo_endpoint")),
                        detail=meta.get("userinfo_endpoint", ""),
                    )
                )
        except oidc.OidcError as exc:
            steps.append(Step(label="Fournisseur OIDC", ok=False, detail=str(exc)))
    else:
        steps.append(
            Step(
                label="Adresse SSO",
                ok=bool(p.idp_sso_url) and ss.secure_url(p.idp_sso_url),
                detail=p.idp_sso_url or "absente",
            )
        )
        steps.append(Step(label="Identifiant du fournisseur", ok=bool(p.idp_entity_id), detail=p.idp_entity_id))
        if not p.idp_certs:
            steps.append(Step(label="Certificat de signature", ok=False, detail="aucun"))
        for pem in p.idp_certs:
            info = saml.describe_cert(pem)
            steps.append(
                Step(
                    label="Certificat de signature",
                    ok=not info["expired"],
                    detail=f"{info['subject']}, valable jusqu'au {info['not_after'][:10]}",
                )
            )
    ok = all(s.ok for s in steps)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="sso_test",
        object_type="sso",
        after={"provider": p.id, "kind": "check", "ok": ok},
    )
    await db.commit()
    return CheckOut(ok=ok, steps=steps)


class MetadataIn(BaseModel):
    xml: str = Field(min_length=20, max_length=300_000)


class MetadataOut(BaseModel):
    entity_id: str
    sso_url: str
    certs: list[str]
    cert_info: list[CertInfo]


@admin.post("/metadata", response_model=MetadataOut)
async def read_metadata(body: MetadataIn, _: User = Depends(require_admin)):
    """Lit les métadonnées collées (ADFS, Entra ID, Keycloak…) pour remplir le formulaire SAML."""
    try:
        md = saml.parse_idp_metadata(body.xml)
    except saml.SamlError as exc:
        raise HTTPException(422, str(exc)) from exc
    return MetadataOut(
        entity_id=md.entity_id,
        sso_url=md.sso_url,
        certs=md.certs,
        cert_info=[CertInfo(**saml.describe_cert(c)) for c in md.certs],
    )


class TestStartOut(BaseModel):
    url: str


@admin.post("/{provider_id}/test", response_model=TestStartOut)
async def test_start(
    provider_id: str,
    request: Request,
    response: Response,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Essai complet avec un vrai compte : l'administrateur part chez le fournisseur et revient
    sur l'onglet SSO, qui montre ce qui a été reçu et ce qu'une connexion aurait fait. Aucun
    compte n'est créé ni modifié, aucune session n'est ouverte."""
    cfg, p = await _provider(db, provider_id, enabled_only=False)
    url, token = await _begin(db, request, p, cfg, "test", by=user.id)
    await db.commit()
    _set_cookie(response, FLOW_COOKIE, token, int(FLOW_TTL.total_seconds()), cross_site=True)
    return TestStartOut(url=url)


@admin.get("/test-result")
async def test_result(user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Dernier essai complet de cet administrateur, s'il date de moins d'un quart d'heure."""
    row = (
        await db.execute(
            select(SsoFlow)
            .where(SsoFlow.created_by == user.id, SsoFlow.purpose == "test", SsoFlow.result.is_not(None))
            .order_by(SsoFlow.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None or datetime.now(UTC) - _aware(row.created_at) > TEST_TTL:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun essai récent")
    return row.result
