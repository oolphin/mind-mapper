"""Réglages du serveur réservés aux administrateurs : certificat et port HTTPS.

Import (PEM ou PFX), export de la partie publique, export de la clé privée en PFX chiffré
après ressaisie du mot de passe. Toutes ces actions sont inscrites au journal d'audit.
"""

import base64
import binascii
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, tls
from ..config import get_settings
from ..db import get_db
from ..deps import client_ip, require_admin, sudo
from ..models import User
from ..schemas import Reauth
from .auth import reauthenticate

router = APIRouter(prefix="/admin/tls", tags=["admin"])
port_router = APIRouter(prefix="/admin/server", tags=["admin"], dependencies=[Depends(sudo)])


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
    chain: list[CertOut] = []
    pending: bool
    last_result: LastResult | None


class PortChange(BaseModel):
    port: int = Field(ge=1, le=65535)


class TlsUpload(BaseModel):
    """Soit certificat + clé (+ chaîne) en PEM, soit un fichier PFX/P12 encodé en base64."""

    certificate: str = Field(default="", max_length=tls.MAX_PEM)
    private_key: str = Field(default="", max_length=tls.MAX_PEM)
    chain: str = Field(default="", max_length=tls.MAX_PEM)
    key_password: str = Field(default="", max_length=256)
    pfx: str = Field(default="", max_length=tls.MAX_PFX * 4 // 3 + 4)
    pfx_password: str = Field(default="", max_length=256)

    @model_validator(mode="after")
    def _one_format(self):
        if self.pfx and (self.certificate or self.private_key):
            raise ValueError("fournissez soit un fichier PFX, soit le certificat et la clé en PEM")
        if not self.pfx and not (self.certificate and self.private_key):
            raise ValueError("le certificat et la clé privée sont nécessaires")
        return self


class KeyExport(Reauth):
    passphrase: str = Field(min_length=1, max_length=128)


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
        chain=[CertOut(**c.__dict__) for c in st["chain"]],
        pending=st["pending"],
        last_result=st["last_result"],
    )


def _ensure_free() -> None:
    if tls.status(get_settings().tls_state_dir)["pending"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Un changement de réglage du serveur est déjà en cours")


@router.get("", response_model=TlsStatus)
async def get_tls(_: User = Depends(require_admin)):
    return _status()


@router.post("", response_model=TlsStatus, status_code=202, dependencies=[Depends(sudo)])
async def upload_tls(
    body: TlsUpload, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    cfg = get_settings()
    if body.pfx:
        try:
            data = base64.b64decode(body.pfx, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, {"problems": ["fichier PFX mal transmis (base64 attendu)"]}) from None
        checked = tls.check_pfx(data, body.pfx_password, cfg.domain)
    else:
        checked = tls.check_bundle(
            body.certificate, body.private_key, body.chain, cfg.domain, key_password=body.key_password or None
        )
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
        after={
            "subject": info.subject,
            "issuer": info.issuer,
            "not_after": info.not_after.isoformat(),
            "format": "pfx" if body.pfx else "pem",
        },
    )
    await db.commit()
    return _status()


@router.delete("", response_model=TlsStatus, status_code=202, dependencies=[Depends(sudo)])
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


# --- Export -------------------------------------------------------------------------------

_FILENAMES = {"cert": "certificat.pem", "chain": "chaine.pem", "fullchain": "certificat-et-chaine.pem"}


@router.get("/export/{part}")
async def export_public(
    part: Literal["cert", "chain", "fullchain"],
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Partie publique du certificat déposé. La clé privée n'est jamais servie ici."""
    pem = tls.public_export(get_settings().tls_state_dir, part)
    if pem is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rien à exporter : aucun certificat déposé, ou pas de chaîne")
    await audit.record(
        db, user_id=admin.id, ip=client_ip(request), action="tls_export", object_type="server", after={"part": part}
    )
    await db.commit()
    return Response(
        pem,
        media_type="application/x-pem-file",
        headers={"Content-Disposition": f'attachment; filename="{_FILENAMES[part]}"'},
    )


@router.post("/export-key", status_code=202)
async def request_key_export(
    body: KeyExport, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Demande l'export de la clé privée. Exige le mot de passe de l'administrateur (et son code
    TOTP s'il l'a activé) et un mot de passe pour chiffrer le fichier PFX produit."""
    cfg = get_settings()
    await reauthenticate(db, request, admin, body.password, body.otp)
    problems = tls.passphrase_problems(body.passphrase)
    if problems:
        await db.commit()
        raise HTTPException(422, {"problems": problems})
    if tls.status(cfg.tls_state_dir)["mode"] != "custom":
        await db.commit()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Seule la clé d'un certificat déposé peut être exportée, pas celle du certificat interne",
        )
    _ensure_free()
    try:
        tls.request_key_export(cfg.tls_state_dir, body.passphrase, admin.email or "")
    except OSError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Dossier des certificats inaccessible") from exc
    await audit.record(
        db, user_id=admin.id, ip=client_ip(request), action="tls_key_export_request", object_type="server"
    )
    await db.commit()
    return {"state": "pending"}


@router.get("/export-key")
async def fetch_key_export(request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Récupère le PFX préparé par le service système. Il n'est servi qu'une fois, à
    l'administrateur qui l'a demandé, et dans les 5 minutes."""
    cfg = get_settings()
    state, data = tls.take_key_export(cfg.tls_state_dir, admin.email or "")
    if state == "ready":
        await audit.record(db, user_id=admin.id, ip=client_ip(request), action="tls_key_exported", object_type="server")
        await db.commit()
        name = (cfg.domain or "mind-mapper").replace("/", "_")
        return Response(
            data,
            media_type="application/x-pkcs12",
            headers={"Content-Disposition": f'attachment; filename="{name}.pfx"'},
        )
    if state == "failed":
        last = tls.status(cfg.tls_state_dir)["last_result"] or {}
        raise HTTPException(status.HTTP_409_CONFLICT, last.get("message") or "L'export a échoué")
    return JSONResponse({"state": state}, status_code=202 if state == "pending" else 404)
