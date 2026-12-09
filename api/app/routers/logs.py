"""Onglet administrateur « Journaux » : lecture, filtres, export, conservation et envoi syslog / SIEM."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom, logs
from ..db import get_db
from ..deps import client_ip, require_admin
from ..models import AuditLog, User
from .auth import reauthenticate
from .security import EVENTS

router = APIRouter(prefix="/admin/logs", tags=["admin"])

Source = Literal["audit", "logins", "security", "errors", "system"]


class Entry(BaseModel):
    id: int | str
    at: datetime
    level: str
    event: str
    who: str | None
    ip: str | None
    agent: str | None
    message: str
    detail: dict | list | str | None


class Page(BaseModel):
    entries: list[Entry]
    # Plus ancien identifiant de la page, à renvoyer dans before_id pour la suite (vide : fin)
    next_before: int | None


class Summary(BaseModel):
    last_24h: dict[str, int]
    actions: list[str]
    settings: custom.Logs
    system_sources: list[str]


class SettingsIn(BaseModel):
    logs: custom.Logs
    password: str = Field(min_length=1, max_length=256)
    otp: str | None = Field(default=None, max_length=12)


class TestOut(BaseModel):
    ok: bool
    message: str


def _filters(
    since: datetime | None = None,
    until: datetime | None = None,
    q: str = Query("", max_length=200),
    who: str = Query("", max_length=254),
    ip: str = Query("", max_length=45),
    event: str = Query("", max_length=64),
    level: Literal["", "info", "warning", "error"] = "",
    before_id: int | None = Query(None, ge=1),
) -> logs.Filters:
    return logs.Filters(since=since, until=until, q=q, who=who, ip=ip, event=event, level=level, before_id=before_id)


async def _entries(db: AsyncSession, source: str, f: logs.Filters, limit: int, unit: str, lines: int) -> list[dict]:
    if source == "system":
        try:
            entries = await logs.system(unit, lines=lines, since=f.since, level=f.level)
        except logs.SystemUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        if f.q:
            needle = f.q.lower()
            entries = [e for e in entries if needle in e["message"].lower() or needle in e["event"].lower()]
        if f.until:
            entries = [e for e in entries if e["at"] <= f.until]
        return entries
    return await logs.query(db, source, f, limit, EVENTS)


@router.get("/summary", response_model=Summary)
async def summary(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    actions = (await db.execute(select(AuditLog.action).distinct().order_by(AuditLog.action))).scalars().all()
    return Summary(
        last_24h=await logs.counts(db, datetime.now(UTC) - timedelta(hours=24)),
        actions=list(actions),
        settings=await custom.load(db, "logs"),
        system_sources=list(logs.SYSTEM_SOURCES),
    )


@router.put("/settings", response_model=custom.Logs)
async def save_settings(
    body: SettingsIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Conservation et syslog. Ressaisie : raccourcir la conservation efface des traces."""
    await reauthenticate(db, request, admin, body.password, body.otp)
    before = await custom.load(db, "logs")
    await custom.save(db, "logs", body.logs)
    if before.syslog != body.logs.syslog:
        await logs.reset_cursors(db)
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="logs_settings",
        object_type="server",
        before=before.model_dump(exclude={"syslog": {"ca_pem"}}),
        after=body.logs.model_dump(exclude={"syslog": {"ca_pem"}}),
    )
    await db.commit()
    return body.logs


@router.post("/syslog/test", response_model=TestOut)
async def syslog_test(
    body: custom.Syslog, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    """Envoie un message de test avec les réglages saisis (enregistrés ou non)."""
    if not body.host:
        raise HTTPException(422, "Indiquez le serveur syslog")
    entry = {
        "at": datetime.now(UTC),
        "level": "info",
        "event": "syslog_test",
        "who": admin.email,
        "ip": client_ip(request),
        "agent": None,
        "message": "Message de test envoyé depuis Mind Mapper (onglet Journaux)",
        "detail": None,
    }
    import asyncio
    import ssl

    try:
        await asyncio.to_thread(logs.send, body, [logs.format_entry(body, "audit", entry)])
        ok, message = True, f"Message envoyé à {body.host}:{body.port} ({body.protocol.upper()})"
    except (OSError, ssl.SSLError, ValueError) as exc:
        ok, message = False, f"Échec de l'envoi : {exc}"[:300]
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="syslog_test",
        object_type="server",
        after={"host": body.host, "port": body.port, "protocol": body.protocol, "ok": ok},
    )
    await db.commit()
    return TestOut(ok=ok, message=message)


@router.get("/{source}", response_model=Page)
async def read(
    source: Source,
    f: logs.Filters = Depends(_filters),
    limit: int = Query(200, ge=1, le=logs.MAX_PAGE),
    unit: Literal["api", "proxy", "tls", "backup", "database"] = "api",
    lines: int = Query(500, ge=1, le=5000),
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    entries = await _entries(db, source, f, limit, unit, lines)
    more = source != "system" and len(entries) == limit
    return Page(entries=entries, next_before=entries[-1]["id"] if more else None)


@router.get("/{source}/export")
async def export(
    source: Source,
    request: Request,
    format: Literal["csv", "json"] = "csv",
    f: logs.Filters = Depends(_filters),
    unit: Literal["api", "proxy", "tls", "backup", "database"] = "api",
    lines: int = Query(5000, ge=1, le=5000),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    entries = await _entries(db, source, f, logs.MAX_EXPORT, unit, lines)
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="logs_export",
        object_type="server",
        after={"source": source if source != "system" else f"system:{unit}", "format": format, "rows": len(entries)},
    )
    await db.commit()
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    name = f"journaux-{source if source != 'system' else unit}-{stamp}.{format}"
    if format == "csv":
        content, media = logs.to_csv(entries), "text/csv; charset=utf-8"
    else:
        content, media = logs.to_json(entries), "application/json"
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )
