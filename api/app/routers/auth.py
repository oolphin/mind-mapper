import secrets
from datetime import UTC, datetime, timedelta

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..config import get_settings
from ..db import get_db
from ..deps import _aware, client_ip, current_session, current_user_any
from ..models import User, UserSession
from ..schemas import LoginIn, LoginOut, MeOut, PasswordChange
from ..security import expiry, hash_password, new_token, password_problems, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
GENERIC = "Identifiants invalides"


@router.post("/login", response_model=LoginOut)
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    cfg = get_settings()
    user = (await db.execute(select(User).where(User.email == body.email.lower()))).scalar_one_or_none()
    now = datetime.now(UTC)

    if user and user.locked_until and _aware(user.locked_until) > now:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Compte temporairement verrouillé")

    ok = verify_password(body.password, user.password_hash if user else None)
    if ok and user and user.mfa_secret:
        ok = bool(body.otp) and pyotp.TOTP(user.mfa_secret).verify(body.otp, valid_window=1)

    if not ok or not user or not user.is_active or not user.has_login:
        if user:
            user.failed_logins += 1
            if user.failed_logins >= cfg.login_max_failures:
                user.locked_until = now + timedelta(minutes=cfg.login_lock_minutes)
                user.failed_logins = 0
            await audit.record(
                db, user_id=user.id, ip=client_ip(request), action="login_failed", object_type="user", object_id=user.id
            )
            await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC)

    user.failed_logins = 0
    user.last_login_at = now
    token, digest = new_token()
    csrf = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            token_hash=digest,
            user_id=user.id,
            csrf_token=csrf,
            expires_at=expiry(cfg.session_ttl_hours),
            ip=client_ip(request),
        )
    )
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="login", object_type="user", object_id=user.id
    )
    await db.commit()

    response.set_cookie(
        cfg.session_cookie,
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
    response.delete_cookie(get_settings().session_cookie, path="/")


@router.get("/me", response_model=LoginOut)
async def me(sess: UserSession = Depends(current_session), user: User = Depends(current_user_any)):
    return LoginOut(user=MeOut.model_validate(user), csrf_token=sess.csrf_token)


@router.post("/password", response_model=LoginOut)
async def change_password(
    body: PasswordChange,
    request: Request,
    sess: UserSession = Depends(current_session),
    db: AsyncSession = Depends(get_db),
):
    """Changement par l'utilisateur lui-même. Obligatoire après un mot de passe provisoire."""
    user = await db.get(User, sess.user_id)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Mot de passe actuel incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(422, {"problems": ["différent du mot de passe actuel"]})
    problems = password_problems(body.new_password, user.email)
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
