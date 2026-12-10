import asyncio
import io
import secrets
from datetime import UTC, datetime, timedelta

import pyotp
import segno
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, bruteforce, custom, notify, passwords, secretbox
from ..config import get_settings
from ..db import get_db
from ..deps import (
    client_ip,
    current_session,
    current_user,
    current_user_any,
    current_user_enrolling,
    session_cookie_name,
)
from ..models import AuditLog, Passkey, User, UserSession
from ..radius import settings as rsettings
from ..schemas import LoginIn, LoginOut, MeOut, MfaCode, MfaSetupOut, PasswordChange, Reauth
from ..security import (
    expiry,
    hash_password,
    new_token,
    password_problems,
    seal_totp,
    token_digest,
    totp_is_sealed,
    totp_step,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])
GENERIC = "Identifiants invalides"


def too_many(seconds: int) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        bruteforce.wait_message(seconds),
        headers={"Retry-After": bruteforce.retry_after(seconds)},
    )


def user_agent(request: Request) -> str:
    return (request.headers.get("user-agent") or "")[:300]


# Tâches d'envoi des alertes (mail, Teams) : gardées en référence le temps qu'elles finissent.
_pending: set[asyncio.Task] = set()


def _send_later(outbox: notify.Outbox) -> None:
    if not outbox.items:
        return
    task = asyncio.get_running_loop().create_task(outbox.flush())
    _pending.add(task)
    task.add_done_callback(_pending.discard)


async def alert_admins(
    db: AsyncSession, *, what: str, value: str, ip: str | None, minutes: int | None, permanent: bool = False
) -> None:
    """Prévient les administrateurs d'un verrouillage (identifiant ou adresse IP), si le réglage le demande."""
    if not (await bruteforce.policy(db)).notify_admins:
        return
    admins = set(
        (
            await db.execute(
                select(User.id).where(User.is_admin.is_(True), User.is_active.is_(True), User.has_login.is_(True))
            )
        )
        .scalars()
        .all()
    )
    if not admins:
        return
    outbox = notify.Outbox()
    cfg = await outbox.config(db)
    at = datetime.now(UTC).strftime("%d/%m/%Y %H:%M UTC")

    def build(lang: str) -> notify.Message:
        en = lang == "en"
        if what == "ip":
            title = "IP address blocked" if en else "Adresse IP bloquée"
            body = (
                f"Address {value} was blocked for {minutes} min on {at} after too many failed sign-ins."
                if en
                else f"L'adresse {value} est bloquée {minutes} min depuis le {at} après trop d'échecs de connexion."
            )
        elif permanent:
            title = "Account locked until an administrator unlocks it" if en else "Compte verrouillé jusqu'à déblocage"
            body = (
                f"The sign-in name {value} was locked on {at} after repeated failures (last address: {ip or '?'}). "
                "Unlock it from Server > Security or Accounts once you know who it was."
                if en
                else f"L'identifiant {value} est verrouillé depuis le {at} après des échecs répétés "
                f"(dernière adresse : {ip or '?'}). Déverrouillez-le depuis Serveur > Sécurité ou Comptes "
                "une fois l'origine connue."
            )
        else:
            title = "Account locked" if en else "Compte verrouillé"
            body = (
                f"The sign-in name {value} is locked for {minutes} min since {at} after too many failures "
                f"(last address: {ip or '?'})."
                if en
                else f"L'identifiant {value} est bloqué {minutes} min depuis le {at} après trop d'échecs "
                f"(dernière adresse : {ip or '?'})."
            )
        return notify.Message(event="security", title=title, body=body, link=notify.link(cfg))

    await notify.emit(db, outbox, recipients=admins, actor_id=None, build=build)
    _send_later(outbox)


