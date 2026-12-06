"""Réglages du serveur réservés aux administrateurs : certificat et port HTTPS."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, tls
from ..config import get_settings
from ..db import get_db
from ..deps import client_ip, require_admin
from ..models import User

router = APIRouter(prefix="/admin/tls", tags=["admin"])
port_router = APIRouter(prefix="/admin/server", tags=["admin"])


class CertOut(BaseModel):
    subject: str
    issuer: str
    names: list[str]
    not_before: datetime
    not_after: datetime
    self_signed: bool


class LastResult(BaseModel):
    ok: bool
    message: str
    at: str | None = None


class TlsStatus(BaseModel):
    domain: str
    port: int
    url: str
    mode: str  # internal ou custom
    certificate: CertOut | None
    pending: bool
    last_result: LastResult | None


class PortChange(BaseModel):
    port: int = Field(ge=1, le=65535)


class TlsUpload(BaseModel):
    certificate: str = Field(min_length=1, max_length=tls.MAX_PEM)
    private_key: str = Field(min_length=1, max_length=tls.MAX_PEM)
    chain: str = Field(default="", max_length=tls.MAX_PEM)


def _status() -> TlsStatus:
    cfg = get_settings()
    st = tls.status(cfg.tls_state_dir)
    cert = st["certificate"]
    return TlsStatus(
        domain=cfg.domain,
        port=cfg.public_port,
        url=tls.public_url(cfg.domain, cfg.public_port),
        mode=st["mode"],
        certificate=CertOut(**cert.__dict__) if cert else None,
        pending=st["pending"],
        last_result=st["last_result"],
    )


def _ensure_free() -> None:
    if tls.status(get_settings().tls_state_dir)["pending"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Un changement de réglage du serveur est déjà en cours")


@router.get("", response_model=TlsStatus)
async def get_tls(_: User = Depends(require_admin)):
    return _status()


@router.post("", response_model=TlsStatus, status_code=202)
async def upload_tls(
    body: TlsUpload, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    cfg = get_settings()
    checked = tls.check_bundle(body.certificate, body.private_key, body.chain, cfg.domain)
    if checked.problems:
        raise HTTPException(422, {"problems": checked.problems})
    _ensure_free()
    try:
        tls.submit(cfg.tls_state_dir, "custom", checked.fullchain, checked.key, by=admin.email)
    except OSError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Dossier des certificats inaccessible") from exc
    info = checked.info
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="tls_custom",
        object_type="server",
        after={"subject": info.subject, "issuer": info.issuer, "not_after": info.not_after.isoformat()},
    )
    await db.commit()
    return _status()


@router.delete("", response_model=TlsStatus, status_code=202)
async def reset_tls(request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    cfg = get_settings()
    _ensure_free()
    try:
        tls.submit(cfg.tls_state_dir, "internal", by=admin.email)
    except OSError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Dossier des certificats inaccessible") from exc
    await audit.record(db, user_id=admin.id, ip=client_ip(request), action="tls_internal", object_type="server")
    await db.commit()
    return _status()


@port_router.post("/port", response_model=TlsStatus, status_code=202)
async def change_port(
    body: PortChange, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Le service root vérifie que le port est libre, reconfigure le proxy, SELinux et le pare-feu,
    contrôle que le nouveau port répond, et revient à l'ancien sinon."""
    cfg = get_settings()
    problems = tls.port_problems(body.port, cfg.public_port, cfg.api_port)
    if problems:
        raise HTTPException(422, {"problems": problems})
    _ensure_free()
    try:
        tls.submit(cfg.tls_state_dir, "port", by=admin.email or "", port=body.port)
    except OSError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Dossier d'échange inaccessible") from exc
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="https_port",
        object_type="server",
        before={"port": cfg.public_port},
        after={"port": body.port},
    )
    await db.commit()
    return _status()