async def _failed(
    db: AsyncSession, request: Request, email: str, user: User | None, action: str, source: str = "local"
) -> None:
    """Inscrit un échec et, s'il déclenche un blocage, le note au journal d'audit et prévient les admins."""
    ip = client_ip(request)
    pol = await bruteforce.policy(db)
    was_ip_blocked = await bruteforce.ip_wait(db, ip, pol=pol) > 0
    await bruteforce.record(db, email, ip, "failed", agent=user_agent(request), source=source)
    await audit.record(
        db,
        user_id=user.id if user else None,
        ip=ip,
        action=action,
        object_type="login",
        object_id=user.id if user else None,
        after={"email": email},
    )
    permanent = await bruteforce.escalate(db, email, ip)
    email_wait = await bruteforce.email_wait(db, email, pol=pol)
    if email_wait:
        if user:
            user.locked_until = datetime.now(UTC) + timedelta(seconds=min(email_wait, 3650 * 86400))
        minutes = None if permanent else -(-email_wait // 60)
        await audit.record(
            db,
            user_id=user.id if user else None,
            ip=ip,
            action="account_locked" if permanent else "login_locked",
            object_type="login",
            after={"email": email, "minutes": minutes} if not permanent else {"email": email, "permanent": True},
        )
        await alert_admins(db, what="email", value=email, ip=ip, minutes=minutes, permanent=permanent)
    if not was_ip_blocked and await bruteforce.ip_wait(db, ip, pol=pol):
        await audit.record(db, user_id=None, ip=ip, action="ip_blocked", object_type="login", after={"ip": ip})
        await alert_admins(db, what="ip", value=ip or "?", ip=ip, minutes=pol.ip_lock_minutes)


class RadiusUnavailable(HTTPException):
    def __init__(self) -> None:
        super().__init__(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Le serveur d'authentification du domaine ne répond pas. Les comptes locaux restent utilisables.",
        )


async def _radius_check(
    db: AsyncSession, request: Request, body: LoginIn, email: str, user: User | None
) -> tuple[User | None, bool, str]:
    """Connexion d'un compte du domaine. Renvoie (compte, accepté, raison du refus pour le journal).

    Un Access-Challenge (second facteur demandé par le serveur) part tout de suite au navigateur
    sous forme de réponse 401 avec un jeton : ce n'est pas un échec. Un serveur muet donne une
    503, sans compter d'échec : la personne n'y est pour rien.
    """
    cfg = await rsettings.load(db)
    ip = client_ip(request)
    if not cfg.enabled or not cfg.servers:
        return user, False, "radius_disabled"
    if user is not None and (not user.is_active or not user.has_login):
        return user, False, "inactive"
    state, idx = b"", 0
    if body.challenge:
        found = rsettings.read_challenge(body.challenge, email)
        if found is None:
            return user, False, "challenge_expired"
        state, idx = found
    result = await rsettings.authenticate(cfg, email, body.password, ip, state=state, server_index=idx)
    if result.outcome == "challenge":
        await audit.record(
            db,
            user_id=user.id if user else None,
            ip=ip,
            action="radius_challenge",
            object_type="login",
            after={"email": email, "server": result.server},
        )
        await db.commit()
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"radius_challenge": rsettings.challenge_token(email, result), "prompt": result.message[:300]},
        )
    if result.outcome in ("timeout", "error"):
        await audit.record(
            db,
            user_id=user.id if user else None,
            ip=ip,
            action="radius_unreachable",
            object_type="login",
            after={"email": email, "error": result.message, "servers": result.tried},
        )
        await db.commit()
        raise RadiusUnavailable()
    if not result.ok:
        return user, False, "radius_reject"
    found_groups = rsettings.groups(cfg, result)
    if not rsettings.allowed(cfg, found_groups):
        return user, False, "radius_group"
    if user is None:
        if not cfg.auto_create:
            return None, False, "radius_unknown"
        user = User(
            email=email,
            display_name=email.split("@")[0][:120] or email,
            auth_source="radius",
            password_hash=None,
            is_admin=cfg.default_admin,
            must_enroll_mfa=cfg.require_app_totp,
        )
        db.add(user)
        await db.flush()
        await audit.record(
            db,
            user_id=user.id,
            ip=ip,
            action="user_create",
            object_type="user",
            object_id=user.id,
            after={"email": email, "source": "radius", "is_admin": user.is_admin},
        )
    elif cfg.require_app_totp and not user.mfa_secret:
        user.must_enroll_mfa = True
    as_admin = rsettings.admin_from_groups(cfg, found_groups)
    if as_admin is not None and as_admin != user.is_admin:
        await audit.record(
            db,
            user_id=user.id,
            ip=ip,
            action="radius_role",
            object_type="user",
            object_id=user.id,
            before={"is_admin": user.is_admin},
            after={"is_admin": as_admin, "groups": found_groups[:10]},
        )
        user.is_admin = as_admin
    return user, True, ""


NEW_IP_DAYS = 90


async def _new_ip_alert(db: AsyncSession, outbox: notify.Outbox, user: User, ip: str | None, agent: str) -> None:
    """Connexion depuis une adresse jamais vue pour ce compte ces 90 derniers jours : la personne
    est prévenue (cloche, et mail ou Teams selon ses réglages) et l'événement est journalisé.

    Rien pour la toute première connexion d'un compte : il n'y a pas encore d'adresse habituelle.
    """
    if not ip:
        return
    since = datetime.now(UTC) - timedelta(days=NEW_IP_DAYS)
    base = select(AuditLog.id).where(AuditLog.user_id == user.id, AuditLog.action == "login", AuditLog.at >= since)
    if (await db.execute(base.limit(1))).first() is None:
        return
    if (await db.execute(base.where(AuditLog.ip == ip).limit(1))).first() is not None:
        return
    await audit.record(
        db,
        user_id=user.id,
        ip=ip,
        action="login_new_ip",
        object_type="user",
        object_id=user.id,
        after={"ip": ip, "browser": agent[:120]},
    )
    cfg = await outbox.config(db)
    at = datetime.now(UTC).strftime("%d/%m/%Y %H:%M UTC")

    def build(lang: str) -> notify.Message:
        if lang == "en":
            title = "New sign-in to your account"
            body = (
                f"Your account signed in from {ip} on {at} ({agent[:120] or 'unknown browser'}). "
                "If it was not you, change your password now and close your other sessions from My account."
            )
        else:
            title = "Nouvelle connexion à votre compte"
            body = (
                f"Votre compte s'est connecté depuis l'adresse {ip} le {at} ({agent[:120] or 'navigateur inconnu'}). "
                "Si ce n'était pas vous, changez votre mot de passe tout de suite et fermez vos autres sessions "
                "depuis Mon compte."
            )
        return notify.Message(event="security", title=title, body=body, link=notify.link(cfg))

    await notify.emit(db, outbox, recipients={user.id}, actor_id=None, build=build)


async def _has_passkey(db: AsyncSession, user_id) -> bool:
    return (await db.execute(select(Passkey.id).where(Passkey.user_id == user_id).limit(1))).first() is not None


async def _account_policy(db: AsyncSession) -> custom.AccountSecurity:
    return await custom.load(db, "account_security")


def mfa_imposed(policy: custom.AccountSecurity, user: User) -> bool:
    return policy.mfa_everyone or (policy.mfa_admins and user.is_admin)


@router.post("/login", response_model=LoginOut)
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    cfg = get_settings()
    ip = client_ip(request)
    email = bruteforce.normalize(body.email)
    await bruteforce.prune(db)

    # Bloqué : on refuse sans même vérifier le mot de passe, avec la même réponse
    # que le compte existe ou non. Pour un compte du domaine, la demande ne part donc pas
    # vers RADIUS : un attaquant ne peut pas verrouiller le compte AD depuis l'application.
    wait = await bruteforce.wait(db, email, ip)
    if wait:
        await bruteforce.record(db, email, ip, "blocked", agent=user_agent(request), source="local")
        await db.commit()
        raise too_many(wait)

    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    now = datetime.now(UTC)
    radius = rsettings.routes_to_radius(await rsettings.load(db), email, user)
    if radius:
        user, ok, _reason = await _radius_check(db, request, body, email, user)
    else:
        ok = verify_password(body.password, user.password_hash if user else None)
    step = None
    if ok and user and user.mfa_secret:
        step = totp_step(user.mfa_secret, body.otp, user.mfa_last_step)
        ok = step is not None

    if not ok or not user or not user.is_active or not user.has_login:
        await _failed(db, request, email, user, "login_failed", "radius" if radius else "local")
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC)

    policy = await _account_policy(db)
    if policy.passkeys and policy.passkey_admins_only and user.is_admin and await _has_passkey(db, user.id):
        # Administrateur équipé d'une clé d'accès : le mot de passe seul ne suffit plus, même
        # juste (il a pu être hameçonné). Le brise-glace root reste le recours.
        await audit.record(
            db,
            user_id=user.id,
            ip=ip,
            action="login_refused",
            object_type="user",
            object_id=user.id,
            after={"reason": "passkey_required"},
        )
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, {"code": "passkey_required"})
    await bruteforce.record(db, email, ip, "ok", agent=user_agent(request), source="radius" if radius else "local")
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    if step is not None:
        user.mfa_last_step = step
    # Secret TOTP enregistré avant le chiffrement en base : chiffré au passage.
    if user.mfa_secret and not totp_is_sealed(user.mfa_secret) and secretbox.available():
        user.mfa_secret = seal_totp(user.mfa_secret)
    if mfa_imposed(policy, user) and not user.mfa_secret:
        user.must_enroll_mfa = True
    agent = (request.headers.get("user-agent") or "")[:300]
    outbox = notify.Outbox()
    if policy.alert_new_ip:
        await _new_ip_alert(db, outbox, user, ip, agent)
    # Sessions expirées effacées, et pas plus de max_sessions_per_user sessions ouvertes par compte.
    await db.execute(delete(UserSession).where(UserSession.expires_at < now))
    open_sessions = (
        (
            await db.execute(
                select(UserSession.token_hash)
                .where(UserSession.user_id == user.id)
                .order_by(UserSession.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    extra = open_sessions[max(cfg.max_sessions_per_user - 1, 0) :]
    if extra:
        await db.execute(delete(UserSession).where(UserSession.token_hash.in_(extra)))

    token, digest = new_token()
    csrf = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            token_hash=digest,
            user_id=user.id,
            csrf_token=csrf,
            expires_at=expiry(cfg.session_ttl_hours),
            last_seen_at=now,
            ip=ip,
            user_agent=agent or None,
            auth_at=now,
            auth_method="radius" if radius else "password",
        )
    )
    await audit.record(
        db,
        user_id=user.id,
        ip=ip,
        action="login",
        object_type="user",
        object_id=user.id,
        after={"source": "radius"} if radius else None,
    )
    await db.commit()
    background.add_task(outbox.flush)

    response.set_cookie(
        session_cookie_name(),
        token,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="strict",
        max_age=cfg.session_ttl_hours * 3600,
        path="/",
    )
    return LoginOut(user=MeOut.model_validate(user), csrf_token=csrf)


@router.post("/logout", status_code=204)
async def logout(response: Response, sess: UserSession = Depends(current_session), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(UserSession).where(UserSession.token_hash == sess.token_hash))
    await db.commit()
    response.delete_cookie(session_cookie_name(), path="/", secure=get_settings().cookie_secure, httponly=True)


@router.get("/me", response_model=LoginOut)
async def me(sess: UserSession = Depends(current_session), user: User = Depends(current_user_any)):
    return LoginOut(user=MeOut.model_validate(user), csrf_token=sess.csrf_token)


async def _radius_reauth(db: AsyncSession, request: Request, user: User, password: str) -> bool:
    """Ressaisie du mot de passe d'un compte du domaine : vérifiée auprès du serveur RADIUS."""
    cfg = await rsettings.load(db)
    if not cfg.enabled:
        return False
    result = await rsettings.authenticate(cfg, user.email or "", password, client_ip(request))
    if result.outcome in ("timeout", "error"):
        raise RadiusUnavailable()
    if result.outcome == "challenge":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Le serveur du domaine demande un second facteur : cette vérification n'est pas possible ici",
        )
    return result.ok and rsettings.allowed(cfg, rsettings.groups(cfg, result))


SSO_REAUTH_MINUTES = 10


def sso_recent(sess: UserSession | None) -> bool:
    """Session SSO authentifiée auprès du fournisseur depuis moins de dix minutes. Liée à la
    session et non au compte : une autre session du même compte (volée, oubliée) n'en profite pas."""
    last = sess.auth_at if sess is not None and sess.auth_method == "sso" else None
    if last is None:
        return False
    last = last if last.tzinfo else last.replace(tzinfo=UTC)
    return datetime.now(UTC) - last < timedelta(minutes=SSO_REAUTH_MINUTES)


async def _request_session(db: AsyncSession, request: Request) -> UserSession | None:
    token = request.cookies.get(session_cookie_name())
    if not token or len(token) > 128:
        return None
    return await db.get(UserSession, token_digest(token))


async def reauthenticate(db: AsyncSession, request: Request, user: User, password: str, otp: str | None) -> None:
    """Vérifie de nouveau l'identité avant une action sensible (changement de mot de passe,
    TOTP, export de clé privée). Les échecs comptent comme des échecs de connexion : trop
    d'erreurs bloquent le compte et ferment toutes ses sessions."""
    email = bruteforce.normalize(user.email or "")
    ip = client_ip(request)
    wait = await bruteforce.wait(db, email, ip)
    if wait:
        raise too_many(wait)
    sess = await _request_session(db, request)
    if sess is not None and sess.user_id != user.id:
        sess = None
    if user.auth_source == "radius":
        ok = await _radius_reauth(db, request, user, password)
    elif user.auth_source == "sso":
        # Pas de mot de passe ici : une connexion SSO récente tient lieu de vérification.
        if not sso_recent(sess):
            raise HTTPException(status.HTTP_409_CONFLICT, "sso_reauth_required")
        ok = True
    else:
        ok = verify_password(password, user.password_hash)
    step = None
    if ok and user.mfa_secret:
        step = totp_step(user.mfa_secret, otp, user.mfa_last_step)
        ok = step is not None
    if not ok:
        await _failed(db, request, email, user, "reauth_failed", "reauth")
        if await bruteforce.email_wait(db, email):
            await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
        await db.commit()
        msg = "Mot de passe ou code TOTP incorrect" if user.mfa_secret else "Mot de passe incorrect"
        raise HTTPException(status.HTTP_400_BAD_REQUEST, msg)
    if step is not None:
        user.mfa_last_step = step
    if sess is not None and user.auth_source != "sso":
        # Identité vérifiée de nouveau : le mode administrateur renforcé repart pour dix minutes.
        sess.auth_at = datetime.now(UTC)


@router.post("/reauth", status_code=204)
async def reauth(
    body: Reauth,
    request: Request,
    _: UserSession = Depends(current_session),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Ressaisie du mot de passe (et du code TOTP) demandée par l'interface avant une modification
    sensible (réponse 403 « reauth_required »)."""
    await reauthenticate(db, request, user, body.password, body.otp)
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="reauth", object_type="user", object_id=user.id
    )
    await db.commit()


@router.post("/password", response_model=LoginOut)
async def change_password(
    body: PasswordChange,
    request: Request,
    sess: UserSession = Depends(current_session),
    db: AsyncSession = Depends(get_db),
):
    """Changement par l'utilisateur lui-même. Obligatoire après un mot de passe provisoire."""
    user = await db.get(User, sess.user_id)
    if user.auth_source == "radius":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Le mot de passe d'un compte du domaine se change dans l'annuaire, pas ici"
        )
    if user.auth_source == "sso":
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Un compte SSO n'a pas de mot de passe ici : il se connecte par son fournisseur"
        )
    email = bruteforce.normalize(user.email or "")
    wait = await bruteforce.wait(db, email, client_ip(request))
    if wait:
        raise too_many(wait)
    if not verify_password(body.current_password, user.password_hash):
        await _failed(db, request, email, user, "reauth_failed", "reauth")
        if await bruteforce.email_wait(db, email):
            await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
        await db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mot de passe actuel incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(422, {"problems": ["différent du mot de passe actuel"]})
    policy = await _account_policy(db)
    problems = password_problems(
        body.new_password, user.email, min_length=policy.min_length, banned_words=tuple(policy.banned_words)
    )
    if not problems and policy.hibp_online:
        seen = await asyncio.to_thread(passwords.pwned_count, body.new_password)
        if seen:
            problems.append(f"connu des attaquants : vu {seen} fois dans des fuites de données (Have I Been Pwned)")
    if problems:
        raise HTTPException(422, {"problems": problems})

    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.password_changed_at = datetime.now(UTC)
    # Les autres sessions de ce compte sont fermées, celle-ci est conservée.
    await db.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.token_hash != sess.token_hash)
    )
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="password_change", object_type="user", object_id=user.id
    )
    await db.commit()
    return LoginOut(user=MeOut.model_validate(user), csrf_token=sess.csrf_token)


# --- Double authentification (TOTP) ------------------------------------------------------


@router.post("/mfa/setup", response_model=MfaSetupOut)
async def mfa_setup(
    body: Reauth, request: Request, user: User = Depends(current_user_enrolling), db: AsyncSession = Depends(get_db)
):
    """Prépare un nouveau secret TOTP. Il n'est actif qu'après confirmation par un premier code."""
    if user.mfa_secret:
        raise HTTPException(status.HTTP_409_CONFLICT, "La double authentification est déjà active")
    await reauthenticate(db, request, user, body.password, None)
    secret = pyotp.random_base32(32)
    user.mfa_pending = seal_totp(secret)
    await db.commit()
    issuer = "Mind Mapper"
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email or "", issuer_name=issuer)
    buf = io.BytesIO()
    segno.make(uri, error="m").save(
        buf, kind="svg", scale=5, border=2, dark="#000000", light="#ffffff", xmldecl=False, svgns=True
    )
    return MfaSetupOut(secret=secret, uri=uri, qr_svg=buf.getvalue().decode())


@router.post("/mfa/enable", response_model=MeOut)
async def mfa_enable(
    body: MfaCode, request: Request, user: User = Depends(current_user_enrolling), db: AsyncSession = Depends(get_db)
):
    if not user.mfa_pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "Commencez par générer un secret")
    step = totp_step(user.mfa_pending, body.otp, None)
    if step is None:
        await _failed(db, request, bruteforce.normalize(user.email or ""), user, "mfa_enable_failed", "totp")
        await db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code incorrect : vérifiez l'heure de votre téléphone")
    user.mfa_secret, user.mfa_pending, user.mfa_last_step = user.mfa_pending, None, step
    user.must_enroll_mfa = False
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="mfa_enable", object_type="user", object_id=user.id
    )
    await db.commit()
    return user


@router.post("/mfa/disable", response_model=MeOut)
async def mfa_disable(
    body: Reauth, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    if not user.mfa_secret:
        raise HTTPException(status.HTTP_409_CONFLICT, "La double authentification n'est pas active")
    await reauthenticate(db, request, user, body.password, body.otp)
    user.mfa_secret, user.mfa_pending, user.mfa_last_step = None, None, None
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="mfa_disable", object_type="user", object_id=user.id
    )
    await db.commit()
    return user


# --- Mes sessions --------------------------------------------------------------------------


class SessionOut(BaseModel):
    id: str
    current: bool
    ip: str | None
    user_agent: str | None
    created_at: datetime
    last_seen_at: datetime | None
    expires_at: datetime


def _sid(token_hash: str) -> str:
    """Identifiant public d'une session : début de l'empreinte du jeton, jamais le jeton."""
    return token_hash[:16]


@router.get("/sessions", response_model=list[SessionOut])
async def my_sessions(
    sess: UserSession = Depends(current_session),
    user: User = Depends(current_user_enrolling),
    db: AsyncSession = Depends(get_db),
):
    """Sessions ouvertes du compte, la plus récente d'abord : adresse, navigateur, dernière activité."""
    rows = (
        (
            await db.execute(
                select(UserSession)
                .where(
                    UserSession.user_id == user.id,
                    UserSession.expires_at > datetime.now(UTC),
                    # Ancien jeton d'une session renouvelée : c'est la même session, pas une autre
                    UserSession.replaced_at.is_(None),
                )
                .order_by(UserSession.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [
        SessionOut(
            id=_sid(r.token_hash),
            current=r.token_hash == sess.token_hash,
            ip=r.ip,
            user_agent=r.user_agent,
            created_at=r.auth_at or r.created_at,
            last_seen_at=r.last_seen_at,
            expires_at=r.expires_at,
        )
        for r in rows
    ]


@router.delete("/sessions/{session_id}", status_code=204)
async def close_session(
    session_id: str,
    request: Request,
    sess: UserSession = Depends(current_session),
    user: User = Depends(current_user_enrolling),
    db: AsyncSession = Depends(get_db),
):
    """Ferme une autre session du compte (appareil perdu, poste partagé). « others » les ferme toutes."""
    q = delete(UserSession).where(UserSession.user_id == user.id, UserSession.token_hash != sess.token_hash)
    if session_id != "others":
        if len(session_id) != 16 or not all(c in "0123456789abcdef" for c in session_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Session introuvable")
        q = q.where(UserSession.token_hash.startswith(session_id))
    res = await db.execute(q)
    if session_id != "others" and not res.rowcount:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session introuvable")
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="sessions_closed",
        object_type="user",
        object_id=user.id,
        after={"count": res.rowcount or 0},
    )
    await db.commit()
